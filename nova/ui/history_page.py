"""Historial de solo lectura: consultarlo nunca vuelve a ejecutar nada."""

from __future__ import annotations

from tkinter import messagebox

import customtkinter as ctk

from .common import set_text, title, STATUS_COLORS


class HistoryPage(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", pady=(0, 10))
        title(header, "Historial de comandos").pack(side="left")
        ctk.CTkButton(header, text="Borrar historial", width=130, fg_color="#7f1d1d", hover_color="#991b1b",
                      command=self.clear).pack(side="right")
        self.filter = ctk.CTkSegmentedButton(header, values=["Todo", "Errores"], command=lambda _v: self.refresh())
        self.filter.set("Todo")
        self.filter.pack(side="right", padx=10)
        self.box = ctk.CTkTextbox(self, wrap="word", font=ctk.CTkFont(size=13))
        self.box.pack(fill="both", expand=True)
        for status, color in STATUS_COLORS.items():
            self.box.tag_config(status, foreground=color)

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        entries = self.app.assistant.history.entries(200)
        if self.filter.get() == "Errores":
            entries = [e for e in entries if e.get("estado") == "error"]
        set_text(self.box, "" if entries else "No hay entradas.", readonly=False)
        for entry in entries:
            status = str(entry.get("estado", ""))
            self.box.insert("end", f"{entry.get('fecha', '')}  ·  {entry.get('origen', '')}  ·  ")
            self.box.insert("end", status.upper() + "\n", status)
            self.box.insert("end", f"  Orden: {entry.get('comando', '')}\n"
                                  f"  Resultado: {entry.get('resultado', '')}\n\n")
        self.box.configure(state="disabled")

    def clear(self) -> None:
        if messagebox.askyesno("Borrar historial", "Se borrará todo el historial. ¿Continuar?", parent=self):
            self.app.assistant.history.clear()
            self.refresh()
