"""Acciones del sistema permitidas. Ninguna usa una consola ni ``shell=True``."""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

from . import win32
from .config_manager import ConfigManager, expand_path, is_web_url
from .rules import normalize

_BLOCKED_EXTENSIONS = {".bat", ".cmd", ".ps1", ".vbs", ".js", ".wsf", ".scr", ".com"}


class ActionError(RuntimeError):
    """Fallo con un mensaje apto para mostrar al usuario."""


class SystemActions:
    def __init__(self, config: ConfigManager):
        self.config = config

    # --- Aplicaciones y webs ---------------------------------------------
    def app_info(self, key: str) -> dict:
        app = self.config.section("aplicaciones").get(key)
        if not app:
            raise ActionError(f"La aplicación «{key}» no está configurada.")
        return app

    def resolve_app(self, key: str) -> str:
        """Ruta ejecutable de la aplicación; admite variables, comodines y PATH."""
        app = self.app_info(key)
        for candidate in app["rutas"]:
            if not candidate.strip():
                continue
            expanded = os.path.expandvars(os.path.expanduser(candidate.strip().strip('"')))
            if not os.path.dirname(expanded):
                found = shutil.which(expanded)
                if found:
                    return found
                continue
            if "*" in expanded:
                matches = [m for m in glob.glob(expanded) if os.path.isfile(m)]
                if matches:
                    return max(matches, key=os.path.getmtime)  # versión más reciente
                continue
            path = expand_path(expanded)
            if path.is_file():
                return str(path)
        raise ActionError(f"No encuentro {app['nombre']}. Indica la ruta de su .exe en "
                          "Configuración → Aplicaciones.")

    def open_app(self, key: str) -> str:
        app = self.app_info(key)
        path = self.resolve_app(key)
        suffix = Path(path).suffix.lower()
        if suffix in _BLOCKED_EXTENSIONS:
            raise ActionError(f"Por seguridad no se ejecutan scripts ({suffix}). Usa un .exe o un acceso directo.")
        try:
            if suffix == ".lnk":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                subprocess.Popen([path, *app.get("argumentos", [])], cwd=str(Path(path).parent),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, close_fds=True)
        except OSError as exc:
            raise ActionError(f"No se pudo abrir {app['nombre']}: {exc}") from exc
        return f"He abierto {app['nombre']}."

    def open_url(self, url: str) -> str:
        if not is_web_url(url):
            raise ActionError("Solo puedo abrir direcciones http o https.")
        if not webbrowser.open(url):
            raise ActionError("No hay ningún navegador disponible.")
        return f"He abierto {url}"

    def search(self, engine: str, query: str) -> str:
        base = {"youtube": "https://www.youtube.com/results?search_query=",
                "google": "https://www.google.com/search?q="}[engine]
        self.open_url(base + quote_plus(query))
        return f"Buscando «{query}» en {'YouTube' if engine == 'youtube' else 'Google'}."

    # --- Volumen ----------------------------------------------------------
    @staticmethod
    def _endpoint():
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        return AudioUtilities.GetSpeakers().EndpointVolume

    def change_volume(self, delta: int | None = None, level: int | None = None) -> str:
        step = delta if delta is not None else 0
        try:
            endpoint = self._endpoint()
            current = round(endpoint.GetMasterVolumeLevelScalar() * 100)
            new = max(0, min(100, level if level is not None else current + step))
            endpoint.SetMasterVolumeLevelScalar(new / 100, None)
            if new > 0 and step >= 0:
                endpoint.SetMute(0, None)
            return f"Volumen al {new} %."
        except Exception as exc:  # errores COM sin una jerarquía útil
            if level is not None:
                raise ActionError(f"No se pudo ajustar el volumen (¿hay un dispositivo de salida?): {exc}") from exc
        try:  # alternativa: teclas multimedia (cada pulsación equivale a un 2 %)
            for _ in range(max(1, abs(step) // 2)):
                win32.press_media_key(0xAF if step > 0 else 0xAE)
        except OSError as exc:
            raise ActionError(str(exc)) from exc
        return "He subido el volumen." if step > 0 else "He bajado el volumen."

    def set_mute(self, mute: bool) -> str:
        try:
            self._endpoint().SetMute(int(mute), None)
        except Exception as exc:
            raise ActionError(f"No se pudo cambiar el silencio (¿hay un dispositivo de salida?): {exc}") from exc
        return "Sonido silenciado." if mute else "Sonido activado."

    # --- Pantalla y sesión -------------------------------------------------
    def screenshot(self) -> str:
        folder = expand_path(self.config.section("sistema")["carpeta_capturas"])
        path = folder / f"captura_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
        try:
            from PIL import ImageGrab

            folder.mkdir(parents=True, exist_ok=True)
            ImageGrab.grab(all_screens=True).save(path)
        except Exception as exc:
            raise ActionError(f"No se pudo guardar la captura: {exc}") from exc
        return f"Captura guardada en {path}"

    def lock(self) -> str:
        try:
            win32.lock_workstation()
        except OSError as exc:
            raise ActionError(str(exc)) from exc
        return "Equipo bloqueado."

    # --- Ventanas -----------------------------------------------------------
    def find_windows(self, target: str) -> list[win32.Window]:
        """``target`` vacío: la ventana superior que no sea Nova."""
        windows = [w for w in win32.list_windows() if w.pid != os.getpid()]
        if not target:
            return windows[:1]
        app = self.config.section("aplicaciones").get(target)
        if app:
            process = app.get("proceso", "").lower()
            matches = [w for w in windows if process and w.process.lower() == process]
            if matches:
                return matches
            names = [normalize(app["nombre"]), *map(normalize, app["alias"])]
        else:
            names = [normalize(target)]
        return [w for w in windows
                if any(len(n) > 2 and re.search(rf"\b{re.escape(n)}\b", normalize(w.title)) for n in names)]

    def close_windows(self, windows: list[win32.Window], timeout: float = 4) -> str:
        for window in windows:
            if not win32.request_close(window.handle):
                raise ActionError(f"No se pudo pedir el cierre de «{window.title}» (¿es de administrador?).")
        deadline = time.monotonic() + timeout
        remaining = windows
        while remaining and time.monotonic() < deadline:
            time.sleep(0.2)
            remaining = [w for w in remaining if win32.window_exists(w.handle)]
        if remaining:
            titles = ", ".join(f"«{w.title}»" for w in remaining)
            raise ActionError(f"Sigue abierta: {titles}. Puede que pida guardar cambios; revísala. No la he forzado.")
        return "He cerrado " + ", ".join(f"«{w.title}»" for w in windows) + "."
