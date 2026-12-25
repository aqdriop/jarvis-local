"""Voz local: captura (SpeechRecognition), texto (Vosk) y síntesis (pyttsx3)."""

from __future__ import annotations

import gc
import json
import os
import queue
import re
import threading
import time
from pathlib import Path
from typing import Callable

from . import natural
from .config_manager import FROZEN, ConfigManager, expand_path
from .rules import normalize

VOSK_HELP = ("Vuelve a ejecutar el instalador de Nova AI o elige otra carpeta en "
             "Configuración → Voz." if FROZEN else
             "Descarga «vosk-model-small-es-0.42» con  python scripts\\descargar_modelo_vosk.py  "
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


def _open_model(vosk, path: Path):
    """En Windows, Vosk no abre rutas con tildes o ñ; sí abre «.» dentro de la carpeta."""
    if str(path).isascii():
        return vosk.Model(str(path))
    previous = os.getcwd()
    try:
        os.chdir(path)
        return vosk.Model(".")
    finally:
        os.chdir(previous)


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
            try:
                self._model = _open_model(vosk, path)
            except Exception as exc:
                raise VoiceError(f"Vosk no pudo cargar el modelo de «{path}». Comprueba que la carpeta "
                                 "esté completa; si sigue fallando, muévela a C:\\NovaAI\\models.") from exc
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
        if not devices:  # algunos equipos ponen el micrófono en otra API: se mira en todas
            for index in range(audio.get_device_count()):
                info = audio.get_device_info_by_index(index)
                if info.get("maxInputChannels", 0) > 0:
                    devices.append((index, info["name"]))
        return devices
    finally:
        audio.terminate()


def has_output_device() -> bool:
    try:
        import pyaudio
    except ImportError:
        return True
    audio = pyaudio.PyAudio()
    try:
        audio.get_default_output_device_info()
        return True
    except OSError:
        return False
    finally:
        audio.terminate()


_IMPERATIVES = re.compile(
    r"(?:abre|abreme|cierra|sube|baja|pon|pone|ponme|silencia|activa|quita|toma|haz|saca|captura|bloquea|"
    r"ejecuta|ejecutada|lanza|inicia|busca|cancela|que hora|que dia|ayuda)\b"
)


def split_wake_word(text: str, words: list[str]) -> str | None:
    """Orden que sigue a la palabra clave (puede ser vacía) o ``None`` si no aparece.

    El modelo pequeño suele oír «Nova» como «no va». Las variantes de varias palabras
    solo se aceptan solas o seguidas de una orden en imperativo, para que frases como
    «no va a llover» o «no va a abrir» no activen nada.
    """
    original = text.split()
    norm = [normalize(w) for w in original]
    wanted = sorted((normalize(w).split() for w in words if normalize(w)), key=len)
    for start in range(min(2, len(norm))):  # admite «oye nova …»
        if start and norm[0] not in ("oye", "hey", "ok", "hola"):
            break
        for variant in wanted:
            end = start + len(variant)
            if norm[start:end] != variant:
                continue
            if len(variant) == 1:
                return " ".join(original[end:])
            if end < len(norm) and norm[end] == "a":
                end += 1
            rest = " ".join(original[end:])
            if not rest or _IMPERATIVES.match(normalize(rest)):
                return rest
    return None


class VoiceListener:
    """Un único hilo usa el micrófono: pulsar para hablar y escucha continua."""

    def __init__(self, config: ConfigManager, on_command: Callable[[str], None],
                 on_state: Callable[[str, str], None], is_speaking: Callable[[], bool],
                 speech_ended_at: Callable[[], float],
                 on_dictation: Callable[[str], None] | None = None,
                 on_dictation_end: Callable[[], None] | None = None):
        self.config = config
        self.on_command = on_command
        self.on_state = on_state
        self.is_speaking = is_speaking
        self.speech_ended_at = speech_ended_at
        self.on_dictation = on_dictation or (lambda text: None)
        self.on_dictation_end = on_dictation_end or (lambda: None)
        self._dictate = threading.Event()
        self._dictated = False  # hay un dictado abierto del que aún no se ha avisado el final
        self.transcriber = Transcriber()
        self.whisper = natural.Whisper()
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

    def set_dictation(self, enabled: bool) -> None:
        """Micrófono abierto sin límite; cada frase se entrega sin ejecutarla."""
        if enabled:
            self._once.clear()
            self._dictated = True
            self._dictate.set()
            self._wake.set()
        elif self._dictate.is_set():
            self._dictate.clear()  # la frase que se esté diciendo aún se entrega
        elif not self._dictated:
            self.on_dictation_end()  # no había nada abierto

    def _finish_dictation(self) -> None:
        if self._dictated and not self._dictate.is_set():
            self._dictated = False
            self.on_dictation_end()

    def set_continuous(self, enabled: bool) -> None:
        if enabled:
            self._continuous.set()
            self._wake.set()
        else:
            self._continuous.clear()
            self.on_state("inactivo", "")

    def cancel_once(self) -> None:
        self._once.clear()

    def preload(self) -> None:
        """Carga el modelo al abrir Nova para que «Escuchar» responda al instante."""
        def task() -> None:
            try:
                self.transcriber.load(self.config.section("voz")["ruta_modelo_vosk"])
            except VoiceError:
                pass  # se explicará al intentar escuchar

        threading.Thread(target=task, daemon=True, name="voz-modelo").start()

    def reload(self) -> None:
        self._reload.set()

    def close(self) -> None:
        self._closing.set()
        self._wake.set()
        self._thread.join(timeout=2)

    def _wanted(self) -> bool:
        active = self._once.is_set() or self._continuous.is_set() or self._dictate.is_set()
        return active and not self._closing.is_set()

    def _run(self) -> None:
        while not self._closing.is_set():
            self._wake.wait(0.5)
            self._wake.clear()
            if not self._wanted():
                self._finish_dictation()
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
        self._dictate.clear()
        self.on_state("error", message)
        self._finish_dictation()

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

    def _hear(self, audio) -> str:
        """Con Whisper si está descargado; si no, Vosk (solo español)."""
        voz = self.config.section("voz")
        data = audio.get_raw_data(convert_rate=16000, convert_width=2)
        if natural.has_ear(voz["oido"]):
            try:
                return self.whisper.transcribe(data, voz["oido"], voz["idioma"])
            except Exception as exc:
                self.on_state("aviso", f"El oído mejorado ha fallado; uso el básico. {exc}")
        return self.transcriber.transcribe(data) if self.transcriber._model else ""

    def _session(self) -> None:
        """Mantiene el micrófono abierto mientras haya algo que escuchar."""
        voz = self.config.section("voz")
        self._reload.clear()
        self.on_state("procesando", "Cargando el modelo de voz…")
        if natural.has_ear(voz["oido"]):
            try:
                self.transcriber.load(voz["ruta_modelo_vosk"])
            except VoiceError:
                pass  # con Whisper no hace falta
        else:
            if voz["idioma"] != "es":
                raise VoiceError("Para escuchar en otro idioma descarga el oído mejorado en Configuración → Voz.")
            self.transcriber.load(voz["ruta_modelo_vosk"])
        try:
            import speech_recognition as sr
        except ImportError as exc:
            raise VoiceError("Falta SpeechRecognition (pip install -r requirements.txt).") from exc
        recognizer = sr.Recognizer()
        # Menos silencio al final = antes empieza a procesar.
        recognizer.pause_threshold = 0.6
        recognizer.non_speaking_duration = 0.35
        words = [voz["palabra_clave"], *voz["variantes_palabra_clave"]]
        awaiting_until, strict_wake = 0.0, True
        with sr.Microphone(device_index=self._device_index(voz["microfono"])) as source:
            if source.stream is None:
                raise VoiceError("No se pudo abrir el micrófono.")
            recognizer.adjust_for_ambient_noise(source, duration=0.4)
            announced = None
            while self._wanted() and not self._reload.is_set():
                self._finish_dictation()
                if self.is_speaking():
                    time.sleep(0.1)  # evita que Nova se escuche a sí misma
                    announced = None
                    continue
                once, dictating = self._once.is_set(), self._dictate.is_set()
                if dictating:
                    state = "dictando"
                else:
                    state = "escuchando" if once or time.monotonic() < awaiting_until else "esperando"
                if state != announced:
                    self.on_state(state, "")
                    announced = state
                started = time.monotonic()
                try:
                    timeout = 1 if dictating else 6 if once else 3
                    audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=12)
                except sr.WaitTimeoutError:
                    if once and self._once.is_set():
                        self._once.clear()
                        self.on_state("aviso", "No he oído nada.")
                    continue
                if not self._wanted() and not (dictating and self._dictated):
                    break
                if self.is_speaking() or self.speech_ended_at() > started:
                    continue
                if dictating:
                    announced = None
                    text = self._hear(audio)
                    if text and self._dictated:
                        self.on_dictation(text)
                    continue
                self.on_state("procesando", "")
                announced = None
                text = self._hear(audio)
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
                        strict_wake = normalize(text.split()[-1]) in {normalize(w) for w in words}
                        self.on_state("aviso", "¿Sí? Dime.")
                    elif time.monotonic() < awaiting_until:
                        awaiting_until = 0.0
                        # Si la activación fue dudosa («no va»), solo se aceptan órdenes.
                        if strict_wake or _IMPERATIVES.match(normalize(text)):
                            self.on_command(text)
                    # Sin palabra clave, lo oído se descarta y no se guarda.
        self._finish_dictation()
        if not self._wanted():
            self.on_state("inactivo", "")


