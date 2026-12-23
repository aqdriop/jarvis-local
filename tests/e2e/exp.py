import json, subprocess, sys, tempfile, threading, time, wave
from pathlib import Path
from common import ROOT, check, finish, note
from nova import win32
from nova.macro_engine import InputDriver

work = Path(tempfile.mkdtemp())
TEXT = "¡Año nuevo, pingüino! ¿Qué tal? 😀 @#{}[]\\|€ y sigo escribiendo hasta el final."
win32.set_dpi_awareness()


def diana(label, focus_check, notepad=False):
    state = work / f"{label}.json"
    if notepad:
        process = subprocess.Popen(["notepad.exe"])
    else:
        process = subprocess.Popen([sys.executable, str(ROOT / "tests/e2e/diana.py"), str(state)])
    time.sleep(3)
    driver = InputDriver()
    window = driver.find_window(["Notepad" if notepad else "NovaDiana"])
    driver.activate(window)
    time.sleep(0.5)
    trace = []

    def focused():
        if focus_check:
            active = driver.active_window()
            trace.append(active.title if active else None)
        return True

    start = time.monotonic()
    driver.write(TEXT, threading.Event(), focused)
    typed = time.monotonic() - start
    reads = []
    for wait in (1, 3, 8):
        time.sleep(wait)
        if notepad:
            import pyautogui
            import tkinter as tk

            pyautogui.hotkey("ctrl", "a")
            pyautogui.hotkey("ctrl", "c")
            time.sleep(0.5)
            root = tk.Tk()
            reads.append(root.clipboard_get())
            root.destroy()
            break
        data = json.loads(state.read_text(encoding="utf-8"))
        reads.append((len(data["texto"]), len(data["teclas"]), data["texto"] == TEXT))
    process.kill()
    time.sleep(1)
    return f"escrito en {typed:.1f}s len={len(TEXT)} lecturas={reads} focos={set(trace)}"


def wake():
    import speech_recognition as sr
    from nova.voice import Transcriber, split_wake_word

    subprocess.run([sys.executable, str(ROOT / "scripts/descargar_modelo_vosk.py"), str(work)], check=True)
    transcriber = Transcriber()
    transcriber.load(str(work / "vosk-model-small-es-0.42"))
    voices = ["es_ES-davefx-medium", "es_ES-sharvard-medium", "es_MX-claude-high"]
    for voice in voices:
        subprocess.run([sys.executable, "-m", "piper.download_voices", voice, "--data-dir", str(work)], check=True)
    commands = ["abre youtube", "sube el volumen", "toma una captura", "bloquea el equipo", "qué hora es",
                "abre el bloc de notas", "ejecuta la macro nota de prueba", "pon el volumen al cuarenta"]
    for word in ("computadora", "asistente", "sistema"):
        scores = []
        for voice in voices:
            hits = 0
            for command in commands:
                path = work / "w.wav"
                subprocess.run([sys.executable, "-m", "piper", "-m", str(work / f"{voice}.onnx"), "-f", str(path),
                                "--", f"{word} {command}"], check=True, capture_output=True)
                with sr.AudioFile(str(path)) as source:
                    data = sr.Recognizer().record(source).get_raw_data(convert_rate=16000, convert_width=2)
                heard = transcriber.transcribe(b"\0" * 16000 + data + b"\0" * 16000)
                hits += bool(split_wake_word(heard, [word]))
            scores.append(f"{hits}/{len(commands)}")
        note(f"  palabra «{word}» reconocida: {scores}")
    return "listo"


check("sin comprobar foco", lambda: diana("a", False))
check("comprobando foco", lambda: diana("b", True))
check("notepad comprobando foco", lambda: diana("c", True, notepad=True))
check("palabras clave", wake)
finish("exp")
