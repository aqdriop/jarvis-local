"""Puente entre la interfaz web y el asistente.

No depende de la ventana: ``host`` aporta los diálogos y el foco, así que se
puede probar en cualquier sistema. Los métodos públicos son los que la página
puede llamar; todo lo interno empieza por ``_``.
"""

from __future__ import annotations

import json
import logging
import queue
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

from .. import __version__, dictation, natural, ollama_client
from ..agenda import AgendaError
from ..assistant import Assistant
from ..config_manager import PROJECT_DIR, ConfigError
from ..events import EventBus
from ..macro_engine import describe_step, is_critical_step, validate_macro
from ..recorder import STOP_HOTKEY, Recorder
from ..rules import Intent

OLLAMA_LOOK = {
    ollama_client.STOPPED: ("off", "IA apagada"),
    ollama_client.STARTING: ("starting", "IA iniciando…"),
    ollama_client.EXTERNAL: ("on", "Ollama activo"),
    ollama_client.OWNED: ("on", "IA iniciada por Nova"),
}
VOICE_TEXT = {
    "inactivo": "Micrófono inactivo",
    "escuchando": "Te escucho…",
    "dictando": "Dictando…",
    "esperando": "Di «{palabra}»",
    "procesando": "Procesando…",
    "error": "Error de micrófono",
}
# Claves que la página puede modificar en cada sección.
EDITABLE = {
    "archivos": {"permiso_protegidas", "powershell_sin_preguntar"},
    "voz": {"microfono", "ruta_modelo_vosk", "palabra_clave", "variantes_palabra_clave", "voz_tts",
            "velocidad", "volumen", "escucha_continua", "respuesta_hablada", "idioma", "oido", "voz_natural", "atajo"},
    "ollama": {"modelo", "modelo_vision", "ruta", "url", "tiempo_inicio_s", "confirmar_acciones_ia", "ordenes_rapidas",
               "estilo"},
    "sistema": {"carpeta_capturas", "paso_volumen", "confirmar_cierre", "iniciar_con_windows"},
    "interfaz": {"intro", "animaciones", "tutorial_visto", "idioma", "segundo_plano", "avisar_versiones"},
}


def _fail(message: str) -> dict:
    return {"ok": False, "error": message}


