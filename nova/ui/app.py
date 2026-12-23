"""Ventana principal: barra lateral, páginas y bucle de eventos."""

from __future__ import annotations

import logging
import queue

import customtkinter as ctk

from .. import __version__, ollama_client
from ..assistant import Assistant
from ..config_manager import ConfigManager
from ..events import EventBus
from .common import ACCENT, AMBER, GREEN, MUTED, RED, ConfirmDialog
from .history_page import HistoryPage
from .home import HomePage
from .quick import QuickPage
from .settings import SettingsPage

OLLAMA_LOOK = {
    ollama_client.STOPPED: ("Ollama: apagado", RED),
    ollama_client.STARTING: ("Ollama: iniciando…", AMBER),
    ollama_client.EXTERNAL: ("Ollama: activo", GREEN),
    ollama_client.OWNED: ("Ollama: iniciado por Nova", ACCENT),
}
VOICE_LOOK = {
    "inactivo": ("Micrófono: inactivo", MUTED),
    "escuchando": ("● Escuchando", RED),
    "esperando": ("● Escuchando «{palabra}»", AMBER),
    "procesando": ("Micrófono: procesando…", ACCENT),
    "error": ("Micrófono: error", RED),
}


class NovaApp(ctk.CTk):
    def __init__(self, config: ConfigManager | None = None, assistant: Assistant | None = None):
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        super().__init__()
        self.title("Nova AI")
        self.geometry("1100x720")
        self.minsize(900, 600)
        self.config_manager = config or ConfigManager()
        if assistant:
            self.assistant, self.events = assistant, assistant.events
        else:
            self.events = EventBus()
            self.assistant = Assistant(self.config_manager, self.events)
        self._closing = False

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.pack_propagate(False)
        ctk.CTkLabel(sidebar, text="◉ NOVA AI", text_color=ACCENT,
                     font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(22, 20))

        container = ctk.CTkFrame(self, fg_color="transparent")
        container.grid(row=0, column=1, sticky="nsew", padx=18, pady=14)
        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure(0, weight=1)
        self.pages = {
            "Inicio / Asistente": HomePage(container, self),
            "Accesos y macros": QuickPage(container, self),
            "Configuración": SettingsPage(container, self),
            "Historial": HistoryPage(container, self),
        }
        self.nav = {}
        for name, page in self.pages.items():
            page.grid(row=0, column=0, sticky="nsew")
            button = ctk.CTkButton(sidebar, text=name, anchor="w", height=38, fg_color="transparent",
                                   command=lambda n=name: self.show(n))
            button.pack(fill="x", padx=10, pady=3)
            self.nav[name] = button
        ctk.CTkLabel(sidebar, text=f"Versión {__version__}\nTodo se procesa en tu equipo",
                     text_color=MUTED, font=ctk.CTkFont(size=11)).pack(side="bottom", pady=12)
        self.voice_label = ctk.CTkLabel(sidebar, wraplength=190)
        self.voice_label.pack(side="bottom", pady=2)
        self.ollama_label = ctk.CTkLabel(sidebar, wraplength=190)
        self.ollama_label.pack(side="bottom", pady=2)
        self.set_voice("inactivo", "")
        self.set_ollama(ollama_client.STARTING, "")

        self.show("Inicio / Asistente")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(60, self._poll)
        self.after(200, self._start)

    def _start(self) -> None:
        self.assistant.start()
        self.refresh_devices()

    def refresh_devices(self) -> None:
        """Enumera micrófonos y voces sin bloquear la interfaz."""
        import threading

        from ..voice import VoiceError, list_microphones

        def task() -> None:
            try:
                names = [name for _, name in list_microphones()]
                self.events.emit("microphones", names)
                if not names:
                    self.events.emit("voice", "error", "No se ha detectado ningún micrófono.")
            except (VoiceError, OSError) as exc:
                self.events.emit("microphones", [])
                self.events.emit("voice", "error", f"Micrófono no disponible: {exc}")

        threading.Thread(target=task, daemon=True).start()
        if self.assistant.speaker:
            self.assistant.speaker.request_voices()

    def show(self, name: str) -> None:
        self.pages[name].tkraise()
        for key, button in self.nav.items():
            button.configure(fg_color="#1f4e79" if key == name else "transparent")
        refresh = getattr(self.pages[name], "on_show", None)
        if refresh:
            refresh()

    def set_ollama(self, state: str, detail: str) -> None:
        text, color = OLLAMA_LOOK.get(state, (state, MUTED))
        self.ollama_label.configure(text=text, text_color=color)
        self.pages["Inicio / Asistente"].set_ollama(text, color)

    def set_voice(self, state: str, detail: str) -> None:
        if state == "aviso":
            self.pages["Inicio / Asistente"].add_log("aviso", detail)
            return
        text, color = VOICE_LOOK.get(state, (state, MUTED))
        text = text.format(palabra=self.config_manager.section("voz")["palabra_clave"].capitalize())
        self.voice_label.configure(text=text, text_color=color)
        self.pages["Inicio / Asistente"].set_voice(state, text, color)
        if state == "error" and detail:
            home = self.pages["Inicio / Asistente"]
            home.add_log("error", detail)
            home.add_message("nova", detail)

    # --- Eventos de los hilos de trabajo --------------------------------------
    def _poll(self) -> None:
        if self._closing:
            return
        for _ in range(200):
            try:
                event = self.events.queue.get_nowait()
            except queue.Empty:
                break
            try:
                self._dispatch(event.name, event.data)
            except Exception:  # un evento defectuoso no debe parar el bucle
                logging.exception("Error al procesar el evento %s", event.name)
        self.after(60, self._poll)

    def _dispatch(self, name: str, data: tuple) -> None:
        home = self.pages["Inicio / Asistente"]
        quick = self.pages["Accesos y macros"]
        settings = self.pages["Configuración"]
        if name == "message":
            home.add_message(*data)
        elif name == "stream_start":
            home.stream_start()
        elif name == "stream":
            home.stream(*data)
        elif name == "stream_end":
            home.stream_end()
        elif name == "log":
            home.add_log(*data)
        elif name == "action":
            home.set_last_action(*data)
            self.pages["Historial"].refresh()
        elif name == "busy":
            home.set_busy(*data)
        elif name == "voice":
            self.set_voice(*data)
        elif name == "ollama":
            self.set_ollama(*data)
        elif name == "models":
            settings.set_models(*data)
        elif name == "pull":
            settings.set_pull_status(*data)
        elif name == "microphones":
            settings.set_microphones(*data)
        elif name == "voices":
            settings.set_voices(*data)
        elif name == "confirm":
            if not data[0].done.is_set():
                ConfirmDialog(self, data[0])
        elif name == "macro":
            quick.macro_progress(*data)
        elif name == "macro_end":
            quick.macro_end(*data)

    def config_changed(self, previous: dict) -> None:
        self.pages["Accesos y macros"].rebuild()
        self.pages["Inicio / Asistente"].sync_toggles()
        self.assistant.apply_settings(previous)

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            self.assistant.shutdown()
        except Exception:
            logging.exception("Error al cerrar")
        finally:
            self.destroy()
