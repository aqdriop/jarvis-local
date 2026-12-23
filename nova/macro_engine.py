"""Macros declarativas: validación, comprobación previa y ejecución paso a paso."""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Callable

from . import win32
from .actions import ActionError, SystemActions
from .config_manager import expand_path, is_web_url
from .rules import normalize

MAX_WAIT = 600
INPUT_ACTIONS = {"teclas", "escribir", "clic", "clic_imagen"}

# Parámetros obligatorios y opcionales de cada acción.
STEP_FIELDS: dict[str, tuple[set[str], set[str]]] = {
    "abrir_app": ({"app"}, set()),
    "abrir_web": ({"url"}, set()),
    "esperar": ({"segundos"}, set()),
    "esperar_ventana": ({"titulo"}, {"timeout", "activar"}),
    "teclas": ({"teclas"}, {"ventana"}),
    "escribir": ({"texto"}, {"ventana"}),
    "clic": ({"x", "y"}, {"boton", "clics", "ventana"}),
    "clic_imagen": ({"imagen"}, {"timeout", "confianza", "ventana"}),
    "captura": (set(), set()),
    "confirmar": ({"mensaje"}, set()),
}
COMMON_FIELDS = {"accion", "critico", "descripcion"}

ALLOWED_KEYS = (
    set("abcdefghijklmnopqrstuvwxyz0123456789") | {f"f{i}" for i in range(1, 25)}
    | {"ctrl", "shift", "alt", "win", "enter", "tab", "esc", "space", "backspace", "delete", "insert",
       "home", "end", "pageup", "pagedown", "up", "down", "left", "right", "printscreen",
       ",", ".", "/", "-", "=", "+", ";", "'", "[", "]", "\\", "`"}
)
DANGEROUS_KEYS = [{"delete"}, {"alt", "f4"}, {"ctrl", "w"}, {"ctrl", "q"}, {"ctrl", "s"},
                  {"alt", "p"}, {"win", "r"}, {"win", "x"}]
_CRITICAL_WORDS = re.compile(r"public|publish|borr|elimin|delete|compr|pagar|envia|sobrescri|format|vaciar")


class MacroError(RuntimeError):
    pass


class MacroCancelled(Exception):
    pass


def split_keys(value: Any) -> list[str]:
    if isinstance(value, str):
        value = value.split("+") if value != "+" else ["+"]
    if not isinstance(value, list):
        return []
    return [str(k).strip().lower() for k in value]


def _titles(value: Any) -> list[str]:
    return [value] if isinstance(value, str) else list(value)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _valid_title(value: Any) -> bool:
    items = [value] if isinstance(value, str) else value
    return isinstance(items, list) and bool(items) and all(isinstance(t, str) and t.strip() for t in items)


