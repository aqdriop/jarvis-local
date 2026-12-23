"""Voz local: captura (SpeechRecognition), texto (Vosk) y síntesis (pyttsx3)."""

from __future__ import annotations

import json
import os
import queue
import threading
import time
from pathlib import Path
from typing import Callable

from .config_manager import ConfigManager, expand_path
from .rules import normalize

VOSK_HELP = ("Descarga «vosk-model-small-es-0.42» con  python scripts\\descargar_modelo_vosk.py  "
             "(o desde https://alphacephei.com/vosk/models) y revisa la ruta en Configuración → Voz.")


class VoiceError(RuntimeError):
    pass


# --- Modelo Vosk ---------------------------------------------------------------
def find_model_dir(value: str) -> Path:
    """Carpeta real del modelo; admite la carpeta extra que dejan algunos descompresores."""
    if not value.strip():
        raise VoiceError("No se ha configurado la ruta del modelo Vosk. " + VOSK_HELP)
    base = expand_path(value)
    candidates = [base]
    if base.is_dir():
        candidates += [child for child in base.iterdir() if child.is_dir()]
    for candidate in candidates:
        if (candidate / "am" / "final.mdl").is_file() or (candidate / "final.mdl").is_file():
            return candidate
    raise VoiceError(f"No hay un modelo de Vosk válido en «{base}». " + VOSK_HELP)


class Transcriber:
    def __init__(self):
        self._model = None
        self._path: Path | None = None
        self._lock = threading.Lock()

    def load(self, configured_path: str) -> None:
        path = find_model_dir(configured_path)
        with self._lock:
            if path == self._path:
                return
            try:
                import vosk
            except ImportError as exc:
                raise VoiceError("Falta la librería vosk (pip install -r requirements.txt).") from exc
            vosk.SetLogLevel(-1)
            # Vosk puede fallar con tildes en Windows; la ruta relativa suele evitarlas.
            name = str(path)
            if not name.isascii():
                try:
                    relative = os.path.relpath(path)
                    name = relative if relative.isascii() else name
                except ValueError:
                    pass
            try:
                self._model = vosk.Model(name)
            except Exception as exc:
                hint = " Muévelo a una ruta sin tildes, como C:\\NovaAI\\models." if not name.isascii() else ""
                raise VoiceError(f"Vosk no pudo cargar el modelo de «{path}».{hint}") from exc
            self._path = path

    def transcribe(self, pcm16_mono_16k: bytes) -> str:
        import vosk

        with self._lock:
            recognizer = vosk.KaldiRecognizer(self._model, 16000)
            parts = []
            for start in range(0, len(pcm16_mono_16k), 8000):
                if recognizer.AcceptWaveform(pcm16_mono_16k[start:start + 8000]):
                    parts.append(json.loads(recognizer.Result()).get("text", ""))
            parts.append(json.loads(recognizer.FinalResult()).get("text", ""))
        return " ".join(p for p in parts if p).strip()


# --- Micrófono -----------------------------------------------------------------
def list_microphones() -> list[tuple[int, str]]:
    """Solo dispositivos de entrada de la API predeterminada (sin duplicados)."""
    try:
        import pyaudio
    except ImportError as exc:
        raise VoiceError("Falta PyAudio (pip install -r requirements.txt).") from exc
    audio = pyaudio.PyAudio()
    try:
        host = audio.get_default_host_api_info()
        devices = []
        for position in range(host.get("deviceCount", 0)):
            info = audio.get_device_info_by_host_api_device_index(host["index"], position)
            if info.get("maxInputChannels", 0) > 0:
                devices.append((info["index"], info["name"]))
        return devices
    finally:
        audio.terminate()


def split_wake_word(text: str, words: list[str]) -> str | None:
    """Orden que sigue a la palabra clave (puede ser vacía) o ``None`` si no aparece."""
    original = text.split()
    wanted = {normalize(w) for w in words if w.strip()}
    for position, word in enumerate(original[:3]):  # «oye nova …»
        if normalize(word) in wanted:
            return " ".join(original[position + 1:])
    return None


