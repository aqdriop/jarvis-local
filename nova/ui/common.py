"""Colores, textos y diálogos compartidos."""

from __future__ import annotations

import customtkinter as ctk

from ..events import ConfirmRequest

ACCENT = "#22d3ee"
MUTED = "#8b98a9"
CARD = "#1b2230"
GREEN = "#34d399"
AMBER = "#fbbf24"
RED = "#f87171"
BLUE = "#60a5fa"
STATUS_COLORS = {"ok": GREEN, "error": RED, "cancelado": AMBER, "aclaración": BLUE}


def title(parent, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(size=22, weight="bold"), anchor="w")


def heading(parent, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(size=14, weight="bold"), anchor="w",
                        text_color=ACCENT)


def set_text(box: ctk.CTkTextbox, text: str, readonly: bool = True) -> None:
    box.configure(state="normal")
    box.delete("1.0", "end")
    box.insert("1.0", text)
    if readonly:
        box.configure(state="disabled")


class ConfirmDialog(ctk.CTkToplevel):
    """Diálogo visible y siempre encima. Cerrarlo equivale a cancelar."""

    def __init__(self, master, request: ConfirmRequest):
        super().__init__(master)
        self.request = request
        self.title(request.title)
        self.geometry("520x380")
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", lambda: self._answer(False))
        self.bind("<Escape>", lambda _e: self._answer(False))
        ctk.CTkLabel(self, text=request.title, font=ctk.CTkFont(size=17, weight="bold"),
                     wraplength=480).pack(padx=20, pady=(16, 8))
        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(side="bottom", pady=14)
        ctk.CTkButton(buttons, text="Cancelar", fg_color="#475569", hover_color="#64748b",
                      command=lambda: self._answer(False)).pack(side="left", padx=8)
        ctk.CTkButton(buttons, text="Sí, continuar", command=lambda: self._answer(True)).pack(side="left", padx=8)
        body = ctk.CTkTextbox(self, wrap="word")
        body.pack(fill="both", expand=True, padx=20)
        set_text(body, request.message)
        self.after(150, self._grab)
        self._watch()

    def _grab(self) -> None:
        if self.winfo_exists():
            self.lift()
            self.focus_force()

    def _watch(self) -> None:
        """Se cierra solo si el hilo de trabajo cancela o caduca la petición."""
        if self.request.done.is_set():
            self.destroy()
        else:
            self.after(200, self._watch)

    def _answer(self, accepted: bool) -> None:
        self.request.answer(accepted)
        self.destroy()
