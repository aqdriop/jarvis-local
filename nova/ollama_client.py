"""Cliente HTTP de Ollama (solo este equipo) y gestión del proceso ``ollama serve``."""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Iterator
from urllib.parse import urlsplit

from . import win32
from .config_manager import expand_path, is_loopback_url

STOPPED = "apagado"
STARTING = "iniciando"
EXTERNAL = "activo"
OWNED = "iniciado por Nova"


# Mismo contexto en todas las llamadas: si cambiara, Ollama volvería a cargar el modelo.
NUM_CTX = 8192  # las herramientas y la información del equipo no caben en menos
KEEP_ALIVE = "30m"  # el modelo sigue en memoria entre preguntas


class OllamaError(RuntimeError):
    pass


class Cancelled(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def is_cloud_model(name: str, info: dict | None = None) -> bool:
    """Los modelos «cloud» de Ollama envían las consultas fuera del equipo."""
    info = info or {}
    lowered = name.lower()
    return lowered.endswith((":cloud", "-cloud")) or bool(info.get("remote_host") or info.get("remote_model"))


class OllamaClient:
    def __init__(self, url: str = "http://localhost:11434"):
        if not is_loopback_url(url):
            raise OllamaError("La URL de Ollama debe apuntar a este equipo.")
        parts = urlsplit(url)
        # «localhost» puede resolver primero a ::1 en Windows y Ollama escucha en IPv4.
        host = "127.0.0.1" if parts.hostname == "localhost" else parts.hostname
        if ":" in host:
            host = f"[{host}]"
        self.address = f"{host}:{parts.port or 11434}"
        self.base = f"http://{self.address}"
        # Sin proxy del sistema ni redirecciones: nada puede salir del equipo.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def _open(self, path: str, payload: dict | None = None, timeout: float = 10):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(self.base + path, data=data,
                                         headers={"Content-Type": "application/json"})
        try:
            return self._opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("error", "")
            except (ValueError, AttributeError, OSError):
                detail = ""
            raise OllamaError(detail or f"Ollama respondió con el error {exc.code}.") from exc
        except (urllib.error.URLError, OSError) as exc:
            if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
                raise OllamaError("Ollama ha tardado demasiado en responder.") from exc
            raise OllamaError("No se puede conectar con Ollama.") from exc

    def is_alive(self, timeout: float = 1.5) -> bool:
        try:
            with self._open("/api/tags", timeout=timeout) as response:
                return isinstance(json.load(response).get("models"), list)
        except (OllamaError, ValueError, OSError, AttributeError):
            return False

    def list_models(self) -> list[str]:
        """Modelos locales instalados (se excluyen los modelos en la nube)."""
        try:
            with self._open("/api/tags") as response:
                models = json.load(response).get("models", [])
        except (ValueError, OSError) as exc:
            raise OllamaError("Respuesta no válida de Ollama.") from exc
        return sorted(m["name"] for m in models if m.get("name") and not is_cloud_model(m["name"], m))

    @staticmethod
    def has_model(model: str, installed: list[str]) -> bool:
        wanted = model if ":" in model else model + ":latest"
        return wanted in installed

    def _stream(self, path: str, payload: dict, cancel: threading.Event, timeout: float) -> Iterator[dict]:
        """Lee NDJSON en otro hilo para que cancelar no dependa del servidor."""
        items: queue.Queue = queue.Queue()
        abandoned = threading.Event()

        def reader() -> None:
            try:
                with self._open(path, payload, timeout) as response:
                    for line in response:
                        if abandoned.is_set() or cancel.is_set():
                            return
                        if line.strip():
                            items.put(json.loads(line))
                items.put(None)
            except Exception as exc:  # se entrega al hilo consumidor
                items.put(exc)

        threading.Thread(target=reader, daemon=True, name="ollama-stream").start()
        try:
            while True:
                if cancel.is_set():
                    raise Cancelled()
                try:
                    item = items.get(timeout=0.1)
                except queue.Empty:
                    continue
                if item is None:
                    return
                if isinstance(item, OllamaError):
                    raise item
                if isinstance(item, Exception):
                    raise OllamaError(f"Se interrumpió la respuesta de Ollama: {item}") from item
                if item.get("error"):
                    raise OllamaError(str(item["error"]))
                yield item
        finally:
            abandoned.set()

    def chat(self, model: str, messages: list[dict], cancel: threading.Event,
             on_text: Callable[[str], None] | None = None, schema: dict | None = None,
             options: dict | None = None) -> str:
        if is_cloud_model(model):
            raise OllamaError("Los modelos en la nube están desactivados para proteger tu privacidad.")
        payload: dict = {"model": model, "messages": messages, "stream": True, "keep_alive": KEEP_ALIVE,
                         "options": {"temperature": 0 if schema else 0.6, "num_ctx": NUM_CTX,
                                     "num_predict": 120 if schema else 320, **(options or {})}}
        if schema:
            payload["format"] = schema
        parts: list[str] = []
        done = False
        # Sin gráfica, cargar el modelo de visión y leer una imagen puede pasar de tres minutos.
        for item in self._stream("/api/chat", payload, cancel, timeout=600):
            piece = item.get("message", {}).get("content", "")
            if piece:
                parts.append(piece)
                if on_text:
                    on_text(piece)
            done = done or bool(item.get("done"))
        if not done:
            raise OllamaError("La respuesta de Ollama quedó incompleta.")
        return "".join(parts).strip()

    def chat_agent(self, model: str, messages: list[dict], tools: list[dict], cancel: threading.Event,
                   on_text: Callable[[str], None], on_think: Callable[[str], None]) -> tuple[str, list[dict]]:
        """Un turno con herramientas: (texto, llamadas pedidas por el modelo)."""
        if is_cloud_model(model):
            raise OllamaError("Los modelos en la nube están desactivados para proteger tu privacidad.")
        payload: dict = {"model": model, "messages": messages, "tools": tools, "stream": True,
                         "keep_alive": KEEP_ALIVE,
                         "options": {"temperature": 0.2, "num_ctx": NUM_CTX, "num_predict": 3000}}
        if model.split("/")[-1].startswith(("qwen3", "deepseek-r1", "gpt-oss")):
            payload["think"] = True
        content, calls, done = [], [], False
        for item in self._stream("/api/chat", payload, cancel, timeout=600):
            message = item.get("message", {})
            if message.get("thinking"):
                on_think(message["thinking"])
            if message.get("content"):
                content.append(message["content"])
                on_text(message["content"])
            calls += message.get("tool_calls") or []
            done = done or bool(item.get("done"))
        if not done:
            raise OllamaError("La respuesta de Ollama quedó incompleta.")
        return "".join(content).strip(), calls

    def warm(self, model: str, system: str, cancel: threading.Event,
             tools: list[dict] | None = None) -> None:
        """Carga el modelo y procesa las instrucciones antes de la primera pregunta."""
        if is_cloud_model(model):
            return
        payload = {"model": model, "messages": [{"role": "system", "content": system}], "stream": True,
                   "keep_alive": KEEP_ALIVE, "options": {"num_ctx": NUM_CTX, "num_predict": 1}}
        if tools:
            payload["tools"] = tools
        for _item in self._stream("/api/chat", payload, cancel, timeout=180):
            pass

    def pull(self, model: str, cancel: threading.Event, on_progress: Callable[[str], None]) -> None:
        """Descarga un modelo. Solo debe llamarse tras confirmación del usuario."""
        if is_cloud_model(model):
            raise OllamaError("Los modelos en la nube no están permitidos.")
        status = ""
        for item in self._stream("/api/pull", {"model": model, "stream": True}, cancel, timeout=600):
            status = str(item.get("status", ""))
            total, completed = item.get("total"), item.get("completed")
            percent = f" {completed * 100 // total}%" if total and completed is not None else ""
            on_progress(status + percent)
        if status != "success":
            raise OllamaError("La descarga del modelo no terminó correctamente.")


