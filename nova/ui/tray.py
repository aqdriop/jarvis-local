"""Icono junto al reloj: para que Nova siga atenta a los avisos con la ventana cerrada."""

from __future__ import annotations

from . import logo

LABELS = {"es": ("Abrir Nova", "Salir"), "en": ("Open Nova", "Quit"), "de": ("Nova öffnen", "Beenden"),
          "fr": ("Ouvrir Nova", "Quitter")}


class Tray:
    def __init__(self, language, on_open, on_quit):
        """``language`` es una función: el menú sigue al idioma elegido en ese momento."""
        import pystray

        menu = pystray.Menu(
            pystray.MenuItem(lambda item: LABELS[language()][0], lambda *_: on_open(), default=True),
            pystray.MenuItem(lambda item: LABELS[language()][1], lambda *_: on_quit()),
        )
        self._icon = pystray.Icon("NovaAI", logo.draw().resize((64, 64)), "Nova AI", menu)
        self._icon.run_detached()

    def close(self) -> None:
        self._icon.stop()
