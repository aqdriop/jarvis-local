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


def latency():
    """Segundos hasta poder leer la primera frase: en frío y esperando todo (antes) frente a ahora."""
    import json
    import urllib.request

    from nova.assistant import SentenceSplitter

    def unload():
        body = json.dumps({"model": MODEL, "keep_alive": 0}).encode()
        urllib.request.urlopen(f"{client.url}/api/generate" if hasattr(client, "url")
                               else "http://localhost:11434/api/generate", data=body, timeout=30).read()
        time.sleep(3)

    def ask(question):
        splitter, first = SentenceSplitter(), []
        begin = time.monotonic()

        def on_text(piece):
            if splitter.feed(piece) and not first:
                first.append(time.monotonic() - begin)

        client.chat(MODEL, [{"role": "system", "content": CHAT_PROMPT}, {"role": "user", "content": question}],
                    threading.Event(), on_text=on_text)
        total = time.monotonic() - begin
        return (first[0] if first else total), total

    question = "¿Por qué el cielo es azul?"
    unload()
    cold = ask(question)
    unload()
    client.warm(MODEL, CHAT_PROMPT, threading.Event())
    warm = ask(question)
    return (f"antes (modelo sin cargar, voz al final): {cold[1]:.1f}s | ahora (precargado, voz por frases): "
            f"{warm[0]:.1f}s hasta la primera frase, {warm[1]:.1f}s en total")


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


def plan_files():
    """Cuánto acierta el modelo pequeño con órdenes de archivos dichas libremente."""
    import json

    out = []
    for text in ("me vendría bien en documentos una carpeta Recetas, créamela",
                 "quiero que metas en descargas una carpeta llamada Juegos y crees dentro un archivo lista",
                 "ya no quiero el archivo borrador, quítalo de mis documentos",
                 "guárdame el archivo notas moviéndolo a la carpeta Antiguo"):
        raw = client.chat(MODEL, ai_intents.file_messages(text), threading.Event(), schema=ai_intents.FILE_SCHEMA)
        steps = ai_intents.validate_file_plan(json.loads(raw), text)
        out.append(f"\n   «{text}» → {[(s.kind, s.name, s.where, s.dest) for s in steps] or 'rechazado: ' + raw}")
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
                       ("latencia", latency), ("clasificación", classify), ("plan de archivos", plan_files),
                       ("parada", stop),
                       ("servidor externo", external)):
    check(name, function)
note(sys.version)
finish("e2e-ollama")
