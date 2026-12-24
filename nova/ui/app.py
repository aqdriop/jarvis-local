"""Ventana de Nova AI: una página local dentro de WebView2 (pywebview)."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import webview

from .. import win32
from ..assistant import Assistant
from ..config_manager import ConfigManager
from ..events import EventBus
from .api import Api

WEB = Path(__file__).resolve().parent / "web" / "index.html"
TITLE = "Nova AI"


class Host:
    """Lo que la interfaz necesita de la ventana real."""

    def __init__(self):
        self.window = None

    def attention(self) -> None:
        """Trae Nova al frente cuando necesita una confirmación."""
        try:
            self.window.restore()
            handle = next((w.handle for w in win32.list_windows() if w.title == TITLE), None)
            if handle:
                win32.activate_window(handle)
        except Exception:
            logging.exception("No se pudo traer la ventana al frente")

    def minimize(self) -> None:
        try:
            self.window.minimize()
        except Exception:
            logging.exception("No se pudo minimizar la ventana")

    def browse(self, kind: str) -> str | None:
        dialog, types = webview.FileDialog.OPEN, ()
        if kind == "folder":
            dialog = webview.FileDialog.FOLDER
        elif kind == "exe":
            types = ("Programas y accesos directos (*.exe;*.lnk)",)
        elif kind == "image":
            types = ("Imagenes (*.png;*.jpg;*.jpeg)",)
        chosen = self.window.create_file_dialog(dialog, file_types=types)
        return str(chosen[0]) if chosen else None


def create(config: ConfigManager | None = None, assistant: Assistant | None = None, **options):
    config = config or ConfigManager()
    if assistant:
        events = assistant.events
    else:
        events = EventBus()
        assistant = Assistant(config, events)
    host = Host()
    api = Api(assistant, events, host)
    settings = {"width": 1180, "height": 760, "min_size": (900, 600), "background_color": "#05060f"}
    settings.update(options)
    host.window = webview.create_window(TITLE, str(WEB), js_api=api, **settings)
    return host.window, assistant


def run(config: ConfigManager | None = None) -> None:
    window, assistant = create(config)
    stopped = threading.Event()

    def shutdown() -> None:
        if not stopped.is_set():
            stopped.set()
            try:
                assistant.shutdown()
            except Exception:
                logging.exception("Error al cerrar")

    def quiet() -> None:
        # Al cerrar, una respuesta pendiente a la página falla porque ya no existe: no es un error.
        logging.getLogger("pywebview").disabled = True

    window.events.closing += quiet
    window.events.closed += shutdown
    try:
        webview.start(gui="edgechromium", private_mode=True)
    finally:
        shutdown()