class OllamaServer:
    """Arranca Ollama solo si no está activo y detiene únicamente lo que arrancó."""

    def __init__(self, client: OllamaClient, configured_path: str = "", startup_timeout: float = 30,
                 popen: Callable = subprocess.Popen):
        self.client = client
        self.configured_path = configured_path
        self.startup_timeout = startup_timeout
        self._popen = popen
        self._process = None
        self._job = None
        self._lock = threading.Lock()
        self._closing = threading.Event()
        self.state = STOPPED
        self.error = ""

    def find_executable(self) -> str | None:
        if self.configured_path.strip():
            path = expand_path(self.configured_path)
            return str(path) if path.is_file() else None
        found = shutil.which("ollama")
        if found:
            return found
        local = os.environ.get("LOCALAPPDATA")
        if local:
            default = Path(local) / "Programs" / "Ollama" / "ollama.exe"
            if default.is_file():
                return str(default)
        return None

    def ensure_running(self) -> str:
        with self._lock:
            self.error = ""
            if self.client.is_alive():
                return self._refresh(alive=True)
            if self._closing.is_set():
                return self.state
            self._kill_own()  # un proceso propio que no responde
            executable = self.find_executable()
            if not executable:
                self.state = STOPPED
                self.error = ("No se encontró Ollama. Instálalo desde https://ollama.com/download/windows "
                              "o indica la ruta de ollama.exe en Configuración.")
                return self.state
            self.state = STARTING
            environment = dict(os.environ, OLLAMA_HOST=self.client.address, OLLAMA_NO_CLOUD="1")
            try:
                self._process = self._popen(
                    [executable, "serve"],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=environment,
                )
            except OSError as exc:
                self.state = STOPPED
                self.error = f"No se pudo iniciar Ollama: {exc}"
                return self.state
            # El objeto de trabajo incluye los procesos hijos que cargan los modelos.
            self._job = win32.create_kill_job(self._process)
            deadline = time.monotonic() + self.startup_timeout
            while time.monotonic() < deadline and not self._closing.is_set():
                if self.client.is_alive():
                    return self._refresh(alive=True)
                if self._process.poll() is not None:
                    break
                self._closing.wait(0.4)
            code = self._process.poll()
            self._kill_own()
            self.state = STOPPED
            self.error = (f"Ollama terminó al arrancar (código {code})." if code is not None
                          else f"Ollama no respondió en {self.startup_timeout:.0f} segundos.")
            return self.state

    def _refresh(self, alive: bool) -> str:
        own_running = self._process is not None and self._process.poll() is None
        if not alive:
            self.state = STOPPED
        elif own_running:
            self.state = OWNED
        else:
            self.state = EXTERNAL
        return self.state

    def refresh(self) -> str:
        """Actualiza el estado sin arrancar nada."""
        if not self._lock.acquire(blocking=False):
            return self.state
        try:
            return self._refresh(self.client.is_alive())
        finally:
            self._lock.release()

    def _kill_own(self) -> None:
        process, job = self._process, self._job
        self._process = self._job = None
        if process is None:
            return
        if job:
            win32.terminate_job(job)
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()

    def stop(self) -> None:
        """Al cerrar Nova: nunca toca un servidor que no inició esta instancia."""
        self._closing.set()
        with self._lock:
            self._kill_own()
            self.state = STOPPED
