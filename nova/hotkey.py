"""Atajo de teclado global (Windows, ``RegisterHotKey``): funciona con Nova en segundo plano."""

from __future__ import annotations

import sys
import threading
from typing import Callable

_MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "mayus": 0x4, "mayús": 0x4, "win": 0x8}
_KEYS = {"espacio": 0x20, "space": 0x20, **{f"f{n}": 0x6F + n for n in range(1, 25)}}
_NO_REPEAT, _WM_HOTKEY, _WM_QUIT = 0x4000, 0x0312, 0x0012


def parse(combo: str) -> tuple[int, int]:
    """«ctrl+alt+n» -> (modificadores, tecla). Exige Ctrl, Alt o Win para no robar letras sueltas."""
    modifiers, key = 0, 0
    for part in (p.strip().lower() for p in combo.split("+")):
        if part in _MODIFIERS:
            modifiers |= _MODIFIERS[part]
        elif not key and part in _KEYS:
            key = _KEYS[part]
        elif not key and len(part) == 1 and part.isascii() and part.isalnum():
            key = ord(part.upper())
        else:
            raise ValueError(f"Atajo no válido: «{combo}». Ejemplo: ctrl+alt+n")
    if not key or not modifiers & (0x1 | 0x2 | 0x8):
        raise ValueError(f"El atajo necesita Ctrl, Alt o Win y una tecla: «{combo}».")
    return modifiers, key


class Hotkey:
    def __init__(self, combo: str, on_press: Callable[[], None]):
        self.error = ""
        self._thread_id = 0
        self._thread = None
        if sys.platform != "win32" or not combo.strip():
            return
        try:
            modifiers, key = parse(combo)
        except ValueError as exc:
            self.error = str(exc)
            return
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(combo, modifiers, key, on_press, ready),
                                        daemon=True, name="atajo")
        self._thread.start()
        ready.wait(2)

    def _run(self, combo, modifiers, key, on_press, ready) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._thread_id = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, modifiers | _NO_REPEAT, key):
            self.error = f"El atajo «{combo}» ya lo usa otro programa. Elige otro en Configuración → Voz."
            ready.set()
            return
        message = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # crea la cola antes de avisar
        ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _WM_HOTKEY:
                    on_press()
        finally:
            user32.UnregisterHotKey(None, 1)

    def close(self) -> None:
        if self._thread and self._thread.is_alive():
            import ctypes

            ctypes.WinDLL("user32").PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
            self._thread.join(timeout=2)
