"""Prueba el agente con un modelo real sobre carpetas de mentira: ``python scripts/evaluar_agente.py qwen2.5:7b``.

Hace falta Ollama en marcha y el modelo descargado. No toca tus archivos.
"""

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nova.assistant import Assistant  # noqa: E402
from nova.config_manager import DEFAULT_CONFIG, ConfigManager  # noqa: E402
from nova.events import EventBus  # noqa: E402
from nova.files import FileManager  # noqa: E402
from nova.history import History  # noqa: E402

AGENDA = dict  # la pone main()
SCENARIOS = [
    ("Crea una carpeta en mi escritorio llamada cocina y adentro haya un script de py llamado ejecutador",
     lambda d: (d / "cocina" / "ejecutador.py").is_file()),
    ("edita la carpeta en mi escritorio llamada cocina y adentro haya un script de py llamado ejecutador,"
     "y ponle el nombre de Agua", lambda d: (d / "Agua" / "ejecutador.py").is_file() and not (d / "cocina").exists()),
    ("haz que el script ejecutador de la carpeta Agua imprima los números del 1 al 5",
     lambda d: "5" in (d / "Agua" / "ejecutador.py").read_text(encoding="utf-8")
     or "6" in (d / "Agua" / "ejecutador.py").read_text(encoding="utf-8")),
    ("ordena los archivos sueltos de mi escritorio: las fotos en una carpeta Fotos y los textos en una carpeta Textos",
     lambda d: (d / "Fotos" / "playa.jpg").is_file() and (d / "Textos" / "lista.txt").is_file()),
    ("borra la carpeta Basura de mi escritorio", lambda d: not (d / "Basura").exists()),
    ("¿cuánto es 7 por 8?", lambda d: True),
    ("avísame en 20 minutos de sacar la pizza del horno",
     lambda d: any("pizza" in r["texto"].lower() for r in AGENDA()["recordatorios"])),
    ("crea una rutina llamada modo estudio que abra YouTube y ponga el volumen a 20, cada día a las 17:00",
     lambda d: any(r["hora"] == "17:00" for r in AGENDA()["rutinas"])),
]


def main(model: str) -> int:
    root = Path(tempfile.mkdtemp()).resolve()
    known = {n: root / "yo" / n for n in ("escritorio", "documentos", "descargas", "imagenes", "musica", "videos")}
    for folder in known.values():
        folder.mkdir(parents=True)
    desktop = known["escritorio"]
    (desktop / "playa.jpg").write_bytes(b"x")
    (desktop / "lista.txt").write_text("pan", encoding="utf-8")
    (desktop / "Basura").mkdir()
    data = json.loads(json.dumps(DEFAULT_CONFIG))
    data["ollama"]["modelo"] = model
    data["voz"]["respuesta_hablada"] = False
    (root / "config.json").write_text(json.dumps(data), encoding="utf-8")
    config = ConfigManager(root / "config.json")
    events = EventBus()
    history = History(root / "historial.jsonl")
    manager = FileManager(root / "nova" / "datos", root / "nova", known=known, protected=[], home=root / "yo")
    assistant = Assistant(config, events, history, start_voice=False, file_manager=manager)
    passed = 0
    global AGENDA
    AGENDA = assistant.agenda.snapshot
    for text, check in SCENARIOS:
        before, started, thinking, commands, said = len(history.entries()), time.monotonic(), [], [], []
        assistant.submit(text)
        while len(history.entries()) == before and time.monotonic() - started < 900:
            while not events.queue.empty():
                event = events.queue.get()
                if event.name == "confirm":
                    event.data[0].answer(True)
                elif event.name == "think":
                    thinking.append(event.data[0])
                elif event.name == "terminal":
                    commands.append(f"{event.data[2]}: {event.data[0][:150]!r}")
            time.sleep(0.05)
        try:
            ok = bool(check(desktop))
        except OSError:
            ok = False
        passed += ok
        entry = history.entries()[0] if len(history.entries()) > before else {"resultado": "sin terminar"}
        said = entry["resultado"].replace("\n", " ")[:200]
        print(f"{'OK   ' if ok else 'FALLO'} [{model}] {time.monotonic() - started:.0f}s «{text}»")
        for command in commands:
            print(f"        {command}")
        print(f"        → {said}  (pensamiento: {len(''.join(thinking))} caracteres)", flush=True)
    print(f"RESULTADO {model}: {passed}/{len(SCENARIOS)}")
    assistant.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
