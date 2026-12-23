import gc, sys, tempfile, threading, time, wave
from pathlib import Path
from common import check, finish, note
import comtypes
comtypes.CoInitialize()
import pyttsx3

TEXTS = ["this is the first test sentence", "and this is the second test sentence", "finally the third sentence"]


def timed(speak):
    out = []
    for text in TEXTS:
        start = time.monotonic()
        speak(text)
        out.append(round(time.monotonic() - start, 2))
    return out


def fresh_engine():
    def speak(text):
        engine = pyttsx3.Engine()
        engine.say(text)
        engine.runAndWait()
        del engine
        gc.collect()
    return timed(speak)


def fresh_with_stop():
    words = []

    def speak(text):
        engine = pyttsx3.Engine()

        def on_word(*args, **kwargs):
            words.append(1)
            if "second" in text and len(words) > 3:
                engine.stop()

        words.clear()
        engine.connect("started-word", on_word)
        engine.say(text + " with many many many many more words at the end of it")
        engine.runAndWait()
        note(f"   palabras={len(words)}")
    return timed(speak)


def to_file_then_play():
    import winsound

    engine = pyttsx3.Engine()
    folder = Path(tempfile.mkdtemp(prefix="ñ "))
    out = []
    for index, text in enumerate(TEXTS):
        path = folder / f"{index}.wav"
        start = time.monotonic()
        engine.save_to_file(text, str(path))
        engine.runAndWait()
        synth = time.monotonic() - start
        with wave.open(str(path)) as audio:
            duration = audio.getnframes() / audio.getframerate()
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        out.append((round(synth, 2), round(duration, 2)))
    return out


def raw_sapi():
    import comtypes.client

    voice = comtypes.client.CreateObject("SAPI.SpVoice")

    def speak(text):
        voice.Speak(text, 1)
        while not voice.WaitUntilDone(50):
            pass
    return timed(speak)


def guard():
    note("  COLGADO")
    finish("exp")
    import os
    os._exit(1)


watchdog = threading.Timer(90, guard)
watchdog.daemon = True
watchdog.start()
for name, function in (("motor nuevo", fresh_engine), ("motor nuevo + stop", fresh_with_stop),
                       ("fichero+winsound", to_file_then_play), ("sapi directo", raw_sapi)):
    check(name, function)
finish("exp")
