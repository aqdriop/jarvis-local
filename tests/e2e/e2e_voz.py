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


def synthesize(text, pad=1.5):
    raw = work / "frase.wav"
    subprocess.run([sys.executable, "-m", "piper", "-m", str(voice_dir / "es_ES-davefx-medium.onnx"),
                    "-f", str(raw), "--", text], check=True, capture_output=True)
    padded = work / f"{abs(hash(text))}.wav"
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
for phrase in ("nova abre youtube", "nova abre el bloc de notas", "abre visual studio code", "abre roblox studio",
               "sube el volumen", "pon el volumen al cuarenta", "toma una captura de pantalla",
               "bloquea el equipo", "ejecuta la macro nota de prueba", "silencia", "cierra la ventana",
               "nova", "oye nova qué hora es", "abre google", "abre github"):
    heard = transcriber.transcribe(pcm(synthesize(phrase)))
    intent = rules.parse(heard)
    note(f"dicho «{phrase}» → oído «{heard}» → {(intent.action, intent.target, intent.value) if intent else None}"
         f" | tras palabra clave: {split_wake_word(heard, ['nova', 'noba'])!r}")


def listener_loop():
    """Bucle real de escucha continua usando un archivo como micrófono."""
    import speech_recognition as sr

    # Orden con palabra clave, frase sin ella (debe ignorarse) y silencio final.
    parts = [synthesize("nova sube el volumen", 2.0), synthesize("mañana vamos al parque", 2.0)]
    joined = work / "secuencia.wav"
    with wave.open(str(joined), "wb") as target:
        for index, part in enumerate(parts):
            with wave.open(str(part)) as source:
                if not index:
                    target.setparams(source.getparams())
                target.writeframes(source.readframes(source.getnframes()))

    class FileMicrophone(sr.AudioFile):
        def __init__(self, device_index=None):
            super().__init__(str(joined))

    sr.Microphone = FileMicrophone
    data = config.snapshot()
    data["voz"].update(ruta_modelo_vosk=str(model_dir if model_dir.exists() else work / "modelo"), microfono="")
    config.save(data)
    commands, states = [], []
    import nova.voice as voice

    voice.list_microphones = lambda: [(0, "archivo")]
    listener = VoiceListener(config, commands.append, lambda s, d: states.append((s, d)), lambda: False, lambda: 0.0)
    listener.set_continuous(True)
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline and not commands:
        time.sleep(0.2)
    time.sleep(8)
    listener.close()
    assert commands, states
    return f"órdenes={commands[:4]} estados={states[:6]}"


check("bucle de escucha continua", listener_loop)
finish("e2e-voz")
