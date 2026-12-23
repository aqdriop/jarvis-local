"""Grabador de macros: capta ratón y teclado y los convierte en pasos declarativos.

La captura usa los ganchos de bajo nivel de Windows y solo está activa entre
``start`` y ``stop``. La conversión (``build_steps``) es independiente de Windows.
"""

from __future__ import annotations

import ctypes
import logging
import threading
import time
import unicodedata
from dataclasses import dataclass
from typing import Callable

from . import win32

# Ventana especial para escritorio, barra de tareas, menú Inicio y búsqueda.
SYSTEM_WINDOW = "@sistema"

MAX_SECONDS = 300
MAX_EVENTS = 20000
STOP_HOTKEY = "Ctrl+Mayús+F9"

PAUSE = 0.3          # a partir de aquí una pausa se convierte en «esperar»
MAX_PAUSE = 30.0
HOLD = 0.6           # una tecla pulsada más tiempo se considera «mantenida»
DOUBLE_CLICK = 0.5
DRAG_DISTANCE = 8
MIN_PATH = 40        # movimientos más cortos no merecen un paso propio
MAX_POINTS = 400

MODIFIERS = ("ctrl", "alt", "shift", "win")
_VK_MODIFIERS = {0x10: "shift", 0xA0: "shift", 0xA1: "shift", 0x11: "ctrl", 0xA2: "ctrl", 0xA3: "ctrl",
                 0x12: "alt", 0xA4: "alt", 0xA5: "altgr", 0x5B: "win", 0x5C: "win"}
_VK_NAMES = {
    0x08: "backspace", 0x09: "tab", 0x0D: "enter", 0x1B: "esc", 0x20: "space", 0x21: "pageup", 0x22: "pagedown",
    0x23: "end", 0x24: "home", 0x25: "left", 0x26: "up", 0x27: "right", 0x28: "down", 0x2C: "printscreen",
    0x2D: "insert", 0x2E: "delete", 0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/",
    0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
    **{0x30 + i: str(i) for i in range(10)},
    **{0x60 + i: str(i) for i in range(10)},
    **{0x41 + i: chr(ord("a") + i) for i in range(26)},
    **{0x70 + i: f"f{i + 1}" for i in range(24)},
}
# Teclas muertas (tilde, diéresis…) y su marca combinable.
_DEAD_KEYS = {"´": "\u0301", "`": "\u0300", "^": "\u0302", "¨": "\u0308", "~": "\u0303"}
# Mantenidas repiten la acción: cada repetición cuenta como una pulsación.
_REPEATABLE = {"backspace", "delete"}


@dataclass(frozen=True)
class Target:
    """Ventana sobre la que se actuó."""

    title: str = ""
    system: bool = False
    rect: tuple[int, int, int, int] | None = None  # x, y, ancho, alto
    maximized: bool = False


@dataclass
class Event:
    time: float
    kind: str                     # move, down, up, wheel, keydown, keyup
    x: int = 0
    y: int = 0
    button: str = "left"
    delta: float = 0
    horizontal: bool = False
    vk: int = 0
    char: str = ""                # carácter que produce la tecla, si produce alguno
    window: Target | None = None


def stable_title(title: str) -> str:
    """«*nota.txt - Bloc de notas» → «Bloc de notas»: la parte que no cambia con el documento."""
    title = title.strip().lstrip("*● ").strip()
    for separator in (" - ", " — ", " – "):
        if separator in title:
            tail = title.rsplit(separator, 1)[1].strip()
            if len(tail) >= 3:
                return tail
    return title