class VoiceListener:
    """Un único hilo usa el micrófono: pulsar para hablar y escucha continua."""

    def __init__(self, config: ConfigManager, on_command: Callable[[str], None],
                 on_state: Callable[[str, str], None], is_speaking: Callable[[], bool],
                 speech_ended_at: Callable[[], float]):
        self.config = config
        self.on_command = on_command
        self.on_state = on_state
        self.is_speaking = is_speaking
        self.speech_ended_at = speech_ended_at
        self.transcriber = Transcriber()
        self._once = threading.Event()
        self._continuous = threading.Event()
        self._reload = threading.Event()
        self._closing = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="voz-escucha")
        self._thread.start()

    def listen_once(self) -> None:
        self._once.set()
        self._wake.set()

    def set_continuous(self, enabled: bool) -> None:
        if enabled:
            self._continuous.set()
            self._wake.set()
        else:
            self._continuous.clear()
            self.on_state("inactivo", "")

    def cancel_once(self) -> None:
        self._once.clear()

    def reload(self) -> None:
        self._reload.set()

    def close(self) -> None:
        self._closing.set()
        self._wake.set()
        self._thread.join(timeout=2)

    def _wanted(self) -> bool:
        return (self._once.is_set() or self._continuous.is_set()) and not self._closing.is_set()

    def _run(self) -> None:
        while not self._closing.is_set():
            self._wake.wait(0.5)
            self._wake.clear()
            if not self._wanted():
                continue
            try:
                self._session()
            except VoiceError as exc:
                self._fail(str(exc))
            except Exception as exc:  # PyAudio lanza OSError y otros al desconectar
                self._fail(f"Micrófono no disponible: {exc}")

    def _fail(self, message: str) -> None:
        self._once.clear()
        self._continuous.clear()
        self.on_state("error", message)

    def _device_index(self, name: str) -> int | None:
        devices = list_microphones()
        if not devices:
            raise VoiceError("No hay ningún micrófono disponible. Conéctalo y revisa los permisos en "
                             "Configuración de Windows → Privacidad → Micrófono.")
        if not name:
            return None
        for index, device in devices:
            if device == name:
                return index
        self.on_state("aviso", f"El micrófono «{name}» no está disponible; uso el predeterminado.")
        return None

    def _session(self) -> None:
        """Mantiene el micrófono abierto mientras haya algo que escuchar."""
        voz = self.config.section("voz")
        self._reload.clear()
        self.on_state("procesando", "Cargando el modelo de voz…")
        self.transcriber.load(voz["ruta_modelo_vosk"])
        try:
            import speech_recognition as sr
        except ImportError as exc:
            raise VoiceError("Falta SpeechRecognition (pip install -r requirements.txt).") from exc
        recognizer = sr.Recognizer()
        recognizer.pause_threshold = 0.8
        words = [voz["palabra_clave"], *voz["variantes_palabra_clave"]]
        awaiting_until = 0.0
        with sr.Microphone(device_index=self._device_index(voz["microfono"])) as source:
            if source.stream is None:
                raise VoiceError("No se pudo abrir el micrófono.")
            recognizer.adjust_for_ambient_noise(source, duration=0.6)
            announced = None
            while self._wanted() and not self._reload.is_set():
                if self.is_speaking():
                    time.sleep(0.1)  # evita que Nova se escuche a sí misma
                    announced = None
                    continue
                once = self._once.is_set()
                state = "escuchando" if once or time.monotonic() < awaiting_until else "esperando"
                if state != announced:
                    self.on_state(state, "")
                    announced = state
                started = time.monotonic()
                try:
                    audio = recognizer.listen(source, timeout=6 if once else 3, phrase_time_limit=12)
                except sr.WaitTimeoutError:
                    if once and self._once.is_set():
                        self._once.clear()
                        self.on_state("aviso", "No he oído nada.")
                    continue
                if not self._wanted():
                    break
                if self.is_speaking() or self.speech_ended_at() > started:
                    continue
                self.on_state("procesando", "")
                announced = None
                text = self.transcriber.transcribe(audio.get_raw_data(convert_rate=16000, convert_width=2))
                if self._once.is_set():
                    self._once.clear()
                    if text:
                        self.on_command(split_wake_word(text, words) or text)
                    else:
                        self.on_state("aviso", "No te he entendido. Inténtalo de nuevo.")
                elif self._continuous.is_set() and text:
                    remainder = split_wake_word(text, words)
                    if remainder:
                        awaiting_until = 0.0
                        self.on_command(remainder)
                    elif remainder == "":
                        awaiting_until = time.monotonic() + 8
                        self.on_state("aviso", "¿Sí? Dime.")
                    elif time.monotonic() < awaiting_until:
                        awaiting_until = 0.0
                        self.on_command(text)
                    # Sin palabra clave, lo oído se descarta y no se guarda.
        if not self._wanted():
            self.on_state("inactivo", "")


