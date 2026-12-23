"""Sirve la interfaz en el navegador con datos simulados (no controla el equipo).

    python scripts/vista_previa.py [puerto]   y abre  http://localhost:PUERTO/?demo
"""

import functools
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "nova" / "ui" / "web"


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/":
            self.path = "/?demo"
            self.send_response(302)
            self.send_header("Location", "/?demo")
            self.end_headers()
            return
        super().do_GET()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    ThreadingHTTPServer(("0.0.0.0", port), functools.partial(Handler, directory=str(WEB))).serve_forever()