class Api:
    def __init__(self, assistant: Assistant, events: EventBus, host):
        self._assistant = assistant
        self._events = events
        self._config = assistant.config
        self._host = host
        self._confirms: dict[int, object] = {}
        self._next_id = 0
        self._started = False
        self._poll_lock = threading.Lock()
        self._recorder = Recorder(self._recorded)
        self._recording: list[dict] = []  # pasos grabados pendientes de guardar
        assistant.hide_window = self._step_aside

    # --- Arranque y eventos --------------------------------------------------
    def init(self) -> dict:
        """Estado inicial. La primera llamada pone en marcha el asistente."""
        if not self._started:
            self._started = True
            self._assistant.start()
            self.refresh_devices()
            if self._config.section("interfaz").get("avisar_versiones"):
                self.check_updates()
        return {"version": __version__, "config": self._config.snapshot(),
                "history": self._assistant.history.entries(200), "hidden": bool(getattr(self._host, "hidden", False)),
                **self.chat_state()}

    def chat_state(self) -> dict:
        a = self._assistant
        return {"chats": a.chats.list(), "chat": a.chats.current(), "chat_entries": a.chat_entries()}

    def new_chat(self) -> dict:
        if self._assistant.busy():
            return {"ok": False, "error": "Espera a que Nova termine antes de abrir otro chat.", **self.chat_state()}
        self._assistant.new_chat()
        return {"ok": True, **self.chat_state()}

    def open_chat(self, chat_id: str) -> dict:
        if not self._assistant.open_chat(str(chat_id)):
            error = "Espera a que Nova termine antes de cambiar de chat." if self._assistant.busy() else "Ese chat no existe."
            return {"ok": False, "error": error, **self.chat_state()}
        return {"ok": True, **self.chat_state()}

    def search_history(self, text: str = "", only_errors: bool = False, chat: str = "") -> list:
        return self._assistant.history.search(str(text)[:200], bool(only_errors), str(chat or ""))

    def run_diagnostics(self) -> None:
        """Comprueba la instalación sin cerrar nada. El resultado llega como suceso «diagnostic»."""
        def task() -> None:
            from .. import diagnostico

            try:
                results = diagnostico.run_checks(self._config, skip=diagnostico.EN_USO)
            except Exception as exc:  # no debe dejar la pantalla pillada
                results = [("Diagnóstico", False, str(exc))]
            self._events.emit("diagnostic", results, list(diagnostico.EN_USO))

        threading.Thread(target=task, daemon=True, name="nova-diagnostico").start()

    def poll(self) -> list:
        """Espera (hasta 1 s) y devuelve los sucesos pendientes para pintarlos."""
        with self._poll_lock:
            out: list[dict] = []
            for key, request in list(self._confirms.items()):
                if request.done.is_set():  # cancelada o caducada
                    del self._confirms[key]
                    out.append({"name": "confirm_closed", "data": [key]})
            try:
                first = self._events.queue.get(timeout=0.05 if out else 1.0)
            except queue.Empty:
                return out
            pending = [first]
            while len(pending) < 300:
                try:
                    pending.append(self._events.queue.get_nowait())
                except queue.Empty:
                    break
            for event in pending:
                try:
                    converted = self._convert(event.name, event.data)
                except Exception:  # un evento defectuoso no debe parar el bucle
                    logging.exception("Error al preparar el evento %s", event.name)
                    continue
                if converted:
                    out.append(converted)
            return out

    def _convert(self, name: str, data: tuple) -> dict | None:
        if name == "confirm":
            request = data[0]
            if request.done.is_set():
                return None
            self._next_id += 1
            self._confirms[self._next_id] = request
            self._host.attention()
            return {"name": name, "data": [self._next_id, request.title, request.message]}
        if name == "macro_end":
            macro = self._config.section("macros").get(data[0], {})
            if macro.get("minimizar"):
                self._host.attention()
        if name in ("recorded", "reminder"):
            self._host.attention()
        if name == "ollama":
            state, label = OLLAMA_LOOK.get(data[0], ("off", str(data[0])))
            return {"name": name, "data": [state, label, data[1]]}
        if name == "voice":
            state, detail = data
            if state == "aviso":
                return {"name": "log", "data": ["aviso", detail]}
            word = self._config.section("voz")["palabra_clave"].capitalize()
            return {"name": name, "data": [state, VOICE_TEXT.get(state, state).format(palabra=word), detail]}
        if name == "action":
            entry = self._assistant.history.entries(1)
            return {"name": name, "data": [*data, entry[0] if entry else None]}
        return {"name": name, "data": list(data)}

    # --- Órdenes ---------------------------------------------------------------
    def submit(self, text: str) -> None:
        self._assistant.submit(str(text)[:2000])

    def start_dictation(self) -> dict:
        self._assistant.hush()
        if not self._assistant.listener:
            return _fail("El micrófono no está disponible.")
        self._assistant.listener.set_dictation(True)
        return {"ok": True}

    def stop_dictation(self) -> None:
        """Deja de escuchar; «dictation_end» llega cuando ya no quedan palabras pendientes."""
        if self._assistant.listener:
            self._assistant.listener.set_dictation(False)
        else:
            self._events.emit("dictation_end")

    def dictate(self, text: str, heard: str, selected: int | None = None) -> dict:
        return dictation.apply(str(text), str(heard), None if selected is None else int(selected),
                               self._config.section("voz")["idioma"])

    def undo(self) -> None:
        self._assistant.submit("deshaz", "interfaz")

    def cancel(self) -> None:
        self._assistant.cancel_all()

    def answer_confirm(self, key: int, accepted: bool) -> None:
        request = self._confirms.pop(int(key), None)
        if request:
            request.answer(accepted is True)

    def set_toggle(self, key: str, value: bool) -> dict:
        if key not in ("escucha_continua", "respuesta_hablada"):
            return _fail("Opción no permitida.")
        try:
            self._config.set_value("voz", key, bool(value))
        except (ConfigError, OSError) as exc:
            return _fail(f"No se pudo guardar: {exc}")
        if key == "escucha_continua" and self._assistant.listener:
            self._assistant.listener.set_continuous(bool(value))
        if key == "respuesta_hablada" and not value:
            self._assistant.hush()
        return {"ok": True}

    def shortcut(self, index: int) -> None:
        shortcuts = self._config.section("accesos_rapidos")
        if not 0 <= int(index) < len(shortcuts):
            return
        item = shortcuts[int(index)]
        target = item["destino"]
        if item["tipo"] == "web":
            web = self._config.section("webs").get(target)
            target = web["url"] if web else target
        intent = Intent("open_app" if item["tipo"] == "app" else "open_web", target)
        threading.Thread(target=self._assistant.execute, daemon=True,
                         args=(intent, f"Acceso rápido: {item['etiqueta']}", "interfaz")).start()

    def run_macro(self, key: str) -> None:
        self._assistant.run_macro(str(key))

    def preview_macro(self, key: str) -> list:
        config = self._config.snapshot()
        macro = config["macros"].get(key)
        if not macro:
            return []
        return [{"text": describe_step(step, config), "critical": is_critical_step(step)}
                for step in macro["pasos"]]

    # --- Grabación de macros ----------------------------------------------------
    def _step_aside(self) -> None:
        self._host.minimize()
        time.sleep(0.6)

    def start_recording(self) -> dict:
        if self._assistant.macro_running:
            return _fail("Hay una macro en marcha. Espera o cancélala antes de grabar.")
        self._assistant.hush()
        try:
            self._recorder.start()
        except OSError as exc:
            return _fail(str(exc))
        self._host.minimize()
        return {"ok": True, "hotkey": STOP_HOTKEY}

    def stop_recording(self) -> None:
        self._recorder.stop()

    def _recorded(self, steps: list[dict], reason: str) -> None:
        self._recording = steps
        config = self._config.snapshot()
        self._events.emit("recorded", [describe_step(s, config) for s in steps], reason)

    def save_recording(self, name: str) -> dict:
        name = " ".join(str(name).split())[:60]
        if not self._recording:
            return _fail("No hay ninguna grabación que guardar.")
        if not name:
            return _fail("Ponle un nombre a la macro.")
        data = self._config.snapshot()
        base = "".join(c if c.isalnum() else "_" for c in name.lower()).strip("_") or "grabada"
        key, number = base, 1
        while key in data["macros"]:
            number += 1
            key = f"{base}_{number}"
        data["macros"][key] = {"nombre": name, "descripcion": f"Grabada el {time.strftime('%d/%m/%Y a las %H:%M')}.",
                               "confirmar_inicio": True, "minimizar": True, "pasos": self._recording}
        result = self._commit(data)
        if result["ok"]:
            self._recording = []
            result["key"] = key
        return result

    def discard_recording(self) -> None:
        self._recording = []

    def history(self) -> list:
        return self._assistant.history.entries(200)

    def clear_history(self) -> list:
        self._assistant.history.clear()
        return self.history()

    # --- Configuración -------------------------------------------------------
    def _commit(self, data: dict) -> dict:
        previous = self._config.snapshot()
        try:
            self._config.save(data)
        except (ConfigError, OSError) as exc:
            return _fail(str(exc))
        self._assistant.apply_settings(previous)
        return {"ok": True, "config": self._config.snapshot()}

    def save_settings(self, changes: dict) -> dict:
        data = self._config.snapshot()
        for section, values in changes.items():
            if section in EDITABLE and isinstance(values, dict):
                data[section].update({k: v for k, v in values.items() if k in EDITABLE[section]})
            elif section == "webs" and isinstance(values, dict):
                data["webs"] = values
            elif section == "accesos_rapidos" and isinstance(values, list):
                data["accesos_rapidos"] = values
            else:
                return _fail(f"Sección no permitida: {section}")
        return self._commit(data)

    def save_app(self, key: str, entry: dict) -> dict:
        key = str(key).strip().lower().replace(" ", "_")
        if not key or not str(entry.get("nombre", "")).strip():
            return _fail("Indica identificador y nombre.")
        data = self._config.snapshot()
        app = data["aplicaciones"].get(key, {})
        app.update({k: entry[k] for k in ("nombre", "alias", "rutas", "proceso") if k in entry})
        app.setdefault("alias", [])
        app.setdefault("rutas", [])
        data["aplicaciones"][key] = app
        return self._commit(data)

    def delete_app(self, key: str) -> dict:
        data = self._config.snapshot()
        if data["aplicaciones"].pop(key, None) is None:
            return _fail("Esa aplicación no existe.")
        data["accesos_rapidos"] = [a for a in data["accesos_rapidos"]
                                   if not (a["tipo"] == "app" and a["destino"] == key)]
        return self._commit(data)

    def save_macro(self, key: str, text: str, store: bool) -> dict:
        data = self._config.snapshot()
        try:
            macro = json.loads(text)
        except ValueError as exc:
            return _fail(f"JSON no válido: {exc}")
        errors = validate_macro(macro, data)
        if errors:
            return _fail("\n".join(errors))
        if not store:
            return {"ok": True}
        key = str(key).strip().lower().replace(" ", "_")
        if not key:
            return _fail("Indica un identificador para la macro.")
        data["macros"][key] = macro
        return self._commit(data)

    def delete_macro(self, key: str) -> dict:
        data = self._config.snapshot()
        if data["macros"].pop(key, None) is None:
            return _fail("Esa macro no existe.")
        return self._commit(data)

    # --- Dispositivos e IA ---------------------------------------------------
    def refresh_devices(self) -> None:
        def task() -> None:
            from ..voice import VoiceError, list_microphones

            try:
                names = [name for _, name in list_microphones()]
                self._events.emit("microphones", names)
                if not names:
                    self._events.emit("voice", "error", "No se ha detectado ningún micrófono.")
            except (VoiceError, OSError) as exc:
                self._events.emit("microphones", [])
                self._events.emit("voice", "error", f"Micrófono no disponible: {exc}")

        threading.Thread(target=task, daemon=True).start()
        if self._assistant.speaker:
            self._assistant.speaker.request_voices()

    def test_voice(self) -> None:
        if self._assistant.speaker:
            self._assistant.speaker.say("Hola, soy Nova. Así suena mi voz.", force=True)

    def refresh_models(self) -> None:
        self._assistant.refresh_models()

    def pull_model(self, model: str) -> None:
        """La página solo llama aquí después de que el usuario confirme."""
        if str(model).strip():
            self._assistant.pull_model(str(model).strip())

    # --- Memoria ----------------------------------------------------------------
    def memory(self) -> list:
        return self._assistant.memory.facts()

    def add_memory(self, fact: str) -> dict:
        return self._memory_change(lambda memory: memory.add(str(fact)))

    def delete_memory(self, fact: str) -> dict:
        return self._memory_change(lambda memory: memory.remove(str(fact)))

    def _memory_change(self, change) -> dict:
        try:
            change(self._assistant.memory)
        except (ValueError, OSError) as exc:
            return _fail(str(exc))
        return {"ok": True}

    # --- Agenda ---------------------------------------------------------------
    def agenda(self) -> dict:
        return self._assistant.agenda.snapshot()

    def add_reminder(self, text: str, when: str) -> dict:
        """``when`` llega del selector de fecha: AAAA-MM-DDTHH:MM."""
        try:
            moment = datetime.fromisoformat(str(when))
            if moment <= datetime.now():
                return _fail("Esa fecha ya ha pasado.")
            self._assistant.agenda.add_reminder(str(text), moment)
        except (ValueError, TypeError, OSError) as exc:
            return _fail(str(exc) if isinstance(exc, AgendaError) else "Indica qué y cuándo.")
        return {"ok": True}

    def delete_reminder(self, number: int) -> dict:
        return self._agenda_change(lambda agenda: agenda.remove_reminder(int(number)))

    def save_routine(self, name: str, instructions: str, clock: str) -> dict:
        return self._agenda_change(lambda agenda: agenda.save_routine(str(name), str(instructions), str(clock)))

    def delete_routine(self, name: str) -> dict:
        return self._agenda_change(lambda agenda: agenda.remove_routine(str(name)))

    def run_routine(self, name: str) -> None:
        self._assistant.run_routine(str(name))

    def _agenda_change(self, change) -> dict:
        try:
            change(self._assistant.agenda)
        except (AgendaError, OSError) as exc:
            return _fail(str(exc))
        return {"ok": True}

    def natural_options(self) -> dict:
        return {"languages": natural.LANGUAGES,
                "voices": [[v, name, natural.has_voice(v)] for v, name in natural.VOICES.items()],
                "ears": [[s, name, natural.has_ear(s)] for s, name in natural.EARS.items()]}

    def download_natural(self, kind: str, name: str) -> None:
        """La página solo llama aquí cuando el usuario pulsa «Descargar»."""
        self._assistant.download_natural(str(kind), str(name))

    def cancel_pull(self) -> None:
        self._assistant.cancel_pull()

    def check_updates(self) -> None:
        """Mira en segundo plano si hay una versión publicada más nueva. Si no hay internet, calla."""
        def task() -> None:
            from .. import updates

            try:
                found = updates.nueva_version(__version__, updates.publicadas())
            except (OSError, ValueError):
                return
            if found:
                kind = "beta" if found["beta"] else "versión"
                self._assistant.log(f"Hay una {kind} nueva: {found['version']}. Descárgala en {found['url']}", "aviso")

        threading.Thread(target=task, daemon=True, name="nova-versiones").start()

    def hardware(self) -> dict:
        from .. import hardware

        ram = hardware.ram_gb()
        return {"ram_gb": ram, "recomendado": hardware.recomendado(ram)}

    def reconnect_ollama(self) -> None:
        self._assistant.connect_ollama()

    # --- Archivos y calibración ----------------------------------------------
    def browse(self, kind: str) -> str:
        return self._host.browse(kind) or ""

    def capture_point(self) -> dict:
        """La cuenta atrás la muestra la página; aquí solo se lee el ratón."""
        import pyautogui

        x, y = pyautogui.position()
        return {"ok": True, "text": f'"x": {x}, "y": {y}'}

    def capture_corner(self, which: str) -> dict:
        import pyautogui

        point = pyautogui.position()
        if which == "first":
            self._corner = (point[0], point[1])
            return {"ok": True}
        first = getattr(self, "_corner", None)
        if first is None:
            return _fail("Falta la primera esquina.")
        box = (min(first[0], point[0]), min(first[1], point[1]), max(first[0], point[0]), max(first[1], point[1]))
        if box[2] - box[0] < 8 or box[3] - box[1] < 8:
            return _fail("Zona demasiado pequeña; repite.")
        from PIL import ImageGrab

        picture = ImageGrab.grab(bbox=box)
        folder = PROJECT_DIR / "imagenes"
        folder.mkdir(exist_ok=True)
        target = folder / f"referencia_{time.strftime('%Y%m%d_%H%M%S')}.png"
        picture.save(target)
        return {"ok": True, "text": f'"imagen": "imagenes/{target.name}"'}

    def import_image(self) -> dict:
        source = self._host.browse("image")
        if not source:
            return _fail("")
        folder = PROJECT_DIR / "imagenes"
        folder.mkdir(exist_ok=True)
        target = folder / Path(source).name
        if Path(source).resolve() != target.resolve():
            if target.exists():  # no se sustituye nada en silencio
                target = folder / f"{target.stem}_{time.strftime('%H%M%S')}{target.suffix}"
            shutil.copy2(source, target)
        return {"ok": True, "text": f'"imagen": {json.dumps("imagenes/" + target.name, ensure_ascii=False)}'}