# --- Síntesis ------------------------------------------------------------------
class Speaker:
    """Hilo propio para pyttsx3 (SAPI5 exige usar el motor desde un solo hilo)."""

    def __init__(self, config: ConfigManager, on_warning: Callable[[str], None],
                 on_voices: Callable[[list[tuple[str, str]]], None]):
        self.config = config
        self.on_warning = on_warning
        self.on_voices = on_voices
        self.speaking = threading.Event()
        self.ended_at = 0.0
        self._items: queue.Queue = queue.Queue()
        self._generation = 0
        self._warned = None
        self._thread = threading.Thread(target=self._run, daemon=True, name="voz-sintesis")
        self._thread.start()

    def say(self, text: str, force: bool = False) -> None:
        if force or self.config.section("voz")["respuesta_hablada"]:
            self.speaking.set()
            self._items.put((self._generation, text[:1500]))

    def request_voices(self) -> None:
        self._items.put((None, None))

    def stop(self) -> None:
        self._generation += 1

    def close(self) -> None:
        self.stop()
        self._items.put(None)
        self._thread.join(timeout=2)

    def _run(self) -> None:
        engine = None
        try:
            try:
                import comtypes

                comtypes.CoInitialize()
            except ImportError:
                pass
            import pyttsx3

            engine = pyttsx3.init()
            current = [0]

            def on_word(*_args, **_kwargs):
                if current[0] != self._generation:
                    engine.stop()

            engine.connect("started-word", on_word)
        except Exception as exc:
            self.on_warning(f"La voz de salida no está disponible: {exc}")
        while True:
            item = self._items.get()
            if item is None:
                return
            generation, text = item
            try:
                if engine is None:
                    if generation is None:
                        self.on_voices([])
                    continue
                voices = list(engine.getProperty("voices"))
                if generation is None:
                    self.on_voices([(v.id, v.name) for v in voices])
                elif generation == self._generation:
                    current[0] = generation
                    self._configure(engine, voices)
                    engine.say(text)
                    engine.runAndWait()
            except Exception as exc:
                self.on_warning(f"No se pudo reproducir la voz: {exc}")
            finally:
                if generation is not None:
                    self.ended_at = time.monotonic()
                    if self._items.empty():
                        self.speaking.clear()

    def _configure(self, engine, voices) -> None:
        voz = self.config.section("voz")
        wanted = voz["voz_tts"]
        chosen = next((v for v in voices if wanted in (v.id, v.name)), None)
        if chosen is None:
            chosen = next((v for v in voices
                           if any(t in f"{v.name} {v.id} {getattr(v, 'languages', '')}".lower()
                                  for t in ("spanish", "español", "es-es", "es-mx", "es_es"))), None)
            if wanted and self._warned != wanted:
                self._warned = wanted
                self.on_warning("La voz elegida no está instalada; uso "
                                + (chosen.name if chosen else "la predeterminada") + ".")
            elif chosen is None and self._warned != "sin-español":
                self._warned = "sin-español"
                self.on_warning("No hay ninguna voz en español instalada. Añádela en Configuración de "
                                "Windows → Hora e idioma → Voz.")
        if chosen:
            engine.setProperty("voice", chosen.id)
        engine.setProperty("rate", int(voz["velocidad"]))
        engine.setProperty("volume", float(voz["volumen"]))
