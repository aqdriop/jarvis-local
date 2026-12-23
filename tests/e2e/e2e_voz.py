"""Vosk real con audio en español sintetizado con Piper (solo para la prueba)."""
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from common import ROOT, check, finish, note

from nova.config_manager import ConfigManager
from nova.rules import RuleEngine
from nova.voice import Transcriber, VoiceListener, split_wake_word

work = Path(tempfile.mkdtemp(prefix="voz "))
voice_dir = work / "piper"
voice_dir.mkdir()
accented = work / "carpeta ñandú"
model_dir = accented / "vosk-model-small-es-0.42"
subprocess.run([sys.executable, str(ROOT / "scripts/descargar_modelo_vosk.py"), str(accented)], check=True)
subprocess.run([sys.executable, "-m", "piper.download_voices", "es_ES-davefx-medium",
                "--data-dir", str(voice_dir)], check=True)
config = ConfigManager(work / "config.json")
transcriber = Transcriber()


def load_accented():
    transcriber.load(str(model_dir))
    return f"cargado desde {model_dir}"


check("modelo en ruta con tildes", load_accented)
if transcriber._model is None:
    plain = work / "modelo"
    shutil.copytree(model_dir, plain)
    transcriber.load(str(plain))


def synthesize(text, pad=1.5, voice="es_ES-davefx-medium"):
    raw = work / "frase.wav"
    subprocess.run([sys.executable, "-m", "piper", "-m", str(voice_dir / f"{voice}.onnx"),
                    "-f", str(raw), "--", text], check=True, capture_output=True)
    padded = work / f"{abs(hash((text, voice, pad)))}.wav"
    with wave.open(str(raw)) as source, wave.open(str(padded), "wb") as target:
        target.setparams(source.getparams())
        silence = b"\0\0" * int(source.getframerate() * pad)
        target.writeframes(silence + source.readframes(source.getnframes()) + silence)
    return padded


def pcm(path):
    import speech_recognition as sr

    with sr.AudioFile(str(path)) as source:
        audio = sr.Recognizer().record(source)
    return audio.get_raw_data(convert_rate=16000, convert_width=2)


rules = RuleEngine(config.snapshot())
WORDS = [config.section("voz")["palabra_clave"], *config.section("voz")["variantes_palabra_clave"]]
piper_voices = ["es_ES-davefx-medium", "es_ES-sharvard-medium", "es_MX-claude-high"]
for extra in piper_voices[1:]:
    subprocess.run([sys.executable, "-m", "piper.download_voices", extra, "--data-dir", str(voice_dir)], check=True)

COMMANDS = {
    "abre youtube": "open_web", "abre el bloc de notas": "open_app", "abre visual studio code": "open_app",
    "abre el editor de código": "open_app", "abre el estudio de juegos": "open_app", "sube el volumen": "volume_up",
    "baja el volumen": "volume_down", "pon el volumen al cuarenta": "volume_set", "toma una captura": "screenshot",
    "bloquea el equipo": "lock", "ejecuta la macro nota de prueba": "run_macro", "silencia el sonido": "mute",
    "cierra la ventana": "close_window", "qué hora es": "time",
}
NEGATIVES = ["no va a llover hoy", "no va a abrir hasta mañana", "no abras youtube", "mañana vamos al parque",
             "una novela nueva", "no sé qué hacer", "la nueva versión ya salió", "eso no vale"]


def action_of(text):
    intent = rules.parse(text)
    return intent.action if intent else None


for voice in piper_voices:
    direct = with_wake = false_wake = 0
    for phrase, expected in COMMANDS.items():
        heard = transcriber.transcribe(pcm(synthesize(phrase, voice=voice)))
        ok = action_of(heard) == expected
        direct += ok
        woke = transcriber.transcribe(pcm(synthesize("nova " + phrase, voice=voice)))
        rest = split_wake_word(woke, WORDS)
        ok_wake = bool(rest) and action_of(rest) == expected
        with_wake += ok_wake
        if not ok or not ok_wake:
            note(f"   [{voice[:8]}] «{phrase}» pulsar→«{heard}»{'' if ok else ' ✗'} | "
                 f"«nova…»→«{woke}»{'' if ok_wake else ' ✗'}")
    for phrase in NEGATIVES:
        heard = transcriber.transcribe(pcm(synthesize(phrase, voice=voice)))
        if split_wake_word(heard, WORDS) is not None:
            false_wake += 1
            note(f"   [{voice[:8]}] falso positivo: «{phrase}» → «{heard}»")
    note(f"[{voice}] pulsar-para-hablar {direct}/{len(COMMANDS)} | con «Nova» {with_wake}/{len(COMMANDS)} | "
         f"activaciones falsas {false_wake}/{len(NEGATIVES)}")


def listener_loop():
    """Micrófono real (cable de audio virtual): captura, Vosk, palabra clave y pulsar para hablar."""
    import winsound

    data = config.snapshot()
    data["voz"].update(ruta_modelo_vosk=str(model_dir), microfono="")
    config.save(data)
    commands, states = [], []
    listener = VoiceListener(config, commands.append, lambda s, d: states.append((s, d)), lambda: False, lambda: 0.0)

    def play(text, voice):
        winsound.PlaySound(str(synthesize(text, 0.5, voice)), winsound.SND_FILENAME)
        time.sleep(4)

    def wait_state(name):
        for _ in range(100):
            if states and states[-1][0] == name:
                return
            time.sleep(0.2)
        raise AssertionError(states)

    listener.set_continuous(True)
    wait_state("esperando")
    time.sleep(1)
    play("nova sube el volumen", "es_ES-sharvard-medium")
    play("mañana vamos al parque", "es_ES-davefx-medium")
    continuous = list(commands)
    listener.set_continuous(False)
    time.sleep(4)
    commands.clear()
    listener.listen_once()
    wait_state("escuchando")
    time.sleep(1)
    play("abre youtube", "es_ES-davefx-medium")
    once = list(commands)
    listener.close()
    heard = f"continua={continuous} pulsar={once}"
    assert len(continuous) == 1 and getattr(rules.parse(continuous[0]), "action", None) == "volume_up", (heard, states)
    assert once and getattr(rules.parse(once[0]), "action", None) == "open_web", (heard, states)
    return heard


for attempt in (1, 2, 3):
    check(f"micrófono real: escucha continua y botón ({attempt}/3)", listener_loop)
finish("e2e-voz")