# --- Síntesis ------------------------------------------------------------------
def speakable(text: str) -> str:
    """Lo que se lee en voz alta: sin direcciones web, sin rutas completas y sin código."""
    text = re.sub(r"```.*?(```|$)", " ", text, flags=re.S)
    text = re.sub(r"(?:https?://|www\.)([^/\s]+)\S*", lambda m: m[1].removeprefix("www.").split(".")[0], text)
    text = re.sub(r"(?:[A-Za-z]:\\|(?<!\w)/(?=\w+/))(?:[^\\/\n:*?\"<>|]+[\\/])+([^\\/\n:*?\"<>|,;]+)", r"\1", text)
    return re.sub(r"[*_`#]+", "", text).strip()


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
        text = speakable(text)
        if text and (force or self.config.section("voz")["respuesta_hablada"]):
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
        """pyttsx3 2.99 enmudece al reutilizar el motor: se crea uno para cada frase."""
        try:
            try:
                import comtypes

                comtypes.CoInitialize()
            except ImportError:
                pass
            import pyttsx3
        except Exception as exc:
            pyttsx3 = None
            self.on_warning(f"La voz de salida no está disponible: {exc}")
        while True:
            item = self._items.get()
            if item is None:
                return
            generation, text = item
            engine = None
            try:
                if generation is not None and generation == self._generation and self._natural(generation, text):
                    pass
                elif pyttsx3 is None:
                    if generation is None:
                        self.on_voices([])
                elif generation is None:
                    engine = pyttsx3.Engine()
                    self.on_voices([(v.id, v.name) for v in engine.getProperty("voices")])
                elif generation == self._generation:
                    self._speak(pyttsx3, generation, text)

            except Exception as exc:
                self.on_warning(f"No se pudo reproducir la voz: {exc}")
            finally:
                engine = None
                gc.collect()  # libera el motor en este hilo (objetos COM)
                if generation is not None:
                    self.ended_at = time.monotonic()
                    if self._items.empty():
                        self.speaking.clear()

    def _natural(self, generation: int, text: str) -> bool:
        """Habla con la voz de Piper elegida. False: usar la voz de Windows."""
        voz = self.config.section("voz")
        voice = natural.choose_voice(voz["voz_natural"], voz["idioma"])
        if not voice:
            return False
        audio = stream = None
        try:
            import pyaudio

            if not has_output_device():
                return False
            audio = pyaudio.PyAudio()
            for rate, data in natural.synthesize(voice, text, voz["velocidad"] / 180, voz["volumen"]):
                if stream is None:
                    stream = audio.open(format=pyaudio.paInt16, channels=1, rate=rate, output=True)
                for start in range(0, len(data), 4096):
                    if generation != self._generation:
                        return True
                    stream.write(data[start:start + 4096])
            return True
        except Exception as exc:
            self.on_warning(f"La voz natural ha fallado; uso la de Windows. {exc}")
            return False
        finally:
            if stream:
                stream.close()
            if audio:
                audio.terminate()

    def _speak(self, pyttsx3, generation: int, text: str) -> None:
        if not has_output_device():  # sin salida de audio, SAPI no termina nunca
            self.on_warning("No hay ningún dispositivo de salida de audio; no puedo hablar.")
            return
        engine = pyttsx3.Engine()
        self._configure(engine, list(engine.getProperty("voices")))

        def on_word(*_args, **_kwargs):
            if generation != self._generation:
                engine.stop()

        engine.connect("started-word", on_word)
        engine.say(text)
        engine.runAndWait()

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