class _Builder:
    def __init__(self):
        self.steps: list[dict] = []
        self.clock: float | None = None   # momento en que terminó lo último grabado
        self.window: str | None = None
        self.text = ""
        self.text_times = (0.0, 0.0)
        self.text_window: Target | None = None
        self.path: list[tuple[float, int, int]] = []
        self.last_click: tuple[float, int, int, dict] | None = None

    def _pause(self, start: float) -> None:
        if self.clock is not None and start - self.clock >= PAUSE:
            self.steps.append({"accion": "esperar", "segundos": round(min(start - self.clock, MAX_PAUSE), 1)})

    def _window_for(self, target: Target | None) -> dict:
        """Añade «esperar_ventana» al cambiar de ventana; devuelve los campos extra del paso."""
        if target is None or target.system or not target.title.strip():
            self.window = None
            return {"ventana": SYSTEM_WINDOW}
        title = stable_title(target.title)
        if title != self.window:
            step = {"accion": "esperar_ventana", "titulo": title, "activar": True, "timeout": 30}
            if target.maximized:
                step["maximizada"] = True
            elif target.rect:
                step["posicion"] = list(target.rect)
            self.steps.append(step)
            self.window = title
        return {}

    def add(self, step: dict, start: float, end: float, target: Target | None) -> None:
        self.flush_text()
        self.flush_path()
        self._pause(start)
        extra = self._window_for(target)
        self.steps.append({**step, **extra})
        self.clock = end

    def type(self, char: str, when: float, target: Target | None) -> None:
        if self.text and (when - self.text_times[1] > 2 or target_key(target) != target_key(self.text_window)
                          or len(self.text) >= 1000):
            self.flush_text()
        if not self.text:
            self.flush_path()
            self.text_times = (when, when)
            self.text_window = target
        self.text += char
        self.text_times = (self.text_times[0], when)
        self.last_click = None

    def flush_text(self) -> None:
        if not self.text:
            return
        text, (start, end), target = self.text, self.text_times, self.text_window
        self.text = ""
        self._pause(start)
        extra = self._window_for(target)
        self.steps.append({"accion": "escribir", "texto": text, **extra})
        self.clock = end

    def move(self, when: float, x: int, y: int) -> None:
        if self.path and when - self.path[-1][0] > 0.6:
            self.flush_path()
        self.path.append((when, x, y))

    def flush_path(self) -> None:
        path, self.path = self.path, []
        if len(path) < 2:
            return
        length = sum(abs(b[1] - a[1]) + abs(b[2] - a[2]) for a, b in zip(path, path[1:]))
        if length < MIN_PATH:
            return
        self.flush_text()
        self._pause(path[0][0])
        self.steps.append({"accion": "mover", "puntos": points(path)})
        self.clock = path[-1][0]


def target_key(target: Target | None) -> str | None:
    return None if target is None or target.system else stable_title(target.title)


def points(path: list[tuple[float, int, int]]) -> list[list[int]]:
    """``[[ms desde el inicio, x, y], …]``, recortando recorridos muy largos."""
    if len(path) > MAX_POINTS:
        stride = (len(path) - 1) / (MAX_POINTS - 1)
        path = [path[round(i * stride)] for i in range(MAX_POINTS)]
    start = path[0][0]
    return [[min(int((t - start) * 1000), 600_000), x, y] for t, x, y in path]


