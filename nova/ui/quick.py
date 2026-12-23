"""Accesos rápidos y ejecución de macros con progreso."""

from __future__ import annotations

import customtkinter as ctk

from ..macro_engine import describe_step, is_critical_step
from ..rules import Intent
from .common import CARD, MUTED, STATUS_COLORS, heading, set_text, title


class QuickPage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        title(self, "Accesos rápidos y macros").grid(row=0, column=0, sticky="w", pady=(0, 10))
        self.shortcuts = ctk.CTkFrame(self)
        self.shortcuts.grid(row=1, column=0, sticky="ew")
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=2, column=0, sticky="ew", pady=(14, 6))
        heading(row, "Macros disponibles").pack(side="left")
        ctk.CTkButton(row, text="Cancelar macro", fg_color="#7f1d1d", hover_color="#991b1b",
                      command=app.assistant.cancel_all).pack(side="right")
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=3, column=0, sticky="nsew")
        body.grid_columnconfigure((0, 1), weight=1, uniform="half")
        body.grid_rowconfigure(0, weight=1)
        self.macros = ctk.CTkScrollableFrame(body)
        self.macros.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ctk.CTkFrame(body)
        right.grid(row=0, column=1, sticky="nsew")
        self.progress_label = ctk.CTkLabel(right, text="Sin macro en marcha.", anchor="w", justify="left",
                                           wraplength=380)
        self.progress_label.pack(fill="x", padx=12, pady=(10, 4))
        self.progress = ctk.CTkProgressBar(right)
        self.progress.pack(fill="x", padx=12)
        self.progress.set(0)
        self.detail = ctk.CTkTextbox(right, wrap="word")
        self.detail.pack(fill="both", expand=True, padx=10, pady=10)
        set_text(self.detail, "Pulsa «Ver pasos» para revisar una macro antes de ejecutarla.")
        self._lines: list[str] = []
        self.rebuild()

    def rebuild(self) -> None:
        config = self.app.config_manager.snapshot()
        for frame in (self.shortcuts, self.macros):
            for child in frame.winfo_children():
                child.destroy()
        for index, item in enumerate(config["accesos_rapidos"]):
            self.shortcuts.grid_columnconfigure(index % 4, weight=1)
            ctk.CTkButton(self.shortcuts, text=item["etiqueta"], height=44,
                          command=lambda i=item: self.open_shortcut(i)).grid(
                row=index // 4, column=index % 4, sticky="ew", padx=6, pady=6)
        if not config["accesos_rapidos"]:
            ctk.CTkLabel(self.shortcuts, text="Añade accesos en Configuración.", text_color=MUTED).grid(pady=10)
        for key, macro in config["macros"].items():
            card = ctk.CTkFrame(self.macros, fg_color=CARD)
            card.pack(fill="x", pady=4)
            ctk.CTkLabel(card, text=macro["nombre"], font=ctk.CTkFont(weight="bold"), anchor="w").pack(
                fill="x", padx=10, pady=(6, 0))
            ctk.CTkLabel(card, text=macro.get("descripcion", ""), anchor="w", justify="left", wraplength=340,
                         text_color=MUTED).pack(fill="x", padx=10)
            buttons = ctk.CTkFrame(card, fg_color="transparent")
            buttons.pack(fill="x", padx=8, pady=6)
            ctk.CTkButton(buttons, text="Ejecutar", width=90,
                          command=lambda k=key: self.app.assistant.run_macro(k)).pack(side="left", padx=2)
            ctk.CTkButton(buttons, text="Ver pasos", width=90, fg_color="#475569",
                          command=lambda k=key: self.preview(k)).pack(side="left", padx=2)

    def open_shortcut(self, item: dict) -> None:
        target = item["destino"]
        if item["tipo"] == "web":
            web = self.app.config_manager.section("webs").get(target)
            target = web["url"] if web else target
        intent = Intent("open_app" if item["tipo"] == "app" else "open_web", target)
        # Fuera del hilo de la interfaz: abrir puede tardar.
        import threading

        threading.Thread(target=self.app.assistant.execute, daemon=True,
                         args=(intent, f"Acceso rápido: {item['etiqueta']}", "interfaz")).start()

    def preview(self, key: str) -> None:
        config = self.app.config_manager.snapshot()
        macro = config["macros"][key]
        lines = [f"{i}. {'⚠ ' if is_critical_step(s) else ''}{describe_step(s, config)}"
                 for i, s in enumerate(macro["pasos"], 1)]
        set_text(self.detail, macro["nombre"] + "\n\n" + "\n".join(lines))

    def macro_progress(self, key: str, index: int, total: int, text: str, state: str) -> None:
        if index == 1 and state == "en curso":
            self._lines = []
        done = index if state == "hecho" else index - 1
        self.progress.set(done / total)
        self.progress_label.configure(text=f"Paso {index} de {total}: {text}", text_color="#e2e8f0")
        line = f"{index}. {text} — {state}"
        if self._lines and self._lines[-1].startswith(f"{index}. "):
            self._lines[-1] = line
        else:
            self._lines.append(line)
        set_text(self.detail, "\n".join(self._lines))

    def macro_end(self, key: str, status: str, result: str) -> None:
        self.progress_label.configure(text=result, text_color=STATUS_COLORS.get(status, MUTED))
        if status == "ok":
            self.progress.set(1)
