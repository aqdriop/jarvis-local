"""Utilidades comunes: configuración temporal, Ollama falso y acciones simuladas."""

from __future__ import annotations

import copy
import json
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from nova.actions import SystemActions
from nova.config_manager import DEFAULT_CONFIG, ConfigManager


def temp_config(testcase, **overrides) -> ConfigManager:
    folder = tempfile.TemporaryDirectory()
    testcase.addCleanup(folder.cleanup)
    data = copy.deepcopy(DEFAULT_CONFIG)
    for section, values in overrides.items():
        data[section].update(values)
    path = Path(folder.name) / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return ConfigManager(path)


class FakeOllama:
    """Servidor HTTP mínimo que imita /api/tags, /api/chat y /api/pull."""

    def __init__(self):
        self.models = [{"name": "qwen2.5:1.5b"}]
        self.replies: list[str] = []
        self.requests: list[tuple[str, dict]] = []
        self.delay = 0.0
        self.complete = True
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"models": outer.models}).encode())

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, body))
                self.send_response(200)
                self.end_headers()
                if self.path == "/api/pull":
                    lines = [{"status": "pulling", "total": 10, "completed": 5}, {"status": "success"}]
                else:
                    reply = outer.replies.pop(0) if outer.replies else "Hola desde la IA."
                    # Una lista son llamadas a herramientas: [(nombre, argumentos), …]
                    message = {"content": reply} if isinstance(reply, str) else {"content": "", "tool_calls": [
                        {"function": {"name": n, "arguments": a}} for n, a in reply]}
                    lines = [{"message": message, "done": False}]
                    if outer.complete:
                        lines.append({"message": {"content": ""}, "done": True})
                try:
                    for line in lines:
                        time.sleep(outer.delay)
                        self.wfile.write((json.dumps(line) + "\n").encode())
                        self.wfile.flush()
                except OSError:
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class FakeActions(SystemActions):
    """Registra las operaciones sin tocar el sistema."""

    def __init__(self, config):
        super().__init__(config)
        self.calls: list[tuple] = []

    def resolve_app(self, key):
        self.app_info(key)
        return f"C:/falso/{key}.exe"

    def open_app(self, key):
        self.calls.append(("open_app", key))
        return f"He abierto {key}."

    def open_url(self, url):
        self.calls.append(("open_url", url))
        return f"He abierto {url}"

    def change_volume(self, delta=None, level=None):
        self.calls.append(("volume", delta, level))
        return "Volumen."

    def set_mute(self, mute):
        self.calls.append(("mute", mute))
        return "Silencio."

    def screenshot(self):
        self.calls.append(("screenshot",))
        return "Captura."

    def lock(self):
        self.calls.append(("lock",))
        return "Bloqueado."


def wait_until(condition, timeout=5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False