def validate_macro(macro: Any, config: dict) -> list[str]:
    """Errores de formato. Coordenadas ``null`` se admiten: indican «sin calibrar»."""
    if not isinstance(macro, dict):
        return ["debe ser un objeto."]
    errors = []
    if not isinstance(macro.get("nombre"), str) or not macro["nombre"].strip():
        errors.append("falta 'nombre'.")
    if not isinstance(macro.get("descripcion", ""), str):
        errors.append("'descripcion' debe ser texto.")
    if not isinstance(macro.get("confirmar_inicio", True), bool):
        errors.append("'confirmar_inicio' debe ser true o false.")
    steps = macro.get("pasos")
    if not isinstance(steps, list) or not steps:
        return errors + ["'pasos' debe ser una lista no vacía."]
    has_target = False
    for number, step in enumerate(steps, 1):
        prefix = f"paso {number}: "
        action = step.get("accion") if isinstance(step, dict) else None
        if not isinstance(action, str) or action not in STEP_FIELDS:
            errors.append(prefix + f"acción no permitida ({action!r}).")
            continue
        required, optional = STEP_FIELDS[action]
        missing = required - step.keys()
        unknown = step.keys() - required - optional - COMMON_FIELDS
        if missing:
            errors.append(prefix + f"faltan {', '.join(sorted(missing))}.")
            continue
        if unknown:
            errors.append(prefix + f"campos desconocidos: {', '.join(sorted(unknown))}.")
        if not isinstance(step.get("critico", False), bool):
            errors.append(prefix + "'critico' debe ser true o false.")
        if action == "abrir_app" and (not isinstance(step["app"], str)
                                      or step["app"] not in config.get("aplicaciones", {})):
            errors.append(prefix + f"la aplicación {step['app']!r} no está configurada.")
        if action == "abrir_web" and not (isinstance(step["url"], str) and is_web_url(step["url"])):
            errors.append(prefix + "la URL debe ser http(s).")
        if action == "esperar" and not (_is_number(step["segundos"]) and 0 < step["segundos"] <= MAX_WAIT):
            errors.append(prefix + f"'segundos' debe estar entre 0 y {MAX_WAIT}.")
        if "timeout" in step and not (_is_number(step["timeout"]) and 0 < step["timeout"] <= MAX_WAIT):
            errors.append(prefix + f"'timeout' debe estar entre 0 y {MAX_WAIT}.")
        for field in ("titulo", "ventana"):
            if field in step and not _valid_title(step[field]):
                errors.append(prefix + f"'{field}' debe ser texto o lista de textos no vacíos.")
        if action == "teclas":
            keys = split_keys(step["teclas"])
            if not keys or any(k not in ALLOWED_KEYS for k in keys):
                errors.append(prefix + "combinación de teclas no válida (ejemplo: 'ctrl+s').")
        if action == "escribir" and not (isinstance(step["texto"], str) and 0 < len(step["texto"]) <= 5000):
            errors.append(prefix + "'texto' debe tener entre 1 y 5000 caracteres.")
        if action == "clic":
            if any(step[a] is not None and not (isinstance(step[a], int) and not isinstance(step[a], bool))
                   for a in ("x", "y")):
                errors.append(prefix + "'x' e 'y' deben ser enteros o null (sin calibrar).")
            if step.get("boton", "left") not in ("left", "right", "middle"):
                errors.append(prefix + "'boton' debe ser left, right o middle.")
            if step.get("clics", 1) not in (1, 2, 3):
                errors.append(prefix + "'clics' debe ser 1, 2 o 3.")
        if action == "clic_imagen":
            if not (isinstance(step["imagen"], str) and step["imagen"].lower().endswith((".png", ".jpg", ".jpeg"))):
                errors.append(prefix + "'imagen' debe ser la ruta de un PNG o JPG.")
            confidence = step.get("confianza", 0.9)
            if not (_is_number(confidence) and 0.5 <= confidence <= 1):
                errors.append(prefix + "'confianza' debe estar entre 0.5 y 1.")
        if action == "confirmar" and not (isinstance(step["mensaje"], str) and step["mensaje"].strip()):
            errors.append(prefix + "'mensaje' no puede estar vacío.")
        if action == "esperar_ventana" and step.get("activar") is True:
            has_target = True
        if action in INPUT_ACTIONS and not has_target and "ventana" not in step:
            errors.append(prefix + "antes de teclear o hacer clic indica 'ventana' o añade un "
                                   "esperar_ventana con \"activar\": true.")
    return errors


def describe_step(step: dict, config: dict) -> str:
    action = step["accion"]
    if action == "abrir_app":
        text = f"Abrir {config['aplicaciones'].get(step['app'], {}).get('nombre', step['app'])}"
    elif action == "abrir_web":
        text = f"Abrir {step['url']}"
    elif action == "esperar":
        text = f"Esperar {step['segundos']} s"
    elif action == "esperar_ventana":
        text = f"Esperar la ventana «{' / '.join(_titles(step['titulo']))}»"
    elif action == "teclas":
        text = f"Pulsar {'+'.join(split_keys(step['teclas']))}"
    elif action == "escribir":
        content = step["texto"]
        text = f"Escribir «{content[:60]}{'…' if len(content) > 60 else ''}»"
    elif action == "clic":
        position = "sin calibrar" if step["x"] is None or step["y"] is None else f"{step['x']}, {step['y']}"
        text = f"Clic en ({position})"
    elif action == "clic_imagen":
        text = f"Buscar y pulsar la imagen {step['imagen']}"
    elif action == "captura":
        text = "Tomar una captura"
    else:
        text = f"Pedir confirmación: {step['mensaje']}"
    return f"{step['descripcion']} — {text}" if step.get("descripcion") else text


def is_critical_step(step: dict) -> bool:
    """Marcado por el usuario o detectado; la detección no se puede desactivar."""
    if step.get("critico"):
        return True
    if step["accion"] == "confirmar":
        return False
    if step["accion"] == "teclas":
        keys = set(split_keys(step["teclas"]))
        if any(danger <= keys for danger in DANGEROUS_KEYS):
            return True
    words = normalize(" ".join(str(step.get(k, "")) for k in ("descripcion", "imagen")).replace("_", " "))
    return bool(_CRITICAL_WORDS.search(words))


