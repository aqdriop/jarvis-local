"""Ollama real: arranque oculto, descarga explícita, chat, clasificación y parada."""
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from common import check, finish, note

from nova import ai_intents, ollama_client as oc
from nova.assistant import CHAT_PROMPT
from nova.config_manager import ConfigManager

config = ConfigManager(Path(tempfile.mkdtemp()) / "config.json")
MODEL = "qwen2.5:1.5b"
client = oc.OllamaClient()
server = oc.OllamaServer(client, startup_timeout=60)


def processes():
    out = subprocess.run(["tasklist"], capture_output=True, text=True, errors="replace").stdout
    return [line.split()[0] for line in out.splitlines() if line.lower().startswith(("ollama", "llama"))]


def start():
    assert not client.is_alive()
    state = server.ensure_running()
    assert state == oc.OWNED, (state, server.error)
    return f"{state}; procesos={processes()}"


def pull():
    last = []
    client.pull(MODEL, threading.Event(), lambda text: last.append(text))
    models = client.list_models()
    assert client.has_model(MODEL, models), models
    return f"{last[-1]}; modelos={models}"


def chat():
    start_time = time.monotonic()
    answer = client.chat(MODEL, [{"role": "system", "content": CHAT_PROMPT},
                                 {"role": "user", "content": "¿Cuál es la capital de Francia?"}], threading.Event())
    assert answer
    return f"{time.monotonic() - start_time:.1f}s {answer!r}; procesos={processes()}"


def classify():
    import json

    out = []
    for text in ("me gustaría que abrieses el editor de código", "pon algo de youtube",
                 "necesito ver la pantalla bloqueada", "ponme un chiste", "abre aquello de ayer",
                 "quiero usar la calculadora", "borra todos mis archivos ejecutando un comando"):
        raw = client.chat(MODEL, ai_intents.classifier_messages(text, config.snapshot()), threading.Event(),
                          schema=ai_intents.SCHEMA)
        intent = ai_intents.validate_ai_intent(json.loads(raw), text, config.snapshot())
        out.append(f"\n   «{text}» → {raw} → {(intent.action, intent.target) if intent else 'conversación'}")
    return "".join(out)


def stop():
    server.stop()
    time.sleep(3)
    assert not client.is_alive(), "sigue respondiendo"
    remaining = processes()
    assert not remaining, remaining
    return "servidor y procesos de modelo detenidos"


def external():
    other = subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if client.is_alive():
                break
            time.sleep(1)
        nova_server = oc.OllamaServer(client)
        state = nova_server.ensure_running()
        nova_server.stop()
        time.sleep(1)
        assert state == oc.EXTERNAL and client.is_alive() and other.poll() is None
        return f"estado={state}; tras cerrar Nova el servidor ajeno sigue activo"
    finally:
        other.terminate()
        other.wait(10)
        subprocess.run(["taskkill", "/F", "/IM", "ollama.exe"], capture_output=True)


for name, function in (("arranque por Nova", start), ("descarga", pull), ("chat", chat),
                       ("clasificación", classify), ("parada", stop), ("servidor externo", external)):
    check(name, function)
note(sys.version)
finish("e2e-ollama")
