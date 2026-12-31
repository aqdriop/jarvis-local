"""Comprobación de que las librerías y recursos cargan en esta instalación.

``NovaAI.exe --diagnostico [informe.txt]`` o ``python main.py --diagnostico``.
No mueve el ratón, no habla y no cambia el volumen; el audio leído no se guarda.
"""

from __future__ import annotations

import os
import tempfile
import traceback
from pathlib import Path

from .config_manager import PROJECT_DIR, ConfigManager


def _interfaz(_config) -> str:
    import webview

    from .ui.app import WEB

    if not WEB.is_file():
        raise RuntimeError(f"falta {WEB}")
    result: dict = {}
    window = webview.create_window("Diagnóstico de Nova AI", str(WEB), hidden=True)

    def probe() -> None:
        try:
            window.events.loaded.wait(30)
            result["ready"] = window.evaluate_js("typeof window.nova === 'object'")
        finally:
            window.destroy()

    webview.start(probe, gui="edgechromium", private_mode=True)
    if not result.get("ready"):
        raise RuntimeError("WebView2 no cargó la interfaz")
    return "WebView2 carga la interfaz"


def _modelo_voz(config) -> str:
    from .voice import Transcriber

    transcriber = Transcriber()
    transcriber.load(config.section("voz")["ruta_modelo_vosk"])
    transcriber.transcribe(b"\0\0" * 16000)
    return "modelo Vosk cargado"


def _microfono(_config) -> str:
    import speech_recognition as sr

    from .voice import list_microphones

    devices = list_microphones()
    if not devices:
        raise RuntimeError("no hay ningún micrófono")
    with sr.Microphone() as source:
        source.stream.read(source.CHUNK)
    return f"{len(devices)} dispositivo(s) de entrada; lectura correcta"


def _voz_salida(_config) -> str:
    import comtypes
    import pyttsx3

    comtypes.CoInitialize()
    engine = pyttsx3.Engine()
    voices = [voice.name for voice in engine.getProperty("voices")]
    with tempfile.TemporaryDirectory() as folder:
        sample = Path(folder) / "muestra.wav"
        engine.save_to_file("Hola, soy Nova.", str(sample))
        engine.runAndWait()
        size = sample.stat().st_size
    if size < 1000:
        raise RuntimeError("la síntesis no generó audio")
    return f"{len(voices)} voz(ces): {', '.join(voices)}"


def _voz_natural(_config) -> str:
    import ctranslate2
    import faster_whisper  # noqa: F401
    from piper_tts import PiperVoice  # noqa: F401
    from piper_tts.voice import ESPEAK_DATA_DIR

    if not Path(ESPEAK_DATA_DIR).is_dir():
        raise RuntimeError("faltan los datos de pronunciación de Piper")
    return f"Piper y Whisper listos (ctranslate2 {ctranslate2.__version__})"


def _volumen(_config) -> str:
    from .actions import SystemActions

    level = SystemActions._endpoint().GetMasterVolumeLevelScalar()
    return f"volumen actual {level:.0%}"


def _pantalla(_config) -> str:
    import pyautogui
    import pyscreeze
    from PIL import Image

    screen = pyautogui.screenshot()
    noise = Image.frombytes("RGB", (200, 150), os.urandom(200 * 150 * 3))
    box = pyscreeze.locate(noise.crop((60, 40, 100, 70)), noise, confidence=0.9)
    if (box.left, box.top) != (60, 40):
        raise RuntimeError(f"la búsqueda de imágenes falla: {box}")
    return f"captura {screen.width}x{screen.height}; búsqueda de imágenes con OpenCV correcta"


def _ollama(config) -> str:
    from .ollama_client import OllamaClient

    ollama = config.section("ollama")
    client = OllamaClient(ollama["url"])
    if not client.is_alive():
        raise RuntimeError(f"Ollama no responde en {ollama['url']}. Ábrelo o revisa la ruta en Configuración → IA local.")
    installed = client.list_models()
    if not client.has_model(ollama["modelo"], installed):
        raise RuntimeError(f"falta el modelo «{ollama['modelo']}» (Configuración → IA local → Descargar modelo)")
    vision = ollama.get("modelo_vision", "")
    note = "" if not vision or client.has_model(vision, installed) else f"; falta la visión «{vision}» (opcional)"
    return f"Ollama activo y modelo «{ollama['modelo']}» instalado{note}"


# Lo que la app no repite mientras corre: la ventana ya está abierta y el micrófono y la voz son suyos.
EN_USO = ("Interfaz", "Micrófono", "Voz de salida")

CHECKS = (
    ("Ollama y modelos", _ollama),
    ("Interfaz", _interfaz),
    ("Modelo de voz", _modelo_voz),
    ("Micrófono", _microfono),
    ("Voz de salida", _voz_salida),
    ("Voz natural y oído mejorado", _voz_natural),
    ("Volumen", _volumen),
    ("Pantalla", _pantalla),
)


def run_checks(config, skip: tuple[str, ...] = ()) -> list[tuple[str, bool, str]]:
    """Ejecuta las comprobaciones que no están en ``skip``; devuelve (nombre, correcto, detalle)."""
    results = []
    for name, check in CHECKS:
        if name in skip:
            continue
        try:
            results.append((name, True, str(check(config))))
        except Exception as exc:
            results.append((name, False, str(exc)))
    return results


def run(report: Path | None = None) -> tuple[bool, str]:
    """Devuelve (todo correcto, texto) y escribe el informe."""
    config = ConfigManager()
    lines, correct = [], True
    for name, check in CHECKS:
        try:
            lines.append(f"OK     {name}: {check(config)}")
        except Exception as exc:
            correct = False
            lines.append(f"FALLO  {name}: {exc}")
            lines.append("       " + traceback.format_exc(limit=-3).replace("\n", "\n       ").rstrip())
    text = "\n".join(lines) + "\n"
    report = report or PROJECT_DIR / "datos" / "diagnostico.txt"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(text, encoding="utf-8")
    return correct, text