def needs_start_confirmation(macro: dict) -> bool:
    if macro.get("confirmar_inicio", True):
        return True
    words = normalize(f"{macro.get('nombre', '')} {macro.get('descripcion', '')}")
    return bool(_CRITICAL_WORDS.search(words)) or any(is_critical_step(s) for s in macro["pasos"])


class InputDriver:
    """Teclado, ratón, pantalla y ventanas reales. Las pruebas lo sustituyen."""

    def __init__(self):
        import pyautogui

        pyautogui.FAILSAFE = True  # llevar el ratón a una esquina aborta
        pyautogui.PAUSE = 0.1
        self.gui = pyautogui

    def check_failsafe(self) -> None:
        self.gui.failSafeCheck()

    def hotkey(self, keys: list[str]) -> None:
        self.gui.hotkey(*keys)

    def write(self, text: str, cancel: threading.Event, still_focused: Callable[[], bool]) -> None:
        for index, char in enumerate(text):
            if cancel.is_set():
                raise MacroCancelled()
            if index % 8 == 0 and not still_focused():
                raise MacroError("la ventana de destino perdió el foco mientras escribía.")
            self.gui.failSafeCheck()
            win32.type_character(char)
            time.sleep(0.01)

    def click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> None:
        if not self.gui.onScreen(x, y):
            raise MacroError(f"las coordenadas ({x}, {y}) están fuera de la pantalla principal.")
        if win32.point_belongs_to_us(x, y):
            raise MacroError("la ventana de Nova tapa el punto del clic.")
        self.gui.click(x=x, y=y, button=button, clicks=clicks, interval=0.1)

    def locate(self, image: str, confidence: float):
        """Centro de la imagen en la pantalla principal o ``None``."""
        from PIL import Image

        try:
            with Image.open(image) as picture:  # admite rutas con tildes, a diferencia de cv2
                box = self.gui.locateOnScreen(picture.convert("RGB"), confidence=confidence)
        except self.gui.ImageNotFoundException:
            return None
        except (ValueError, OSError) as exc:
            raise MacroError(f"no se puede buscar la imagen: {exc}") from exc
        if box is None:
            return None
        return int(box.left + box.width / 2), int(box.top + box.height / 2)

    def find_window(self, titles: list[str]) -> win32.Window | None:
        wanted = [normalize(t) for t in titles]
        for window in win32.list_windows():
            if window.pid != os.getpid() and any(t in normalize(window.title) for t in wanted):
                return window
        return None

    def activate(self, window: win32.Window) -> bool:
        return win32.activate_window(window.handle)

    def active_window(self) -> win32.Window | None:
        handle = win32.foreground_window()
        return next((w for w in win32.list_windows() if w.handle == handle), None)


Confirm = Callable[[str, str], bool]
Progress = Callable[[int, int, str, str], None]


