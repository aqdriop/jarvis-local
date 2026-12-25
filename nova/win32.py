"""Envoltorios de la API de Windows con ``ctypes``. En otros sistemas no hacen nada."""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from dataclasses import dataclass

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")

    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]


@dataclass(frozen=True)
class Window:
    handle: int
    title: str
    process: str
    pid: int


_SYSTEM_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}


def set_dpi_awareness() -> None:
    """Coordenadas y capturas en píxeles reales, también con escalado de pantalla."""
    if IS_WINDOWS:
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        except OSError:
            user32.SetProcessDPIAware()


def window_pid(handle: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    return pid.value


def process_name(pid: int) -> str:
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buffer))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return os.path.basename(buffer.value)
        return ""
    finally:
        kernel32.CloseHandle(handle)


def list_windows() -> list[Window]:
    """Ventanas de usuario visibles en orden de apilamiento (la superior primero)."""
    if not IS_WINDOWS:
        return []
    import pygetwindow

    windows = []
    for item in pygetwindow.getAllWindows():
        handle, title = item._hWnd, item.title
        if not title.strip():
            continue
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(handle, class_name, 256)
        cloaked = ctypes.c_int(0)
        dwmapi.DwmGetWindowAttribute(wintypes.HWND(handle), 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if class_name.value in _SYSTEM_CLASSES or cloaked.value:
            continue
        pid = window_pid(handle)
        windows.append(Window(handle, title, process_name(pid), pid))
    return windows


def foreground_window() -> int:
    return (user32.GetForegroundWindow() or 0) if IS_WINDOWS else 0


def activate_window(handle: int) -> bool:
    """Trae la ventana al frente y comprueba que realmente tiene el foco."""
    if not IS_WINDOWS or not user32.IsWindow(handle):
        return False
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)  # SW_RESTORE
    for attempt in range(5):
        if foreground_window() == handle:
            return True
        if attempt:  # Windows solo cede el foco tras una pulsación: ALT es inocua
            user32.keybd_event(0x12, 0, 0, 0)
            user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(handle)
        time.sleep(0.15)
    return foreground_window() == handle


def request_close(handle: int) -> bool:
    """Equivale a pulsar la X: la aplicación puede pedir que guardes."""
    return bool(IS_WINDOWS and user32.PostMessageW(handle, 0x0010, 0, 0))


def window_exists(handle: int) -> bool:
    return bool(IS_WINDOWS and user32.IsWindow(handle) and user32.IsWindowVisible(handle))


def window_at(x: int, y: int) -> int:
    """Ventana principal que hay en ese punto de la pantalla."""
    if not IS_WINDOWS:
        return 0
    handle = user32.WindowFromPoint(wintypes.POINT(x, y))
    # WebView2 dibuja en otro proceso: hay que mirar la ventana principal que lo contiene.
    return (user32.GetAncestor(handle, 2) or handle) if handle else 0  # GA_ROOT


def window_is_ours(handle: int) -> bool:
    return bool(IS_WINDOWS and handle and window_pid(handle) == os.getpid())


def point_belongs_to_us(x: int, y: int) -> bool:
    return window_is_ours(window_at(x, y))


def is_system_window(handle: int) -> bool:
    """Escritorio, barra de tareas, menú Inicio o búsqueda."""
    if not IS_WINDOWS:
        return False
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(handle, buffer, 256)
    return buffer.value in _SYSTEM_CLASSES


def window_title(handle: int) -> str:
    if not IS_WINDOWS:
        return ""
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(handle, buffer, 512)
    return buffer.value


def window_rect(handle: int) -> tuple[int, int, int, int] | None:
    rect = wintypes.RECT() if IS_WINDOWS else None
    if rect is None or not user32.GetWindowRect(handle, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def is_maximized(handle: int) -> bool:
    return bool(IS_WINDOWS and user32.IsZoomed(handle))


def place_window(handle: int, position: list[int] | None, maximized: bool) -> None:
    """Deja la ventana donde estaba al grabar, para que los clics caigan en su sitio."""
    if not IS_WINDOWS:
        return
    if maximized:
        user32.ShowWindow(handle, 3)  # SW_MAXIMIZE
    elif position:
        if user32.IsZoomed(handle):
            user32.ShowWindow(handle, 9)  # SW_RESTORE
        user32.SetWindowPos(handle, None, *position, 0x0014)  # sin cambiar orden ni foco


def screen_contains(x: int, y: int) -> bool:
    """Cualquier monitor, no solo el principal."""
    if not IS_WINDOWS:
        return False
    left, top, width, height = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    return left <= x < left + width and top <= y < top + height


def move_cursor(x: int, y: int) -> None:
    user32.SetCursorPos(x, y)
    user32.mouse_event(0x0001, 0, 0, 0, 0)  # avisa del movimiento a las aplicaciones


def cursor_position() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def mouse_button(button: str, down: bool) -> None:
    flags = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}[button]
    user32.mouse_event(flags[0 if down else 1], 0, 0, 0, 0)