def build_steps(events: list[Event]) -> list[dict]:
    builder = _Builder()
    held: dict[int, dict] = {}      # tecla → datos de la pulsación
    modifiers: dict[str, list] = {}  # nombre → [momento, usado, ventana]
    press: Event | None = None       # botón del ratón pulsado
    drag: list[tuple[float, int, int]] = []
    press_modifiers = ""
    altgr = False

    def used_modifiers() -> str:
        for data in modifiers.values():
            data[1] = True
        return "+".join(m for m in MODIFIERS if m in modifiers)

    for event in events:
        kind = event.kind
        if kind == "move":
            if press:
                drag.append((event.time, event.x, event.y))
            else:
                builder.move(event.time, event.x, event.y)
        elif kind == "down":
            if press is None:
                press, drag = event, [(event.time, event.x, event.y)]
                press_modifiers = used_modifiers()
        elif kind == "up":
            if press is None or press.button != event.button:
                continue
            start, press = press, None
            drag.append((event.time, event.x, event.y))
            extra = {"modificadores": press_modifiers} if press_modifiers else {}
            if start.button != "left":
                extra["boton"] = start.button
            if any(abs(x - start.x) + abs(y - start.y) > DRAG_DISTANCE for _, x, y in drag):
                builder.add({"accion": "arrastrar", "puntos": points(drag), **extra},
                            start.time, event.time, start.window)
                builder.last_click = None
                continue
            last = builder.last_click
            builder.flush_path()
            if (last and last[3] is builder.steps[-1] and start.time - last[0] < DOUBLE_CLICK
                    and abs(start.x - last[1]) <= 6 and abs(start.y - last[2]) <= 6
                    and last[3].get("boton", "left") == start.button and last[3].get("clics", 1) < 3):
                last[3]["clics"] = last[3].get("clics", 1) + 1
                builder.clock = event.time
                builder.last_click = (start.time, start.x, start.y, last[3])
                continue
            builder.add({"accion": "clic", "x": start.x, "y": start.y, **extra}, start.time, event.time, start.window)
            builder.last_click = (start.time, start.x, start.y, builder.steps[-1])
        elif kind == "wheel":
            previous = builder.steps[-1] if builder.steps else None
            if (previous and previous["accion"] == "rueda" and not builder.text and event.time - builder.clock < PAUSE
                    and bool(previous.get("horizontal")) == event.horizontal
                    and (previous["muescas"] > 0) == (event.delta > 0)):
                previous["muescas"] = round(previous["muescas"] + event.delta, 2)
                builder.clock, builder.path = event.time, []
                continue
            step = {"accion": "rueda", "x": event.x, "y": event.y, "muescas": event.delta}
            if event.horizontal:
                step["horizontal"] = True
            builder.add(step, event.time, event.time, event.window)
            builder.last_click = None
        elif kind == "keydown":
            modifier = _VK_MODIFIERS.get(event.vk)
            if modifier:
                if modifier == "altgr":
                    altgr = True
                else:
                    modifiers.setdefault(modifier, [event.time, False, event.window])
                continue
            name = _VK_NAMES.get(event.vk)
            if event.vk in held and name not in _REPEATABLE:
                continue  # repetición automática de una tecla mantenida
            command = [m for m in ("ctrl", "alt", "win") if m in modifiers]
            symbol = event.char and event.char.isprintable() and (altgr or {"ctrl", "alt"} == set(command))
            if command and not symbol:  # con AltGr se escribe un símbolo, no es un atajo
                if name:
                    combo = f"{used_modifiers()}+{name}"
                    builder.add({"accion": "teclas", "teclas": combo}, event.time, event.time, event.window)
                    held[event.vk] = {"step": builder.steps[-1], "time": event.time, "length": None}
            elif event.char and event.char.isprintable():
                used_modifiers()
                builder.type(event.char, event.time, event.window)
                held[event.vk] = {"step": None, "time": event.time, "length": len(builder.text), "name": name,
                                  "window": event.window}
            elif name:
                prefix = used_modifiers()
                builder.add({"accion": "teclas", "teclas": f"{prefix}+{name}" if prefix else name},
                            event.time, event.time, event.window)
                held[event.vk] = {"step": builder.steps[-1], "time": event.time, "length": None}
        elif kind == "keyup":
            modifier = _VK_MODIFIERS.get(event.vk)
            if modifier:
                altgr = altgr and modifier != "altgr"
                data = modifiers.pop(modifier, None)
                if data and modifier == "win" and not data[1]:
                    builder.add({"accion": "teclas", "teclas": "win"}, data[0], event.time, data[2])
                continue
            data = held.pop(event.vk, None)
            if not data:
                continue
            duration = event.time - data["time"]
            if duration < HOLD:
                continue
            step = data["step"]
            if step is None:
                # Solo si sigue siendo lo último escrito se convierte en «mantener pulsada».
                if not data["name"] or data["length"] != len(builder.text):
                    continue
                builder.text = builder.text[:-1]
                builder.add({"accion": "teclas", "teclas": data["name"], "duracion": round(min(duration, 60), 1)},
                            data["time"], event.time, data["window"])
            elif step["teclas"].split("+")[-1] not in _REPEATABLE:
                step["duracion"] = round(min(duration, 60), 1)
                if builder.steps and builder.steps[-1] is step:
                    builder.clock = event.time

    builder.flush_text()
    builder.flush_path()
    return builder.steps


