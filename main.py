"""Punto de entrada de Nova AI. Para abrir sin consola usa ``main.pyw``."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from nova import win32
from nova.config_manager import PROJECT_DIR


def setup_logging() -> None:
    folder = PROJECT_DIR / "datos"
    folder.mkdir(exist_ok=True)
    handler = RotatingFileHandler(folder / "nova.log", maxBytes=500_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.excepthook = lambda *info: logging.critical("Error no controlado", exc_info=info)


def diagnose(arguments: list[str]) -> int:
    from nova import diagnostico

    correct, text = diagnostico.run(Path(arguments[0]) if arguments else None)
    if not arguments:
        win32.message_box(text[:1500], "Diagnóstico de Nova AI")
    else:
        print(text)
    return 0 if correct else 1


def main() -> int:
    setup_logging()
    if sys.version_info < (3, 11):
        win32.message_box("Nova AI necesita Python 3.11 de 64 bits.")
        return 1
    win32.set_dpi_awareness()
    if "--diagnostico" in sys.argv:
        return diagnose(sys.argv[sys.argv.index("--diagnostico") + 1:])
    hidden = "--oculta" in sys.argv
    if not win32.claim_single_instance():
        if not hidden:
            win32.ask_running_instance_to_show()  # puede estar escondida junto al reloj
        return 0
    try:
        from nova.ui.app import run
    except ImportError as exc:
        logging.exception("Dependencias incompletas")
        win32.message_box(f"Falta una dependencia: {exc.name or exc}\n\nEjecuta:\n"
                          "python -m pip install -r requirements.txt")
        return 1
    try:
        run(hidden=hidden)
    except Exception as exc:
        logging.exception("Nova AI se ha cerrado por un error")
        win32.message_box(f"Nova AI se ha cerrado por un error:\n{exc}\n\nDetalles en datos\\nova.log\n\n"
                          "Si menciona WebView2, instálalo desde "
                          "https://developer.microsoft.com/microsoft-edge/webview2/")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