class MacroRunner:
    def __init__(self, actions: SystemActions, confirm: Confirm, progress: Progress,
                 driver_factory: Callable[[], Any] = InputDriver):
        self.actions = actions
        self.confirm = confirm
        self.progress = progress
        self.driver_factory = driver_factory

    def preflight(self, macro: dict) -> list[str]:
        """Problemas que impedirían completar la macro; se comprueban antes de actuar."""
        config = self.actions.config.snapshot()
        problems = validate_macro(macro, config)
        if problems:
            return problems
        for number, step in enumerate(macro["pasos"], 1):
            if step["accion"] == "clic" and (step["x"] is None or step["y"] is None):
                problems.append(f"paso {number}: faltan las coordenadas. Calíbralas en Configuración → Macros.")
            elif step["accion"] == "clic_imagen" and not expand_path(step["imagen"]).is_file():
                problems.append(f"paso {number}: falta la imagen {step['imagen']}. "
                                "Captúrala en Configuración → Macros.")
            elif step["accion"] == "abrir_app":
                try:
                    self.actions.resolve_app(step["app"])
                except ActionError as exc:
                    problems.append(f"paso {number}: {exc}")
        return problems

    def run(self, macro: dict, cancel: threading.Event) -> str:
        problems = self.preflight(macro)
        if problems:
            raise MacroError("La macro no puede empezar: " + " ".join(problems))
        config = self.actions.config.snapshot()
        steps = macro["pasos"]
        descriptions = [describe_step(s, config) for s in steps]
        if needs_start_confirmation(macro):
            listing = "\n".join(f"{i}. {'⚠ ' if is_critical_step(s) else ''}{d}"
                                for i, (s, d) in enumerate(zip(steps, descriptions), 1))
            if not self.confirm(f"Ejecutar «{macro['nombre']}»", f"La macro hará lo siguiente:\n\n{listing}"):
                raise MacroCancelled()
        driver = self.driver_factory()
        target = None  # última ventana activada por la macro
        for index, (step, description) in enumerate(zip(steps, descriptions), 1):
            try:
                self._check(cancel, driver)
                self.progress(index, len(steps), description, "en curso")
                if is_critical_step(step):
                    previous = driver.active_window()
                    if not self.confirm("Acción crítica", f"Paso {index}: {description}\n\n¿Continuar?"):
                        raise MacroCancelled()
                    if target or previous:  # el diálogo se llevó el foco
                        driver.activate(target or previous)
                target = self._step(step, driver, cancel, target)
                self.progress(index, len(steps), description, "hecho")
            except MacroCancelled:
                self.progress(index, len(steps), description, "cancelado")
                raise
            except Exception as exc:
                reason = ("parada de emergencia: el ratón está en una esquina de la pantalla."
                          if type(exc).__name__ == "FailSafeException" else str(exc))
                self.progress(index, len(steps), description, "error")
                raise MacroError(f"Macro detenida en el paso {index} ({description}): {reason}") from exc
        return f"Macro «{macro['nombre']}» completada ({len(steps)} pasos)."

    @staticmethod
    def _check(cancel: threading.Event, driver) -> None:
        if cancel.is_set():
            raise MacroCancelled()
        driver.check_failsafe()

    def _wait_for(self, probe: Callable[[], Any], timeout: float, cancel, driver, failure: str):
        deadline = time.monotonic() + timeout
        while True:
            self._check(cancel, driver)
            found = probe()
            if found:
                return found
            if time.monotonic() >= deadline:
                raise MacroError(failure)
            cancel.wait(0.3)

    def _focus(self, step: dict, driver, target) -> Callable[[], bool]:
        """Garantiza que la entrada llegará a la ventana prevista y no a otra."""
        titles = [normalize(t) for t in _titles(step["ventana"])] if "ventana" in step else []

        def focused() -> bool:
            active = driver.active_window()
            if active is None or active.pid == os.getpid():
                return False
            if titles:
                return any(t in normalize(active.title) for t in titles)
            return target is not None and active.pid == target.pid

        if not focused():
            active = driver.active_window()
            name = f"«{active.title}»" if active else "ninguna ventana reconocible"
            raise MacroError(f"el foco está en {name}, no en la ventana prevista.")
        return focused

    def _step(self, step: dict, driver, cancel: threading.Event, target):
        action = step["accion"]
        if action == "abrir_app":
            self.actions.open_app(step["app"])
        elif action == "abrir_web":
            self.actions.open_url(step["url"])
        elif action == "esperar":
            deadline = time.monotonic() + step["segundos"]
            while time.monotonic() < deadline:
                self._check(cancel, driver)
                cancel.wait(min(0.2, max(0.0, deadline - time.monotonic())))
        elif action == "esperar_ventana":
            titles = _titles(step["titulo"])
            window = self._wait_for(lambda: driver.find_window(titles), step.get("timeout", 30), cancel, driver,
                                    f"la ventana «{' / '.join(titles)}» no apareció a tiempo.")
            if step.get("activar"):
                if not driver.activate(window):
                    raise MacroError(f"Windows no permitió activar «{window.title}».")
                return window
        elif action == "teclas":
            self._focus(step, driver, target)
            driver.hotkey(split_keys(step["teclas"]))
        elif action == "escribir":
            focused = self._focus(step, driver, target)
            driver.write(step["texto"], cancel, focused)
        elif action == "clic":
            self._focus(step, driver, target)
            driver.click(step["x"], step["y"], step.get("boton", "left"), step.get("clics", 1))
        elif action == "clic_imagen":
            self._focus(step, driver, target)
            image = str(expand_path(step["imagen"]))
            point = self._wait_for(lambda: driver.locate(image, step.get("confianza", 0.9)),
                                   step.get("timeout", 20), cancel, driver,
                                   f"no se encontró en pantalla la imagen {step['imagen']}.")
            self._focus(step, driver, target)
            driver.click(*point)
        elif action == "captura":
            self.actions.screenshot()
        elif action == "confirmar":
            previous = driver.active_window()
            if not self.confirm("Confirmación", step["mensaje"]):
                raise MacroCancelled()
            if target or previous:
                driver.activate(target or previous)
        return target