def mouse_wheel(notches: float, horizontal: bool) -> None:
    user32.mouse_event(0x1000 if horizontal else 0x0800, 0, 0, ctypes.c_ulong(int(notches * 120)).value, 0)


def type_character(char: str) -> None:
    """Escribe cualquier carácter Unicode (tildes, ñ, ¿, ¡) con ``SendInput``."""
    if not IS_WINDOWS:
        raise OSError("La escritura de texto requiere Windows.")
    if char in "\n\t":
        virtual_key = 0x0D if char == "\n" else 0x09
        events = [(virtual_key, 0, 0), (virtual_key, 0, 2)]
    else:
        data = char.encode("utf-16-le")
        units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
        events = [(0, unit, flag) for unit in units for flag in (4, 6)]
    inputs = (_INPUT * len(events))()
    for slot, (virtual_key, scan, flags) in zip(inputs, events):
        slot.type = 1
        slot.union.ki = _KEYBDINPUT(virtual_key, scan, flags, 0, 0)
    if user32.SendInput(len(inputs), inputs, ctypes.sizeof(_INPUT)) != len(inputs):
        raise OSError("Windows bloqueó la escritura (¿la ventana se ejecuta como administrador?).")


def lock_workstation() -> None:
    if not IS_WINDOWS or not user32.LockWorkStation():
        raise OSError("No se pudo bloquear el equipo.")


def create_kill_job(process) -> int | None:
    """Objeto de trabajo que termina el árbol completo, incluso si Nova falla."""
    handle = getattr(process, "_handle", None)
    if not IS_WINDOWS or handle is None:
        return None

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = Extended()
    info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            and kernel32.AssignProcessToJobObject(job, int(handle))):
        return job
    kernel32.CloseHandle(job)
    return None


def terminate_job(job: int) -> None:
    kernel32.TerminateJobObject(job, 0)
    kernel32.CloseHandle(job)


_instance_mutex = None


def claim_single_instance() -> bool:
    global _instance_mutex
    if not IS_WINDOWS:
        return True
    _instance_mutex = kernel32.CreateMutexW(None, False, "Local\\NovaAI-instancia")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "NovaAI"
_show_event = None


def autostart_command() -> str:
    """Cómo arrancar Nova escondida junto al reloj."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --oculta'
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.pyw")
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pythonw}" "{script}" --oculta'


def set_autostart(enabled: bool) -> None:
    """Solo para este usuario; no necesita permisos de administrador."""
    if not IS_WINDOWS:
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass


def _event() -> int:
    global _show_event
    if _show_event is None:
        kernel32.CreateEventW.restype = wintypes.HANDLE
        kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.SetEvent.argtypes = [wintypes.HANDLE]
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        _show_event = kernel32.CreateEventW(None, False, False, "Local\\NovaAI-mostrar")
    return _show_event


def ask_running_instance_to_show() -> None:
    if IS_WINDOWS:
        kernel32.SetEvent(_event())


def on_show_requested(callback, stop) -> None:
    """Llama a ``callback`` cada vez que se abre Nova estando ya en marcha."""
    if not IS_WINDOWS:
        return
    handle = _event()

    def wait() -> None:
        while not stop.is_set():
            if kernel32.WaitForSingleObject(handle, 500) == 0 and not stop.is_set():
                callback()

    threading.Thread(target=wait, daemon=True, name="mostrar").start()


def message_box(text: str, title: str = "Nova AI") -> None:
    if IS_WINDOWS:
        user32.MessageBoxW(None, text, title, 0x10)
    else:
        print(f"{title}: {text}", file=sys.stderr)