def trim_stop_click(steps: list[dict]) -> list[dict]:
    """Quita lo que solo sirvió para volver a Nova (barra de tareas, movimientos, esperas)."""
    steps = list(steps)
    while steps and (steps[-1]["accion"] in ("mover", "esperar") or steps[-1].get("ventana") == SYSTEM_WINDOW
                     and steps[-1]["accion"] in ("clic", "rueda")):
        steps.pop()
    return steps


def compose(dead: str, char: str) -> str:
    combined = unicodedata.normalize("NFC", char + _DEAD_KEYS.get(dead, ""))
    return combined if len(combined) == 1 else dead + char


# --- Captura en Windows -------------------------------------------------------

class Recorder:
    """Graba hasta que se llama a ``stop``, se pulsa Ctrl+Mayús+F9 o pasan 5 minutos."""

    def __init__(self, on_done: Callable[[list[dict], str], None]):
        self.on_done = on_done
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._events: list[Event] = []
        self._reason = ""
        self._error = ""

    @property
    def active(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if not win32.IS_WINDOWS:
            raise OSError("La grabación de macros requiere Windows.")
        with self._lock:
            if self.active:
                raise OSError("Ya se está grabando.")
            self._events, self._reason, self._error = [], "", ""
            self._ready.clear()
            self._thread = threading.Thread(target=self._run, daemon=True, name="grabador")
            self._thread.start()
        if not self._ready.wait(5) or self._error:
            raise OSError(self._error or "No se pudo empezar a grabar.")

    def stop(self, reason: str = "boton") -> None:
        if self.active:
            self._reason = self._reason or reason
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # WM_QUIT

    def _run(self) -> None:
        try:
            _capture(self)
        except Exception as exc:
            logging.exception("Fallo del grabador")
            self._error = f"No se pudo grabar: {exc}"
            self._ready.set()
            return
        steps = build_steps(self._events)
        if self._reason == "boton":
            steps = trim_stop_click(steps)
        if self._reason != "cerrar":
            self.on_done(steps, self._reason)


def _capture(recorder: Recorder) -> None:
    """Instala los ganchos y atiende mensajes en este hilo hasta recibir WM_QUIT."""
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    lresult = ctypes.c_ssize_t
    hook_proc = ctypes.WINFUNCTYPE(lresult, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    user32.SetWindowsHookExW.restype = wintypes.HANDLE
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, hook_proc, wintypes.HINSTANCE, wintypes.DWORD]
    user32.CallNextHookEx.restype = lresult
    user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
    user32.GetKeyboardLayout.restype = wintypes.HANDLE
    user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
    user32.ToUnicodeEx.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_ubyte), wintypes.LPWSTR,
                                   ctypes.c_int, wintypes.UINT, wintypes.HANDLE]
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

    class Keyboard(ctypes.Structure):
        _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

    class Mouse(ctypes.Structure):
        _fields_ = [("pt", wintypes.POINT), ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

    events = recorder._events
    down: set[int] = set()
    dead = [""]
    last_move = [0.0]
    started = time.monotonic()

    def add(event: Event) -> None:
        if len(events) < MAX_EVENTS:
            events.append(event)
        else:
            recorder.stop("limite")

    def character(vk: int, scan: int, window: int) -> str:
        state = (ctypes.c_ubyte * 256)()
        altgr = 0xA5 in down
        for key in down:
            state[key] = 0x80
        for generic, sides in ((0x10, (0xA0, 0xA1)), (0x11, (0xA2, 0xA3)), (0x12, (0xA4, 0xA5))):
            if any(side in down for side in sides) or generic in down:
                state[generic] = 0x80
        if altgr:
            state[0x11] = state[0x12] = 0x80
        state[0x14] = user32.GetKeyState(0x14) & 1  # Bloq Mayús
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(window, None))
        buffer = ctypes.create_unicode_buffer(8)
        # La marca 4 no altera el estado del teclado (no rompe las tildes de quien escribe).
        count = user32.ToUnicodeEx(vk, scan, state, buffer, len(buffer), 4, layout)
        if count < 0:
            dead[0] = buffer.value[:1]
            return ""
        char = buffer.value[:count] if count else ""
        if char and dead[0]:
            char, dead[0] = compose(dead[0], char), ""
        return char

    def keyboard(code, wparam, lparam):
        try:
            if code == 0:
                data = ctypes.cast(lparam, ctypes.POINTER(Keyboard)).contents
                pressed = wparam in (0x0100, 0x0104)  # WM_KEYDOWN, WM_SYSKEYDOWN
                vk = data.vk
                if pressed and vk == 0x78 and down & {0x11, 0xA2, 0xA3} and down & {0x10, 0xA0, 0xA1}:
                    recorder.stop("atajo")
                    return 1  # el atajo no llega a la aplicación
                window = win32.foreground_window()
                (down.add if pressed else down.discard)(vk)
                # vk 0xE7: texto inyectado como Unicode (teclado en pantalla, escritorio remoto…).
                if not window or win32.window_is_ours(window):
                    pass
                elif vk != 0xE7:
                    char = character(vk, data.scan, window) if pressed and vk not in _VK_MODIFIERS else ""
                    add(Event(time.monotonic(), "keydown" if pressed else "keyup", vk=vk, char=char,
                              window=describe(window) if pressed else None))
                elif pressed:
                    add(Event(time.monotonic(), "keydown", vk=vk, char=chr(data.scan), window=describe(window)))
                    add(Event(time.monotonic(), "keyup", vk=vk))
        except Exception:
            logging.exception("Error al grabar una tecla")
        return user32.CallNextHookEx(None, code, wparam, lparam)

    buttons = {0x0201: ("down", "left"), 0x0202: ("up", "left"), 0x0204: ("down", "right"),
               0x0205: ("up", "right"), 0x0207: ("down", "middle"), 0x0208: ("up", "middle")}

    def mouse(code, wparam, lparam):
        try:
            if code == 0:
                data = ctypes.cast(lparam, ctypes.POINTER(Mouse)).contents
                x, y, now = data.pt.x, data.pt.y, time.monotonic()
                if wparam == 0x0200:  # WM_MOUSEMOVE
                    if now - last_move[0] >= 0.02:
                        last_move[0] = now
                        add(Event(now, "move", x, y))
                else:
                    window = win32.window_at(x, y)
                    ours = bool(window) and win32.window_is_ours(window)
                    if wparam in buttons:
                        kind, button = buttons[wparam]
                        if not ours:
                            add(Event(now, kind, x, y, button, window=describe(window) if kind == "down" else None))
                    elif wparam in (0x020A, 0x020E) and not ours:  # rueda vertical y horizontal
                        delta = ctypes.c_short(data.data >> 16).value / 120
                        add(Event(now, "wheel", x, y, delta=round(delta, 2), horizontal=wparam == 0x020E,
                                  window=describe(window)))
        except Exception:
            logging.exception("Error al grabar el ratón")
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def describe(handle: int) -> Target:
        if not handle or win32.is_system_window(handle):
            return Target(system=True)
        return Target(win32.window_title(handle), rect=win32.window_rect(handle),
                      maximized=win32.is_maximized(handle))

    recorder._thread_id = kernel32.GetCurrentThreadId()
    message = wintypes.MSG()
    user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # crea la cola antes de avisar
    callbacks = (hook_proc(keyboard), hook_proc(mouse))
    module = kernel32.GetModuleHandleW(None)
    hooks = [user32.SetWindowsHookExW(13, callbacks[0], module, 0),
             user32.SetWindowsHookExW(14, callbacks[1], module, 0)]
    try:
        if not all(hooks):
            raise OSError(f"Windows no permitió capturar la entrada (error {ctypes.get_last_error()}).")
        timer = user32.SetTimer(None, 0, 500, None)
        recorder._ready.set()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0113 and time.monotonic() - started > MAX_SECONDS:  # WM_TIMER
                recorder._reason = recorder._reason or "limite"
                break
        user32.KillTimer(None, timer)
    finally:
        for hook in hooks:
            if hook:
                user32.UnhookWindowsHookEx(hook)
