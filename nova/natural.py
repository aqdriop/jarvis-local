"""Voz natural (Piper) y oído mejorado (Whisper). Todo local; los modelos se descargan una vez."""

from __future__ import annotations

import threading
import urllib.request
from pathlib import Path
from typing import Callable

from .config_manager import PROJECT_DIR

MODELS_DIR = PROJECT_DIR / "models"
LANGUAGES = {"es": "español", "en": "inglés", "de": "alemán", "fr": "francés"}
VOICES = {  # id de Piper -> nombre visible; las dos primeras letras son el idioma
    "es_ES-davefx-medium": "David (España)",
    "es_ES-sharvard-medium": "Sharvard (España)",
    "es_MX-claude-high": "Claude (México, alta calidad)",
    "es_AR-daniela-high": "Daniela (Argentina, alta calidad)",
    "en_US-lessac-medium": "Lessac (EE. UU.)",
    "en_GB-alba-medium": "Alba (Reino Unido)",
    "de_DE-thorsten-medium": "Thorsten (Alemania)",
    "fr_FR-siwis-medium": "Siwis (Francia)",
}
VOICES_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
EARS = {"small": "Bueno (≈0,5 GB)", "medium": "Muy bueno y más lento (≈1,5 GB)"}


class DownloadCancelled(Exception):
    pass


# --- Descargas -------------------------------------------------------------------
def voice_path(voice: str) -> Path:
    return MODELS_DIR / "piper" / f"{voice}.onnx"


def has_voice(voice: str) -> bool:
    return voice in VOICES and voice_path(voice).is_file() and Path(f"{voice_path(voice)}.json").is_file()


def ear_path(size: str) -> Path:
    return MODELS_DIR / f"whisper-{size}"


def has_ear(size: str) -> bool:
    return size in EARS and (ear_path(size) / "listo").is_file()


def _fetch(url: str, target: Path, progress: Callable[[str], None], cancel: threading.Event) -> None:
    part = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=60) as response, open(part, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done, shown = 0, -1
        while block := response.read(1 << 20):
            if cancel.is_set():
                raise DownloadCancelled()
            out.write(block)
            done += len(block)
            if total and (percent := done * 100 // total) != shown:
                shown = percent
                progress(f"{target.name}: {percent} %")
    if total and done != total:
        raise OSError("La descarga se cortó; vuelve a intentarlo.")
    part.replace(target)


def download_voice(voice: str, progress: Callable[[str], None], cancel: threading.Event) -> None:
    if voice not in VOICES:
        raise ValueError(f"Voz desconocida: {voice}")
    code, name, quality = voice.split("-")
    url = f"{VOICES_URL}{code[:2]}/{code}/{name}/{quality}/{voice}.onnx"
    path = voice_path(voice)
    _fetch(url + ".json?download=true", Path(f"{path}.json"), progress, cancel)
    _fetch(url + "?download=true", path, progress, cancel)


def download_ear(size: str, progress: Callable[[str], None], cancel: threading.Event) -> None:
    if size not in EARS:
        raise ValueError(f"Modelo de oído desconocido: {size}")
    from faster_whisper import download_model

    progress(f"Descargando el oído mejorado {EARS[size]}; tarda unos minutos…")
    download_model(size, output_dir=str(ear_path(size)))
    if cancel.is_set():
        raise DownloadCancelled()
    (ear_path(size) / "listo").write_text("ok", encoding="utf-8")


# --- Oído ------------------------------------------------------------------------
class Whisper:
    def __init__(self):
        self._model = None
        self._size = ""
        self._lock = threading.Lock()

    def transcribe(self, pcm16_mono_16k: bytes, size: str, language: str) -> str:
        import numpy

        audio = numpy.frombuffer(pcm16_mono_16k, dtype=numpy.int16).astype(numpy.float32) / 32768.0
        with self._lock:
            if size != self._size:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(str(ear_path(size)), device="cpu", compute_type="int8")
                self._size = size
            segments, _info = self._model.transcribe(
                audio, language=language, beam_size=5, condition_on_previous_text=False,
                initial_prompt="Nova, abre YouTube." if language == "es" else "Nova, open YouTube.")
            # Con ruido o silencio Whisper se inventa frases: se descartan las poco fiables.
            parts = [s.text.strip() for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8)]
        return " ".join(parts).strip()


# --- Voz -------------------------------------------------------------------------
_loaded: tuple[str, object] | None = None


def synthesize(voice: str, text: str, speed: float, volume: float):
    """Genera (frecuencia, PCM de 16 bits) frase a frase."""
    global _loaded
    from piper_tts import PiperVoice, SynthesisConfig

    if _loaded is None or _loaded[0] != voice:
        _loaded = (voice, PiperVoice.load(voice_path(voice)))
    settings = SynthesisConfig(length_scale=1 / speed, volume=volume)
    for chunk in _loaded[1].synthesize(text, syn_config=settings):
        yield chunk.sample_rate, chunk.audio_int16_bytes


def choose_voice(wanted: str, language: str) -> str:
    """La voz natural que toca, o "" para usar la de Windows."""
    if not wanted:
        return ""
    if has_voice(wanted) and wanted.startswith(language):
        return wanted
    return next((v for v in VOICES if v.startswith(language) and has_voice(v)), "")
