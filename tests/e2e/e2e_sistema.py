"""Windows real: macros, ventanas, escritura Unicode, imagen, FAILSAFE, volumen y TTS."""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

from common import ROOT, check, finish, note

from nova import win32
from nova.actions import SystemActions
from nova.config_manager import ConfigManager
from nova.hotkey import Hotkey
from nova.macro_engine import MacroError, MacroRunner
from nova.voice import Speaker, VoiceError, list_microphones

win32.set_dpi_awareness()
work = Path(tempfile.mkdtemp(prefix="nova prueba ñ "))
config = ConfigManager(work / "config.json")
state_file = work / "estado.json"
data = config.snapshot()
data["aplicaciones"]["diana"] = {"nombre": "Diana", "alias": ["diana"], "rutas": [sys.executable],
                                 "argumentos": [str(ROOT / "tests/e2e/diana.py"), str(state_file)], "proceso": ""}
data["sistema"]["carpeta_capturas"] = str(work / "capturas")
config.save(data)
actions = SystemActions(config)
progress = []
runner = MacroRunner(actions, lambda *_: True, lambda *a: progress.append(a))
TEXT = "¡Año nuevo, pingüino! ¿Qué tal? 😀 @#{}[]\\|€"


def state():
    return json.loads(state_file.read_text(encoding="utf-8"))


def macro(*steps):
    return {"nombre": "e2e", "confirmar_inicio": False, "pasos": list(steps)}


WAIT = {"accion": "esperar_ventana", "titulo": "NovaDiana", "timeout": 20, "activar": True}


def macro_type():
    runner.run(macro({"accion": "abrir_app", "app": "diana"}, WAIT, {"accion": "esperar", "segundos": 1},
                     {"accion": "escribir", "texto": TEXT}, {"accion": "esperar", "segundos": 1},
                     {"accion": "captura"}), threading.Event())
    deadline = time.monotonic() + 15
    while state()["texto"] != TEXT and time.monotonic() < deadline:
        time.sleep(0.5)
    got = state()
    assert got["texto"] == TEXT, f"{got['texto']!r} teclas={''.join(got['teclas'])!r} progreso={progress[-4:]}"
    return repr(state()["texto"])


def macro_click():
    x, y, w, h = state()["cajas"]["azul"]
    runner.run(macro(WAIT, {"accion": "clic", "x": x + w // 2, "y": y + h // 2}), threading.Event())
    time.sleep(0.6)
    assert state()["azul"] == 1, state()
    return f"clic en {x + w // 2},{y + h // 2}"


def macro_image():
    from PIL import ImageGrab

    x, y, w, h = state()["cajas"]["rojo"]
    reference = work / "botón rojo.png"
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(reference)
    runner.run(macro(WAIT, {"accion": "clic_imagen", "imagen": str(reference), "timeout": 10, "confianza": 0.9}),
               threading.Event())
    time.sleep(0.6)
    assert state()["rojo"] == 1, state()
    return "localizada con opencv desde una ruta con tildes"


def image_missing():
    from PIL import Image

    reference = work / "nada.png"
    noise = Image.effect_noise((90, 90), 120).convert("RGB")
    noise.save(reference)
    try:
        runner.run(macro(WAIT, {"accion": "clic_imagen", "imagen": str(reference), "timeout": 3}), threading.Event())
    except MacroError as exc:
        return str(exc)
    raise AssertionError("debía fallar")


def failsafe():
    import pyautogui

    pyautogui.FAILSAFE = False  # solo en la prueba, para llevar el ratón a la esquina
    pyautogui.moveTo(0, 0)
    try:
        runner.run(macro(WAIT, {"accion": "teclas", "teclas": "ctrl+a"}), threading.Event())
    except MacroError as exc:
        pyautogui.FAILSAFE = False
        pyautogui.moveTo(500, 500)
        assert "emergencia" in str(exc), exc
        return str(exc)
    raise AssertionError("el FAILSAFE no actuó")


def close_window():
    windows = actions.find_windows("NovaDiana")
    assert len(windows) == 1, windows
    result = actions.close_windows(windows)
    assert not actions.find_windows("NovaDiana")
    return f"{result} proceso={windows[0].process}"


def notepad_macro():
    try:
        result = runner.run(config.section("macros")["nota_de_prueba"], threading.Event())
    finally:
        note("ventanas: " + str([(w.title, w.process) for w in win32.list_windows()]))
    return result


def close_notepad():
    windows = actions.find_windows("bloc_de_notas")
    try:
        return actions.close_windows(windows, timeout=3)
    except Exception as exc:
        return f"no se fuerza el cierre: {exc}"


def volume():
    out = []
    for name, call in (("nivel 40", lambda: actions.change_volume(level=40)),
                       ("subir 10", lambda: actions.change_volume(delta=10)),
                       ("silenciar", lambda: actions.set_mute(True)),
                       ("activar", lambda: actions.set_mute(False))):
        try:
            out.append(f"{name}: {call()}")
        except Exception as exc:
            out.append(f"{name}: {type(exc).__name__}: {exc}")
    return " | ".join(out)


def global_hotkey():
    import pyautogui

    pressed = threading.Event()
    hotkey = Hotkey("ctrl+alt+n", pressed.set)
    try:
        assert not hotkey.error, hotkey.error
        busy = Hotkey("ctrl+alt+n", lambda: None)
        assert "otro programa" in busy.error, busy.error
        pyautogui.hotkey("ctrl", "alt", "n")
        assert pressed.wait(5), "no llegó la pulsación"
    finally:
        hotkey.close()
    return "se registra, avisa si está ocupado y responde a la pulsación"


def tts():
    warnings, voices = [], []
    speaker = Speaker(config, warnings.append, voices.extend)
    speaker.request_voices()
    times = []
    for text in ("Hola, soy Nova. Esta es la primera frase de prueba.",
                 "Y esta es la segunda frase, para comprobar que el motor sigue hablando.",
                 "Tercera frase."):
        start = time.monotonic()
        speaker.say(text)
        while speaker.speaking.is_set() and time.monotonic() - start < 30:
            time.sleep(0.05)
        times.append(round(time.monotonic() - start, 2))
    speaker.say("Esta frase es muy larga y la voy a interrumpir. " * 8)
    time.sleep(3)
    start = time.monotonic()
    speaker.stop()
    while speaker.speaking.is_set() and time.monotonic() - start < 40:
        time.sleep(0.05)
    stopped = round(time.monotonic() - start, 2)
    speaker.close()
    assert all(1 < t < 20 for t in times) and stopped < 3, (times, stopped, warnings)
    return f"voces={[n for _, n in voices]} duraciones={times} parada_tras={stopped}s avisos={warnings}"


def microphones():
    try:
        return list_microphones()
    except (VoiceError, OSError) as exc:
        return f"error controlado: {exc}"


for name, function in (("macro escribir Unicode", macro_type), ("macro clic", macro_click),
                       ("macro clic_imagen", macro_image), ("imagen ausente", image_missing),
                       ("FAILSAFE", failsafe), ("cerrar ventana", close_window),
                       ("macro Bloc de notas", notepad_macro), ("cerrar Bloc de notas", close_notepad),
                       ("volumen", volume), ("atajo global", global_hotkey),
                       ("TTS", tts), ("micrófonos", microphones)):
    check(name, function)
note(f"capturas: {[p.name for p in (work / 'capturas').glob('*.png')]}")
finish("e2e-sistema")
