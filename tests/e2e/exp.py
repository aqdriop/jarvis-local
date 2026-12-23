import json, subprocess, sys, tempfile, threading, time, wave
from pathlib import Path
from common import ROOT, check, finish, note
from nova import win32

work = Path(tempfile.mkdtemp())


def typing():
    log = work / "keys.json"
    script = work / "k.py"
    script.write_text(
        "import tkinter as tk, json, sys\n"
        "r=tk.Tk(); r.title('Teclas'); e=tk.Entry(r,width=60); e.pack(); L=[]\n"
        "e.bind('<KeyPress>', lambda ev: L.append([ev.keysym, ev.char, ev.keycode]))\n"
        "def d():\n    open(sys.argv[1],'w').write(json.dumps({'t':e.get(),'k':L})); r.after(200,d)\n"
        "e.focus_force(); d(); r.mainloop()\n")
    out = []
    for text in ("ab!cd", "a ¡Año! ¿ü? @# x", "hola {}[]\\|€ fin", "x 😀 y"):
        process = subprocess.Popen([sys.executable, str(script), str(log)])
        time.sleep(2)
        window = next(w for w in win32.list_windows() if w.title == "Teclas")
        win32.activate_window(window.handle)
        time.sleep(0.5)
        for char in text:
            win32.type_character(char)
            time.sleep(0.02)
        time.sleep(1.5)
        data = json.loads(log.read_text())
        out.append(f"\n  {text!r} -> {data['t']!r} teclas={data['k'][:12]}")
        process.kill()
    return "".join(out)


def notepad():
    import pyautogui
    import tkinter as tk

    text = "Hola! ¿Qué tal? ¡Año nuevo, pingüino! @#{}€ 😀 fin."
    process = subprocess.Popen(["notepad.exe"])
    time.sleep(3)
    window = next(w for w in win32.list_windows() if "Notepad" in w.title)
    win32.activate_window(window.handle)
    time.sleep(0.5)
    for char in text:
        win32.type_character(char)
        time.sleep(0.01)
    time.sleep(1)
    pyautogui.hotkey("ctrl", "a")
    pyautogui.hotkey("ctrl", "c")
    time.sleep(0.5)
    root = tk.Tk()
    got = root.clipboard_get()
    root.destroy()
    process.kill()
    return f"igual={got == text} {got!r}"


def audio():
    import pyttsx3
    from nova.voice import list_microphones

    engine = pyttsx3.init()
    out = [str(list_microphones())]
    for text in ("first test sentence", "second test sentence", "third one"):
        start = time.monotonic()
        done = threading.Event()
        threading.Timer(20, lambda: done.is_set() or (note("  runAndWait colgado >20s"), finish("exp"))).start()
        engine.say(text)
        engine.runAndWait()
        done.set()
        out.append(f"{time.monotonic() - start:.2f}s")
    return " ".join(out)


def volume():
    from nova.actions import SystemActions

    actions = SystemActions(None)
    out = []
    for call in (lambda: actions.change_volume(level=40), lambda: actions.change_volume(delta=15),
                 lambda: actions.set_mute(True), lambda: actions._endpoint().GetMute(),
                 lambda: actions.set_mute(False), lambda: actions._endpoint().GetMasterVolumeLevelScalar()):
        try:
            out.append(str(call()))
        except Exception as exc:
            out.append(repr(exc))
    return " | ".join(out)


def vosk():
    import vosk as v
    import speech_recognition as sr

    target = work / "modelo ñ"
    subprocess.run([sys.executable, str(ROOT / "scripts/descargar_modelo_vosk.py"), str(target)], check=True)
    import os
    previous = os.getcwd()
    os.chdir(target / "vosk-model-small-es-0.42")
    try:
        model = v.Model(".")
    finally:
        os.chdir(previous)
    words = "nova noba noa noah youtube roblox google github silencia silenciar ejecuta studio estudio visual code"
    note("  vocabulario: " + " ".join(f"{w}={model.vosk_model_find_word(w)}" for w in words.split()))
    piper = work / "piper"
    piper.mkdir()
    voices = ["es_ES-davefx-medium", "es_ES-sharvard-medium", "es_MX-claude-high"]
    for voice in voices:
        subprocess.run([sys.executable, "-m", "piper.download_voices", voice, "--data-dir", str(piper)], check=True)

    def pcm(voice, text):
        path = work / "a.wav"
        subprocess.run([sys.executable, "-m", "piper", "-m", str(piper / f"{voice}.onnx"), "-f", str(path), "--", text],
                       check=True, capture_output=True)
        with sr.AudioFile(str(path)) as source:
            data = sr.Recognizer().record(source).get_raw_data(convert_rate=16000, convert_width=2)
        return b"\0" * 16000 + data + b"\0" * 16000

    def run(data, grammar=None):
        args = (model, 16000) if grammar is None else (model, 16000, json.dumps(grammar))
        rec = v.KaldiRecognizer(*args)
        rec.SetWords(True)
        rec.AcceptWaveform(data)
        return json.loads(rec.FinalResult())

    positives = ["nova abre youtube", "nova, sube el volumen", "nova toma una captura", "nova", "oye nova qué hora es",
                 "Nova. Abre el bloc de notas", "abre google", "abre roblox", "abre youtube", "silencia",
                 "ejecuta la macro nota de prueba", "silencia el sonido", "abre roblox studio"]
    negatives = ["no va a llover hoy", "no abras youtube", "mañana vamos al parque", "una novela nueva",
                 "no sé qué hacer", "la nueva versión ya salió", "eso no vale"]
    for voice in voices:
        for text in positives + negatives:
            data = pcm(voice, text)
            full = run(data).get("text", "")
            line = f"  [{voice[:8]}] «{text}» libre={full!r}"
            for name, grammar in (("g", ["nova", "[unk]"]), ("g2", ["nova", "no va", "no", "va", "[unk]"])):
                result = run(data, grammar)
                line += f" {name}={[(w['word'], round(w['conf'], 2)) for w in result.get('result', [])][:4]}"
            note(line)
    return "listo"


for name, function in (("teclado Tk", typing), ("teclado Notepad", notepad), ("volumen", volume), ("vosk", vosk),
                       ("audio", audio)):
    check(name, function)
finish("exp")
