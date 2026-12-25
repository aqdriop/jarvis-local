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
from .tray import Tray

WEB = Path(__file__).resolve().parent / "web" / "index.html"
TITLE = "Nova AI"


class Host:
    """Lo que la interfaz necesita de la ventana real."""

    def __init__(self, config: ConfigManager, hidden: bool = False):
        self.window = None
        self.config = config
        self.hidden = hidden  # ha arrancado escondida junto al reloj
        self.tray = None
        self.quitting = False

    def show(self) -> None:
        try:
            self.window.show()
            self.window.restore()
            handle = next((w.handle for w in win32.list_windows() if w.title == TITLE), None)
            if handle:
                win32.activate_window(handle)
        except Exception:
            logging.exception("No se pudo traer la ventana al frente")

    def attention(self) -> None:
        """Trae Nova al frente cuando necesita una confirmación."""
        self.show()

    def ensure_tray(self) -> bool:
        """Sin icono junto al reloj no se esconde nada: no habría forma de volver."""
        if not self.tray:
            try:
                self.tray = Tray(lambda: self.config.section("interfaz")["idioma"], self.show, self.quit)
            except Exception:
                logging.exception("No se pudo crear el icono junto al reloj")
        return bool(self.tray)

    def quit(self) -> None:
        self.quitting = True
        self.window.destroy()

    def closing(self) -> bool | None:
        """``False`` cancela el cierre y deja Nova escondida."""
        background = self.config.section("interfaz")["segundo_plano"] or self.hidden
        if background and not self.quitting and self.ensure_tray():
            threading.Thread(target=self.window.hide, daemon=True).start()
            return False
        # Al cerrar, una respuesta pendiente a la página falla porque ya no existe: no es un error.
        logging.getLogger("pywebview").disabled = True
        return None

    def close_tray(self) -> None:
        if self.tray:
            self.tray.close()
            self.tray = None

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


def create(config: ConfigManager | None = None, assistant: Assistant | None = None, hidden: bool = False,
           **options):
    config = config or ConfigManager()
    if assistant:
        events = assistant.events
    else:
        events = EventBus()
        assistant = Assistant(config, events)
    host = Host(config, hidden)
    api = Api(assistant, events, host)
    settings = {"width": 1180, "height": 760, "min_size": (900, 600), "background_color": "#05060f"}
    settings.update(options)
    if hidden and host.ensure_tray():
        settings["hidden"] = True
    else:
        host.hidden = False
    host.window = webview.create_window(TITLE, str(WEB), js_api=api, **settings)
    host.window.events.closing += host.closing
    return host.window, assistant, host


def run(config: ConfigManager | None = None, hidden: bool = False) -> None:
    config = config or ConfigManager()
    window, assistant, host = create(config, hidden=hidden)
    if config.section("sistema")["iniciar_con_windows"]:
        try:
            win32.set_autostart(True)  # por si Nova se ha cambiado de carpeta
        except OSError:
            logging.exception("No se pudo registrar el arranque con Windows")
    stopped = threading.Event()

    def shutdown() -> None:
        if not stopped.is_set():
            stopped.set()
            try:
                assistant.shutdown()
            except Exception:
                logging.exception("Error al cerrar")

    window.events.closed += shutdown
    win32.on_show_requested(host.show, stopped)
    try:
        webview.start(gui="edgechromium", private_mode=True)
    finally:
        shutdown()
        host.close_tray()
