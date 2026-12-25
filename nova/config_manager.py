"""Carga, validación y guardado de ``config.json``."""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import hotkey
from .files import PERMISSION_MODES

# Empaquetado como .exe, los datos del usuario viven junto al ejecutable.
FROZEN = bool(getattr(sys, "frozen", False))
PROJECT_DIR = Path(sys.executable if FROZEN else __file__).resolve().parent
if not FROZEN:
    PROJECT_DIR = PROJECT_DIR.parent
CONFIG_PATH = PROJECT_DIR / "config.json"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}

DEFAULT_CONFIG: dict[str, Any] = {
    "archivos": {
        "permiso_protegidas": "preguntar",  # preguntar, prohibir o sin_preguntar
        "powershell_sin_preguntar": False,
    },
    "interfaz": {"intro": True, "animaciones": True, "tutorial_visto": False, "idioma": "es",
                 "segundo_plano": False, "avisar_versiones": False},  # al cerrar, seguir junto al reloj
    "ollama": {
        "url": "http://localhost:11434",
        "modelo": "qwen2.5:7b",
        "modelo_vision": "qwen2.5vl:3b",
        "ruta": "",
        "tiempo_inicio_s": 30,
        "confirmar_acciones_ia": True,
        "ordenes_rapidas": False,  # reglas fijas al instante, sin pensar
        "estilo": "",  # forma de hablar pedida por el usuario
    },
    "voz": {
        "microfono": "",
        "ruta_modelo_vosk": "models/vosk-model-small-es-0.42",
        "palabra_clave": "nova",
        "variantes_palabra_clave": ["noba", "no va", "no da", "no van", "no vas"],
        "escucha_continua": False,
        "respuesta_hablada": True,
        "voz_tts": "",
        "velocidad": 180,
        "volumen": 0.9,
        "idioma": "es",
        "oido": "small",  # modelo de Whisper; si no está descargado se usa Vosk
        "atajo": "ctrl+alt+n",  # atajo global para hablar; "" lo desactiva
        "voz_natural": "es_ES-davefx-medium",  # voz de Piper; "" o sin descargar: la de Windows
    },
    "sistema": {
        "carpeta_capturas": "%USERPROFILE%\\Pictures\\Nova AI",
        "paso_volumen": 10,
        "confirmar_cierre": True,
        "iniciar_con_windows": False,
    },
    "aplicaciones": {
        "vscode": {
            "nombre": "VS Code",
            "alias": ["vs code", "vscode", "visual studio code", "code", "editor de codigo"],
            "rutas": [
                "%LOCALAPPDATA%\\Programs\\Microsoft VS Code\\Code.exe",
                "%PROGRAMFILES%\\Microsoft VS Code\\Code.exe",
            ],
            "proceso": "Code.exe",
        },
        "roblox_studio": {
            "nombre": "Roblox Studio",
            "alias": ["roblox studio", "estudio de roblox", "estudio de juegos", "blog studio", "roble estudio"],
            "rutas": ["%LOCALAPPDATA%\\Roblox\\Versions\\*\\RobloxStudioBeta.exe"],
            "proceso": "RobloxStudioBeta.exe",
        },
        "bloc_de_notas": {
            "nombre": "Bloc de notas",
            "alias": ["bloc de notas", "block de notas", "notepad", "editor de texto"],
            "rutas": ["notepad.exe"],
            "proceso": "Notepad.exe",
        },
        "calculadora": {
            "nombre": "Calculadora",
            "alias": ["calculadora"],
            "rutas": ["calc.exe"],
            "proceso": "CalculatorApp.exe",
        },
    },
    "webs": {
        "youtube": {"nombre": "YouTube", "alias": ["youtube", "you tube"], "url": "https://www.youtube.com"},
        "google": {"nombre": "Google", "alias": ["google"], "url": "https://www.google.com"},
        "github": {"nombre": "GitHub", "alias": ["github", "git hub"], "url": "https://github.com"},
        "roblox": {"nombre": "Roblox", "alias": ["roblox"], "url": "https://www.roblox.com"},
    },
    "accesos_rapidos": [
        {"etiqueta": "Roblox Studio", "tipo": "app", "destino": "roblox_studio"},
        {"etiqueta": "VS Code", "tipo": "app", "destino": "vscode"},
        {"etiqueta": "YouTube", "tipo": "web", "destino": "youtube"},
        {"etiqueta": "Bloc de notas", "tipo": "app", "destino": "bloc_de_notas"},
    ],
    "macros": {
        "nota_de_prueba": {
            "nombre": "Nota de prueba",
            "descripcion": "Abre el Bloc de notas, crea una pestaña nueva y escribe un saludo.",
            "confirmar_inicio": True,
            "pasos": [
                {"accion": "abrir_app", "app": "bloc_de_notas"},
                {"accion": "esperar_ventana", "titulo": ["Bloc de notas", "Notepad"], "timeout": 20, "activar": True},
                {"accion": "esperar", "segundos": 1},
                {"accion": "teclas", "teclas": "ctrl+n"},
                {"accion": "esperar", "segundos": 1},
                {"accion": "escribir", "texto": "Hola, soy Nova. ¿Qué tal el día? ¡Mañana más!"},
                {"accion": "captura"},
            ],
        },
        "roblox_baseplate": {
            "nombre": "Roblox: nuevo Baseplate",
            "descripcion": "Abre Roblox Studio y pulsa la plantilla Baseplate. Requiere calibrar la imagen.",
            "confirmar_inicio": True,
            "pasos": [
                {"accion": "abrir_app", "app": "roblox_studio"},
                {"accion": "esperar_ventana", "titulo": "Roblox Studio", "timeout": 120, "activar": True},
                {"accion": "clic_imagen", "imagen": "imagenes/roblox_baseplate.png", "timeout": 60, "confianza": 0.85},
            ],
        },
        "roblox_publicar": {
            "nombre": "Roblox: publicar",
            "descripcion": "Publica el lugar abierto en Roblox Studio. Requiere calibrar las coordenadas del botón.",
            "confirmar_inicio": True,
            "pasos": [
                {"accion": "esperar_ventana", "titulo": "Roblox Studio", "timeout": 10, "activar": True},
                {"accion": "clic", "x": None, "y": None, "critico": True, "descripcion": "Pulsar el botón Publicar"},
            ],
        },
    },
}


