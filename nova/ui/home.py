"""Página principal: conversación, micrófono, estado y registro."""

from __future__ import annotations

from datetime import datetime

import customtkinter as ctk

from ..config_manager import ConfigError
from .common import ACCENT, CARD, GREEN, MUTED, RED, STATUS_COLORS, heading, set_text, title


class HomePage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self._streaming = False
        self._logs: list[str] = []
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        title(header, "Asistente").pack(side="left")
        self.ollama_badge = ctk.CTkLabel(header, text="", fg_color=CARD, corner_radius=8, padx=10, pady=4)
        self.ollama_badge.pack(side="right", padx=(8, 0))
        self.mic_badge = ctk.CTkLabel(header, text="", fg_color=CARD, corner_radius=8, padx=10, pady=4)
        self.mic_badge.pack(side="right")

        self.chat = ctk.CTkTextbox(self, wrap="word", font=ctk.CTkFont(size=14))
        self.chat.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
        self.chat.tag_config("usuario", foreground=GREEN)
        self.chat.tag_config("nova", foreground=ACCENT)
        self.chat.configure(state="disabled")

        side = ctk.CTkFrame(self)
        side.grid(row=1, column=1, rowspan=3, sticky="nsew")
        heading(side, "Última acción").pack(fill="x", padx=12, pady=(10, 2))
        self.last_action = ctk.CTkLabel(side, text="Todavía no hay acciones.", anchor="w", justify="left",
                                        wraplength=300, text_color=MUTED)
        self.last_action.pack(fill="x", padx=12)
        side.bind("<Configure>", self._wrap_last_action)
        heading(side, "Registro reciente").pack(fill="x", padx=12, pady=(14, 2))
        self.log_box = ctk.CTkTextbox(side, wrap="word", font=ctk.CTkFont(size=12))
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.log_box.configure(state="disabled")

        entry_row = ctk.CTkFrame(self, fg_color="transparent")
        entry_row.grid(row=2, column=0, sticky="ew", padx=(0, 10), pady=(10, 0))
        entry_row.grid_columnconfigure(0, weight=1)
        self.entry = ctk.CTkEntry(entry_row, placeholder_text="Escribe una orden o pregunta…", height=38)
        self.entry.grid(row=0, column=0, sticky="ew")
        self.entry.bind("<Return>", lambda _e: self.send())
        ctk.CTkButton(entry_row, text="Enviar", width=90, height=38, command=self.send).grid(
            row=0, column=1, padx=(8, 0))

        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.grid(row=3, column=0, sticky="ew", padx=(0, 10), pady=(10, 0))
        controls.grid_columnconfigure(0, weight=1)
        self.listen_button = ctk.CTkButton(controls, text="🎤  Escuchar", height=56,
                                           font=ctk.CTkFont(size=20, weight="bold"), command=self.listen)
        self.listen_button.grid(row=0, column=0, sticky="ew")
        self.cancel_button = ctk.CTkButton(controls, text="Cancelar", width=100, height=56, fg_color="#7f1d1d",
                                           hover_color="#991b1b", command=app.assistant.cancel_all)
        self.cancel_button.grid(row=0, column=1, padx=(8, 0))
        toggles = ctk.CTkFrame(controls, fg_color="transparent")
        toggles.grid(row=1, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.wake_switch = ctk.CTkSwitch(toggles, text="Escucha continua con «Nova»", command=self.toggle_wake)
        self.wake_switch.pack(side="left", padx=(0, 24))
        self.speech_switch = ctk.CTkSwitch(toggles, text="Respuesta por voz", command=self.toggle_speech)
        self.speech_switch.pack(side="left")
        self.busy_label = ctk.CTkLabel(toggles, text="", text_color=MUTED)
        self.busy_label.pack(side="left", padx=18)
        self.sync_toggles()
        self.add_message("nova", "Hola, soy Nova. Escribe «ayuda» para ver lo que puedo hacer.")

    def _wrap_last_action(self, event) -> None:
        width = int(event.width / self.last_action._get_widget_scaling()) - 30
        self.last_action.configure(wraplength=max(120, width))

    def sync_toggles(self) -> None:
        voz = self.app.config_manager.section("voz")
        for switch, value in ((self.wake_switch, voz["escucha_continua"]),
                              (self.speech_switch, voz["respuesta_hablada"])):
            switch.select() if value else switch.deselect()
        self.wake_switch.configure(text=f"Escucha continua con «{voz['palabra_clave'].capitalize()}»")

    def _save_voice(self, key: str, value: bool) -> None:
        try:
            self.app.config_manager.set_value("voz", key, value)
        except (ConfigError, OSError) as exc:
            self.add_log("error", f"No se pudo guardar: {exc}")

    def toggle_wake(self) -> None:
        enabled = bool(self.wake_switch.get())
        self._save_voice("escucha_continua", enabled)
        if self.app.assistant.listener:
            self.app.assistant.listener.set_continuous(enabled)

    def toggle_speech(self) -> None:
        enabled = bool(self.speech_switch.get())
        self._save_voice("respuesta_hablada", enabled)
        if not enabled and self.app.assistant.speaker:
            self.app.assistant.speaker.stop()

    def send(self) -> None:
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, "end")
            self.app.assistant.submit(text)

    def listen(self) -> None:
        if self.app.assistant.speaker:
            self.app.assistant.speaker.stop()
        if self.app.assistant.listener:
            self.app.assistant.listener.listen_once()

    def _append(self, text: str, tag: str | None = None) -> None:
        self.chat.configure(state="normal")
        self.chat.insert("end", text, tag)
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def add_message(self, role: str, text: str) -> None:
        if self._streaming:
            self.stream_end()
        self._append(f"{'Tú' if role == 'usuario' else 'Nova'}  ·  {datetime.now():%H:%M}\n", role)
        self._append(text + "\n\n")

    def stream_start(self) -> None:
        self._streaming = True
        self._append(f"Nova  ·  {datetime.now():%H:%M}\n", "nova")

    def stream(self, piece: str) -> None:
        if self._streaming:
            self._append(piece)

    def stream_end(self) -> None:
        if self._streaming:
            self._streaming = False
            self._append("\n\n")

    def add_log(self, level: str, text: str) -> None:
        mark = {"error": "✖", "aviso": "⚠"}.get(level, "•")
        self._logs = (self._logs + [f"{datetime.now():%H:%M:%S} {mark} {text}"])[-100:]
        set_text(self.log_box, "\n".join(reversed(self._logs)))

    def set_last_action(self, command: str, result: str, status: str) -> None:
        short = result if len(result) <= 220 else result[:217] + "…"
        self.last_action.configure(text=f"{command[:100]}\n→ {short}", text_color=STATUS_COLORS.get(status, MUTED))
        self.add_log("error" if status == "error" else "info", f"{command[:60]}: {status}")

    def set_busy(self, busy: bool) -> None:
        self.busy_label.configure(text="Pensando…" if busy else "")

    def set_voice(self, state: str, text: str, color: str) -> None:
        self.mic_badge.configure(text=text, text_color=color)
        listening = state == "escuchando"
        self.listen_button.configure(text="🔴  Te escucho…" if listening else "🎤  Escuchar",
                                     fg_color=RED if listening else ["#3B8ED0", "#1F6AA5"])

    def set_ollama(self, text: str, color: str) -> None:
        self.ollama_badge.configure(text=text, text_color=color)