class ConfigError(ValueError):
    """La configuración propuesta no es válida."""


def _merge(defaults: Any, data: Any) -> Any:
    """Completa claves ausentes. Las colecciones del usuario no se rellenan."""
    if not isinstance(defaults, dict) or not isinstance(data, dict):
        return copy.deepcopy(data)
    result = {}
    for key, value in defaults.items():
        if key not in data:
            result[key] = copy.deepcopy(value)
        elif key in ("aplicaciones", "webs", "macros", "accesos_rapidos"):
            result[key] = copy.deepcopy(data[key])
        else:
            result[key] = _merge(value, data[key])
    for key, value in data.items():
        result.setdefault(key, copy.deepcopy(value))
    return result


def is_loopback_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        _ = parts.port  # valida el número de puerto
    except ValueError:
        return False
    return parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS


def is_web_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def _number(value: Any, low: float, high: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high


def _strings(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def validate_config(cfg: dict) -> list[str]:
    """Devuelve la lista de errores (vacía si la configuración es válida)."""
    errors: list[str] = []
    for section in ("archivos", "interfaz", "ollama", "voz", "sistema", "aplicaciones", "webs", "macros"):
        if not isinstance(cfg.get(section), dict):
            errors.append(f"La sección '{section}' debe ser un objeto.")
    if not isinstance(cfg.get("accesos_rapidos"), list):
        errors.append("'accesos_rapidos' debe ser una lista.")
    if errors:
        return errors

    ollama, voz, sistema = cfg["ollama"], cfg["voz"], cfg["sistema"]
    if cfg["archivos"].get("permiso_protegidas") not in PERMISSION_MODES:
        errors.append("archivos.permiso_protegidas debe ser preguntar, prohibir o sin_preguntar.")
    if not isinstance(ollama.get("estilo"), str) or len(ollama["estilo"]) > 200:
        errors.append("ollama.estilo debe ser un texto de 200 caracteres como mucho.")
    if cfg["interfaz"].get("idioma") not in ("es", "en", "de", "fr"):
        errors.append("interfaz.idioma debe ser es, en, de o fr.")
    for section, key in (("archivos", "powershell_sin_preguntar"), ("interfaz", "segundo_plano"), ("interfaz", "avisar_versiones"),
                         ("sistema", "iniciar_con_windows")):
        if not isinstance(cfg[section].get(key), bool):
            errors.append(f"{section}.{key} debe ser verdadero o falso.")
    if not isinstance(ollama.get("url"), str) or not is_loopback_url(ollama["url"]):
        errors.append("ollama.url debe apuntar a este equipo (http://localhost:PUERTO).")
    if not isinstance(ollama.get("modelo"), str) or not ollama["modelo"].strip():
        errors.append("ollama.modelo no puede estar vacío.")
    if not isinstance(ollama.get("ruta"), str):
        errors.append("ollama.ruta debe ser texto.")
    if not _number(ollama.get("tiempo_inicio_s"), 1, 300):
        errors.append("ollama.tiempo_inicio_s debe estar entre 1 y 300.")
    for key in ("microfono", "ruta_modelo_vosk", "voz_tts"):
        if not isinstance(voz.get(key), str):
            errors.append(f"voz.{key} debe ser texto.")
    if not isinstance(voz.get("palabra_clave"), str) or not voz["palabra_clave"].strip():
        errors.append("voz.palabra_clave no puede estar vacía.")
    if not _strings(voz.get("variantes_palabra_clave")):
        errors.append("voz.variantes_palabra_clave debe ser una lista de textos.")
    if not _number(voz.get("velocidad"), 80, 350):
        errors.append("voz.velocidad debe estar entre 80 y 350.")
    if not _number(voz.get("volumen"), 0, 1):
        errors.append("voz.volumen debe estar entre 0 y 1.")
    if voz.get("idioma") not in ("es", "en", "de", "fr"):
        errors.append("voz.idioma debe ser es, en, de o fr.")
    if not isinstance(voz.get("voz_natural"), str) or voz.get("oido") not in ("small", "medium"):
        errors.append("voz.voz_natural u oido no son válidos.")
    if not isinstance(cfg["ollama"].get("modelo_vision"), str):
        errors.append("ollama.modelo_vision debe ser texto.")
    try:
        if voz.get("atajo"):
            hotkey.parse(voz["atajo"])
        elif voz.get("atajo") != "":
            errors.append("voz.atajo debe ser texto.")
    except (ValueError, AttributeError) as exc:
        errors.append(str(exc))
    for section, key in (("ollama", "ordenes_rapidas"), ("ollama", "confirmar_acciones_ia"),
                         ("voz", "escucha_continua"),
                         ("voz", "respuesta_hablada"), ("sistema", "confirmar_cierre"),
                         ("interfaz", "intro"), ("interfaz", "animaciones"),
                         ("interfaz", "tutorial_visto")):
        if not isinstance(cfg[section].get(key), bool):
            errors.append(f"{section}.{key} debe ser true o false.")
    if not isinstance(sistema.get("carpeta_capturas"), str) or not sistema["carpeta_capturas"].strip():
        errors.append("sistema.carpeta_capturas no puede estar vacía.")
    if not _number(sistema.get("paso_volumen"), 1, 100):
        errors.append("sistema.paso_volumen debe estar entre 1 y 100.")

    for key, app in cfg["aplicaciones"].items():
        if not (isinstance(app, dict) and isinstance(app.get("nombre"), str)
                and _strings(app.get("alias")) and _strings(app.get("rutas"))
                and isinstance(app.get("proceso", ""), str)
                and _strings(app.get("argumentos", []))):
            errors.append(f"Aplicación '{key}': se necesitan nombre, alias (lista) y rutas (lista).")
    for key, web in cfg["webs"].items():
        if not (isinstance(web, dict) and isinstance(web.get("nombre"), str)
                and _strings(web.get("alias")) and isinstance(web.get("url"), str)
                and is_web_url(web["url"])):
            errors.append(f"Web '{key}': se necesitan nombre, alias (lista) y una URL http(s).")
    for index, item in enumerate(cfg["accesos_rapidos"], 1):
        if not (isinstance(item, dict) and isinstance(item.get("etiqueta"), str)
                and item.get("tipo") in ("app", "web") and isinstance(item.get("destino"), str)):
            errors.append(f"Acceso rápido {index}: etiqueta, tipo (app|web) y destino.")

    from .macro_engine import validate_macro  # import diferido: evita ciclo

    for key, macro in cfg["macros"].items():
        errors.extend(f"Macro '{key}': {e}" for e in validate_macro(macro, cfg))
    return errors


class ConfigManager:
    """Acceso seguro entre hilos a la configuración persistente."""

    def __init__(self, path: Path | str = CONFIG_PATH):
        self.path = Path(path)
        self.warnings: list[str] = []
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict:
        if not self.path.exists():
            data = copy.deepcopy(DEFAULT_CONFIG)
            self._write(data)
            return data
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                raise ConfigError("El contenido no es un objeto JSON.")
            data = _merge(DEFAULT_CONFIG, raw)
            errors = validate_config(data)
            if errors:
                raise ConfigError(" ".join(errors[:5]))
            return data
        except (OSError, ValueError, TypeError) as exc:
            backup = self.path.with_name(f"config.invalido-{datetime.now():%Y%m%d-%H%M%S}.json")
            try:
                shutil.copy2(self.path, backup)
                note = f"Se guardó una copia en {backup.name}."
            except OSError:
                note = "No se pudo crear una copia de seguridad."
            self.warnings.append(
                f"config.json no es válido ({exc}). {note} Se usan los valores predeterminados "
                "sin sobrescribir el archivo hasta que guardes."
            )
            return copy.deepcopy(DEFAULT_CONFIG)

    def _write(self, data: dict) -> None:
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, self.path)

    def snapshot(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._data)

    def section(self, name: str) -> Any:
        with self._lock:
            return copy.deepcopy(self._data[name])

    def save(self, data: dict) -> None:
        """Valida y guarda de forma atómica; lanza ``ConfigError`` si no es válida."""
        errors = validate_config(data)
        if errors:
            raise ConfigError("\n".join(errors))
        with self._lock:
            self._write(data)
            self._data = copy.deepcopy(data)

    def set_value(self, section: str, key: str, value: Any) -> None:
        with self._lock:
            data = copy.deepcopy(self._data)
            data[section][key] = value
            self.save(data)


def expand_path(value: str) -> Path:
    """Expande variables de entorno y ``~``; las rutas relativas parten del proyecto."""
    text = os.path.expandvars(os.path.expanduser(value.strip().strip('"')))
    path = Path(text)
    return path if path.is_absolute() else PROJECT_DIR / path
