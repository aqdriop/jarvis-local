"""Orquestador: recibe órdenes, aplica reglas o IA, ejecuta y registra."""

from __future__ import annotations

import queue
import re
import threading
from datetime import datetime

from . import files, natural, ollama_client, win32
from .actions import ActionError, SystemActions
from .agenda import Agenda
from .agent import TOOLS, Agent
from .chats import Chats
from .config_manager import PROJECT_DIR, ConfigManager
from .events import ConfirmRequest, EventBus
from .history import History
from .hotkey import Hotkey
from .macro_engine import MacroCancelled, MacroError, MacroRunner
from .memory import Memory
from .rules import Intent, RuleEngine, normalize
from .voice import Speaker, VoiceListener

# Solo lo inmediato e inequívoco se hace sin pensar; todo lo demás lo decide la IA.
INSTANT = {"help", "time", "date", "volume_up", "volume_down", "volume_set", "mute", "unmute", "screenshot",
           "lock", "open_app", "open_web", "search_youtube", "search_google", "run_macro", "close_window", "undo"}
WARM_PROMPT = "Eres Nova, la asistente de este ordenador."
HELP_TEXT = ("Pídemelo con tus palabras y yo decido los pasos: «crea en el escritorio una carpeta cocina y dentro "
             "un script de Python», «ordena mis descargas por tipo», «cámbiale el nombre a la carpeta», "
             "«abre YouTube», «baja el volumen». Si algo borra o toca carpetas delicadas, te pregunto. "
             "Pulsa mi logo para ver cómo trabajo.")
CONFIRM_TIMEOUT = 120


class SentenceSplitter:
    """Trocea la respuesta que llega poco a poco en frases que se puedan leer."""

    _END = re.compile(r"(?<=[.!?…:;])\s+|\n+")

    def __init__(self):
        self._buffer = ""

    def feed(self, piece: str) -> list[str]:
        self._buffer += piece
        *complete, self._buffer = self._END.split(self._buffer)
        return [part.strip() for part in complete if part.strip()]

    def flush(self) -> str:
        rest, self._buffer = self._buffer.strip(), ""
        return rest


class Assistant:
    def __init__(self, config: ConfigManager, events: EventBus, history: History | None = None,
                 actions: SystemActions | None = None, start_voice: bool = True,
                 file_manager: files.FileManager | None = None, chats: Chats | None = None):
        self.config = config
        self.events = events
        self.history = history or History()
        self.files = file_manager or files.FileManager(
            PROJECT_DIR / "datos", PROJECT_DIR, lambda: self.config.section("archivos")["permiso_protegidas"])
        self.chats = chats or Chats(self.files.data_dir / "chats.json")
        self.actions = actions or SystemActions(config)
        self._commands: queue.Queue = queue.Queue()
        self._cancel = threading.Event()
        self._closing = threading.Event()
        self._macro_cancel = threading.Event()
        self._pull_cancel = threading.Event()
        self._macro_thread: threading.Thread | None = None
        self.hide_window = None  # lo pone la interfaz: minimizar al ejecutar macros grabadas
        self._confirmations: set[ConfirmRequest] = set()
        self._pending = ""
        self._answering = threading.Event()  # hay una respuesta de IA llegando
        self._hushed = threading.Event()  # el usuario pidió no leer el resto
        self.speaker = None
        self.listener = None
        self.agent = Agent(self)
        self.memory = Memory(self.files.data_dir / "memoria.json", lambda: events.emit("memory"))
        self.hotkey: Hotkey | None = None
        self.agenda = Agenda(self.files.data_dir / "agenda.json", self._remind, self._routine,
                             lambda: events.emit("agenda"))
        self._end_stream = None
        self._build_ollama()
        if start_voice:
            self.speaker = Speaker(config, lambda m: self.log(m, "aviso"),
                                   lambda voices: events.emit("voices", voices))
            self.listener = VoiceListener(
                config, lambda text: self.submit(text, "voz"),
                lambda state, detail: events.emit("voice", state, detail),
                self._is_speaking, lambda: self.speaker.ended_at,
                on_dictation=lambda text: events.emit("dictated", text),
                on_dictation_end=lambda: events.emit("dictation_end"),
            )
        self._worker_thread = threading.Thread(target=self._worker, daemon=True, name="asistente")
        self._worker_thread.start()

    def _is_speaking(self) -> bool:
        """Entre frase y frase de una respuesta, Nova sigue «hablando»."""
        pending = (self._answering.is_set() and not self._hushed.is_set()
                   and self.config.section("voz")["respuesta_hablada"])
        return self.speaker.speaking.is_set() or pending

    def hush(self) -> None:
        self._hushed.set()
        if self.speaker:
            self.speaker.stop()

    def start(self) -> None:
        for warning in self.config.warnings:
            self.log(warning, "error")
        if self.listener:
            self.listener.preload()
        self.connect_ollama()
        self.agenda.start()
        if self.listener:
            self.set_hotkey()
        threading.Thread(target=self._monitor, daemon=True, name="monitor-ollama").start()
        if self.listener and self.config.section("voz")["escucha_continua"]:
            self.listener.set_continuous(True)

    # --- Atajo, recordatorios y rutinas --------------------------------------
    def set_hotkey(self) -> None:
        if self.hotkey:
            self.hotkey.close()
        self.hotkey = Hotkey(self.config.section("voz")["atajo"], self._hotkey_pressed)
        if self.hotkey.error:
            self.log(self.hotkey.error, "aviso")

    def _hotkey_pressed(self) -> None:
        if not self.listener:
            return
        self.hush()
        try:
            import winsound

            winsound.MessageBeep()
        except ImportError:
            pass
        self.listener.listen_once()

    def _remind(self, item: dict) -> None:
        late = " (se cumplió con Nova cerrada o el equipo suspendido)" if item["tarde"] else ""
        text = f"Recordatorio: {item['texto']}{late}"
        self.events.emit("reminder", text)
        self.say(text)
        self.record(f"Recordatorio {item['id']}", item["texto"], "ok", "agenda", via="agenda")

    def _routine(self, routine: dict) -> None:
        self.run_routine(routine["nombre"], "agenda")

    def run_routine(self, name: str, source: str = "interfaz") -> None:
        routine = self.agenda.find_routine(name)
        if routine:
            self.submit(f"Haz la rutina «{routine['nombre']}»: {routine['instrucciones']}", source)

    # --- Mensajes -----------------------------------------------------------
    def log(self, text: str, level: str = "info") -> None:
        self.events.emit("log", level, text)

    def say(self, text: str, speak: bool = True) -> None:
        self.events.emit("message", "nova", text)
        if speak and self.speaker:
            self.speaker.say(text)

    def record(self, command: str, result: str, status: str, source: str, via: str = "") -> None:
        chat = self.chats.current()
        if source in ("texto", "voz"):
            self.chats.name(chat, command)
        try:
            self.history.add(command, result, status, source, chat=chat, via=via)
        except OSError as exc:
            self.log(f"No se pudo guardar el historial: {exc}", "error")
        self.events.emit("action", command, result, status)

    # --- Chats ---------------------------------------------------------------
    def busy(self) -> bool:
        return self._answering.is_set() or self.macro_running

    def new_chat(self) -> str:
        chat = self.chats.create()
        self.agent.history = []
        self.events.emit("chat_changed")
        return chat["id"]

    def open_chat(self, chat_id: str) -> bool:
        if self.busy():
            return False
        if not self.chats.switch(chat_id):
            return False
        self.agent.restore([e for e in self.history.entries(3000) if e.get("chat", "principal") == chat_id])
        self.events.emit("chat_changed")
        return True

    def chat_entries(self, limit: int = 60) -> list[dict]:
        """Las entradas del chat actual, de la más antigua a la más reciente."""
        current = self.chats.current()
        found = self.history.search(chat=current, limit=limit)
        return list(reversed(found))

    # --- Ollama -------------------------------------------------------------
    def _build_ollama(self) -> None:
        ollama = self.config.section("ollama")
        self.client = ollama_client.OllamaClient(ollama["url"])
        self.server = ollama_client.OllamaServer(self.client, ollama["ruta"], ollama["tiempo_inicio_s"])

    def connect_ollama(self) -> None:
        """Comprueba o arranca el servidor en segundo plano."""
        server = self.server

        def task() -> None:
            self.events.emit("ollama", ollama_client.STARTING, "")
            state = server.ensure_running()
            if self._closing.is_set():
                return
            self.events.emit("ollama", state, server.error)
            if state == ollama_client.STOPPED:
                self.log(server.error, "error")
                return
            self.log("Nova ha iniciado Ollama." if state == ollama_client.OWNED
                     else "Ollama ya estaba activo; Nova no lo inició ni lo detendrá.")
            self.refresh_models()

        threading.Thread(target=task, daemon=True, name="ollama-conectar").start()

    def refresh_models(self) -> None:
        def task() -> None:
            try:
                models = self.client.list_models()
            except ollama_client.OllamaError as exc:
                self.log(str(exc), "error")
                return
            selected = self.config.section("ollama")["modelo"]
            self.events.emit("models", models, selected)
            if self.client.has_model(selected, models):
                self._warm(selected)
            if not self.client.has_model(selected, models):
                self.log(f"El modelo «{selected}» no está instalado. Descárgalo desde Configuración → "
                         f"IA local o con:  ollama pull {selected}", "aviso")

        threading.Thread(target=task, daemon=True, name="ollama-modelos").start()

    def _warm(self, model: str) -> None:
        try:
            # Se procesan ya las instrucciones y las herramientas: la primera orden responde antes.
            self.client.warm(model, self.agent.messages("")[0]["content"], self._closing, TOOLS)
            self.log("IA lista para responder.")
        except (ollama_client.OllamaError, ollama_client.Cancelled):
            pass  # la primera pregunta mostrará el error, si sigue habiéndolo

    def pull_model(self, model: str) -> None:
        """La interfaz solo llama aquí después de que el usuario confirme."""
        self._pull_cancel.set()
        self._pull_cancel = cancel = threading.Event()

        def task() -> None:
            last = [""]

            def progress(text: str) -> None:
                if text != last[0]:
                    last[0] = text
                    self.events.emit("pull", text)

            try:
                self.client.pull(model, cancel, progress)
                self.events.emit("pull", "Descarga completada")
                self.record(f"Descargar modelo {model}", "Modelo descargado.", "ok", "interfaz")
                self.refresh_models()
            except ollama_client.Cancelled:
                self.events.emit("pull", "Descarga cancelada")
            except ollama_client.OllamaError as exc:
                self.events.emit("pull", "Error en la descarga")
                self.record(f"Descargar modelo {model}", str(exc), "error", "interfaz")
                self.log(str(exc), "error")

        threading.Thread(target=task, daemon=True, name="ollama-pull").start()

    def cancel_pull(self) -> None:
        self._pull_cancel.set()

    def download_natural(self, kind: str, name: str) -> None:
        """Descarga una voz natural («voz») o el oído mejorado («oido»)."""
        self._pull_cancel.set()
        self._pull_cancel = cancel = threading.Event()

        def task() -> None:
            what = "la voz" if kind == "voz" else "el oído mejorado"
            try:
                download = natural.download_voice if kind == "voz" else natural.download_ear
                download(name, lambda text: self.events.emit("download", text), cancel)
                self.events.emit("download", "Descarga completada")
                self.record(f"Descargar {what} {name}", "Descargado.", "ok", "interfaz")
                if self.listener:
                    self.listener.reload()
            except natural.DownloadCancelled:
                self.events.emit("download", "Descarga cancelada")
            except Exception as exc:  # red, disco o librería
                self.events.emit("download", "Error en la descarga")
                self.log(f"No se pudo descargar {what}: {exc}", "error")

        threading.Thread(target=task, daemon=True, name="descarga-voz").start()

    def _monitor(self) -> None:
        previous = None
        while not self._closing.wait(5):
            server = self.server
            state = server.refresh()
            if state != previous and state != ollama_client.STARTING:
                self.events.emit("ollama", state, server.error if state == ollama_client.STOPPED else "")
                previous = state

    def apply_settings(self, previous: dict) -> None:
        current = self.config.snapshot()
        autostart = current["sistema"]["iniciar_con_windows"]
        if previous["sistema"]["iniciar_con_windows"] != autostart:
            try:
                win32.set_autostart(autostart)
            except OSError as exc:
                self.log(f"No se pudo cambiar el arranque con Windows: {exc}", "error")
        keys = ("url", "ruta", "tiempo_inicio_s")
        if any(previous["ollama"][k] != current["ollama"][k] for k in keys):
            old = self.server

            def restart() -> None:
                old.stop()  # solo detiene lo que inició Nova
                self._build_ollama()
                self.connect_ollama()

            threading.Thread(target=restart, daemon=True).start()
        elif previous["ollama"]["modelo"] != current["ollama"]["modelo"]:
            self.refresh_models()
        if self.listener and previous["voz"] != current["voz"]:
            self.listener.reload()
            if previous["voz"]["atajo"] != current["voz"]["atajo"]:
                self.set_hotkey()

    # --- Confirmaciones -------------------------------------------------------
    def confirm(self, title: str, message: str, cancel: threading.Event | None = None) -> bool:
        """Pide permiso con un diálogo visible; sin respuesta equivale a «no»."""
        cancel = cancel or self._cancel
        request = ConfirmRequest(title, message)
        self._confirmations.add(request)
        self.events.emit("confirm", request)
        waited = 0.0
        while not request.done.wait(0.1):
            waited += 0.1
            if cancel.is_set() or self._closing.is_set() or waited >= CONFIRM_TIMEOUT:
                request.answer(False)
        self._confirmations.discard(request)
        return request.accepted

    # --- Entrada ----------------------------------------------------------------
    def submit(self, text: str, source: str = "texto") -> None:
        text = text.strip()
        if not text or self._closing.is_set():
            return
        self.events.emit("message", "usuario", text)
        intent = RuleEngine(self.config.snapshot()).parse(text)
        if intent and intent.action == "cancel":
            self.cancel_all()
            self.say("Cancelado.", speak=False)
            self.record(text, "Cancelado.", "cancelado", source, via="orden directa")
            return
        self._commands.put((text, source))

    def cancel_all(self) -> None:
        """Detiene respuesta de IA, macro, voz y confirmaciones pendientes."""
        self._cancel.set()
        self._macro_cancel.set()
        self._pending = ""
        while True:
            try:
                self._commands.get_nowait()
            except queue.Empty:
                break
        for request in list(self._confirmations):
            request.answer(False)
        if self.speaker:
            self.speaker.stop()
        if self.listener:
            self.listener.cancel_once()
            self.listener.set_dictation(False)

    def _worker(self) -> None:
        while not self._closing.is_set():
            try:
                text, source = self._commands.get(timeout=0.2)
            except queue.Empty:
                continue
            self._cancel.clear()
            self.events.emit("busy", True)
            try:
                self.handle(text, source)
            except Exception as exc:  # un fallo no debe detener el asistente
                self.say("Se ha producido un error inesperado.")
                self.record(text, f"Error inesperado: {exc}", "error", source)
            finally:
                self.events.emit("busy", False)

    def handle(self, text: str, source: str) -> None:
        config = self.config.snapshot()
        rules = RuleEngine(config)
        intent = rules.parse(text)
        if self._pending and intent is None:
            intent = rules.parse(f"{self._pending} {text}")
        self._pending = ""
        if intent is None or self._should_think(intent, text, config):
            self._think(text, source, config)
        elif intent.action == "clarify":
            self._pending = intent.pending
            self.say(intent.target)
            self.record(text, intent.target, "aclaración", source, via="aclaración")
        else:
            self.execute(intent, text, source)

    # --- Ejecución ---------------------------------------------------------------
    def describe(self, intent: Intent) -> str:
        config = self.config.snapshot()
        apps, macros = config["aplicaciones"], config["macros"]
        name = apps.get(intent.target, {}).get("nombre", intent.target)
        return {
            "open_app": f"abrir {name}",
            "open_web": f"abrir {intent.target}",
            "search_youtube": f"buscar «{intent.target}» en YouTube",
            "search_google": f"buscar «{intent.target}» en Google",
            "volume_up": "subir el volumen", "volume_down": "bajar el volumen",
            "volume_set": f"poner el volumen al {intent.value} %",
            "mute": "silenciar el sonido", "unmute": "activar el sonido",
            "screenshot": "tomar una captura", "lock": "bloquear el equipo",
            "close_window": f"cerrar {name or 'la ventana activa'}",
            "run_macro": f"ejecutar la macro {macros.get(intent.target, {}).get('nombre', intent.target)}",
        }.get(intent.action, intent.action)

    # --- Archivos ----------------------------------------------------------------
    def terminal(self, command: str, output: str = "", status: str = "ok") -> None:
        if self._end_stream:
            self._end_stream()
        self.events.emit("terminal", command, output, status)

    def execute(self, intent: Intent, command: str, source: str) -> None:
        if intent.action == "run_macro":
            self.run_macro(intent.target, command, source)
            return
        step = self.config.section("sistema")["paso_volumen"]
        now = datetime.now()
        handlers = {
            "help": lambda: HELP_TEXT,
            "time": lambda: f"Son las {now:%H:%M}.",
            "date": lambda: f"Hoy es {now:%d/%m/%Y}.",
            "open_app": lambda: self.actions.open_app(intent.target),
            "open_web": lambda: self.actions.open_url(intent.target),
            "search_youtube": lambda: self.actions.search("youtube", intent.target),
            "search_google": lambda: self.actions.search("google", intent.target),
            "volume_up": lambda: self.actions.change_volume(delta=intent.value or step),
            "volume_down": lambda: self.actions.change_volume(delta=-(intent.value or step)),
            "volume_set": lambda: self.actions.change_volume(level=intent.value),
            "mute": lambda: self.actions.set_mute(True),
            "unmute": lambda: self.actions.set_mute(False),
            "screenshot": self.actions.screenshot,
            "lock": self.actions.lock,
            "close_window": lambda: self._close(intent.target),
            "undo": self.files.undo,
        }
        handler = handlers.get(intent.action)
        if handler is None:  # lista cerrada: cualquier otra cosa se rechaza
            self.say("Esa operación no está permitida.")
            return
        try:
            result, status = handler(), "ok"
        except (ActionError, files.FileError) as exc:
            result, status = str(exc), "error"
        except MacroCancelled:
            result, status = "Operación cancelada.", "cancelado"
        except Exception as exc:
            result, status = f"Falló la automatización: {exc}", "error"
        shown = self._equivalent(intent)
        if shown:
            self.terminal(shown, result, status)
        self.say(result)
        self.record(command, result, status, source, via="orden directa")

    def _equivalent(self, intent: Intent) -> str:
        """Comando de PowerShell que haría lo mismo, para la Terminal."""
        app = self.config.section("aplicaciones").get(intent.target, {})
        search = {"search_youtube": "https://www.youtube.com/results?search_query=",
                  "search_google": "https://www.google.com/search?q="}
        if intent.action == "open_app":
            return f"Start-Process {files.quote((app.get('rutas') or [intent.target])[0])}"
        if intent.action == "open_web":
            return f"Start-Process {files.quote(intent.target)}"
        if intent.action in search:
            return f"Start-Process {files.quote(search[intent.action] + intent.target.replace(' ', '+'))}"
        if intent.action == "undo":
            return "# deshacer el último cambio"
        if intent.action == "lock":
            return "rundll32.exe user32.dll,LockWorkStation"
        if intent.action == "close_window":
            return f"# pedir el cierre de la ventana {app.get('proceso') or intent.target}"
        return ""

    def _close(self, target: str) -> str:
        windows = self.actions.find_windows(target)
        if not windows:
            raise ActionError("No encuentro ninguna ventana abierta que coincida.")
        is_app = target in self.config.section("aplicaciones")
        if len(windows) > 1 and (not is_app or len({w.process for w in windows}) > 1):
            titles = "; ".join(f"«{w.title}»" for w in windows[:5])
            raise ActionError(f"Hay varias ventanas posibles: {titles}. Dime el título con más detalle.")
        if self.config.section("sistema")["confirmar_cierre"]:
            listing = "\n".join(f"• {w.title} ({w.process})" for w in windows)
            if not self.confirm("Cerrar ventana", f"Voy a pedir el cierre de:\n\n{listing}\n\n"
                                "Guarda tu trabajo antes. No se forzará ningún proceso."):
                raise MacroCancelled()
        return self.actions.close_windows(windows)

    @property
    def macro_running(self) -> bool:
        return bool(self._macro_thread and self._macro_thread.is_alive())

    def run_macro(self, key: str, command: str = "", source: str = "interfaz") -> None:
        macro = self.config.section("macros").get(key)
        if not macro:
            self.say("Esa macro no existe.")
            return
        command = command or f"Macro {macro['nombre']}"
        if self._macro_thread and self._macro_thread.is_alive():
            self.say("Ya hay una macro en marcha. Cancélala antes de iniciar otra.")
            return
        self._macro_cancel = cancel = threading.Event()

        def task() -> None:
            runner = MacroRunner(
                self.actions, lambda title, message: self.confirm(title, message, cancel),
                lambda i, total, text, state: self.events.emit("macro", key, i, total, text, state),
                hide=self.hide_window,
            )
            try:
                result, status = runner.run(macro, cancel), "ok"
            except MacroCancelled:
                result, status = "Macro cancelada.", "cancelado"
            except MacroError as exc:
                result, status = str(exc), "error"
            except Exception as exc:
                result, status = f"No se pudo ejecutar la macro: {exc}", "error"
            self.events.emit("macro_end", key, status, result)
            # No se lee en voz alta un error largo completo.
            self.say(result)
            self.record(command, result, status, source, via="macro")

        self._macro_thread = threading.Thread(target=task, daemon=True, name="macro")
        self._macro_thread.start()

    # --- IA -----------------------------------------------------------------------
    def _should_think(self, intent: Intent, text: str, config: dict) -> bool:
        """La IA decide todo. Las reglas fijas quedan para ayuda, deshacer, seguridad y cuando no hay IA."""
        if intent.action in ("help", "undo"):
            return False
        if intent.action == "clarify" and not intent.pending \
                and intent.target.startswith(("Por seguridad", "De acuerdo")):
            return False
        if config["ollama"]["ordenes_rapidas"] and self._instant(intent, text):
            return False
        if not self.client.is_alive():
            return False
        try:
            return self.client.has_model(config["ollama"]["modelo"], self.client.list_models())
        except ollama_client.OllamaError:
            return False

    def _instant(self, intent: Intent, text: str) -> bool:
        """Una orden corta y simple; lo compuesto o dudoso lo piensa la IA."""
        words = normalize(text).split()
        if intent.action == "clarify":
            return bool(intent.pending) or intent.target.startswith(("Por seguridad", "De acuerdo"))
        if intent.action not in INSTANT or self.config.section("voz")["idioma"] != "es":
            return False  # en otros idiomas decide la IA
        if intent.action in ("search_youtube", "search_google", "run_macro"):
            return True
        return len(words) <= 8 and not re.search(r"\b(?:y|luego|despues|tambien)\b|,", normalize(text) + text)

    def _think(self, text: str, source: str, config: dict) -> None:
        model = config["ollama"]["modelo"]
        try:
            if not self.client.is_alive():
                raise ollama_client.OllamaError(
                    "La IA no está disponible porque Ollama está apagado. "
                    "Los comandos directos siguen funcionando.")
            installed = self.client.list_models()
            if not self.client.has_model(model, installed):
                raise ollama_client.OllamaError(
                    f"Falta el modelo «{model}». Descárgalo en Configuración → IA local o con: "
                    f"ollama pull {model}")
            sentences = SentenceSplitter()
            streaming = [False]

            def on_text(piece: str) -> None:
                if not streaming[0]:
                    if not piece.strip() or piece.lstrip().startswith(("{", "<tool", "```json")):
                        return
                    streaming[0] = True
                    self.events.emit("stream_start")
                self.events.emit("stream", piece)
                # La voz empieza con la primera frase, sin esperar a la respuesta completa.
                if self.speaker and not self._hushed.is_set():
                    for sentence in sentences.feed(piece):
                        self.speaker.say(sentence)

            def on_think(piece: str) -> None:
                self.events.emit("think", piece)

            def end_stream() -> None:
                if streaming[0]:
                    streaming[0] = False
                    if self.speaker and not self._hushed.is_set() and (rest := sentences.flush()):
                        self.speaker.say(rest)
                    self.events.emit("stream_end")

            self._end_stream = end_stream
            self._hushed.clear()
            self._answering.set()
            self.events.emit("agent_start", text, model)
            def final_text(piece: str) -> None:
                on_text(piece)

            try:
                answer, status = self.agent.run(text, model, final_text, on_think)
                was_streaming = streaming[0]
                end_stream()
                if not was_streaming:
                    self.say(answer)
            finally:
                end_stream()
                self._answering.clear()
                self.events.emit("agent_end")
            self.record(text, answer[:2000], status, source, via="IA")
        except ollama_client.Cancelled:
            self.record(text, "Respuesta cancelada.", "cancelado", source, via="IA")
        except ollama_client.OllamaError as exc:
            message = str(exc)
            if "does not support tools" in message:
                message = f"El modelo «{model}» no sabe usar herramientas. Elige otro en Configuración → IA local."
            self.say(message)
            self.record(text, message, "error", source, via="IA")

    # --- Cierre -------------------------------------------------------------------
    def shutdown(self) -> None:
        self._closing.set()
        self._pull_cancel.set()
        self.cancel_all()
        if self.listener:
            self.listener.close()
        if self.speaker:
            self.speaker.close()
        if self._macro_thread:
            self._macro_thread.join(timeout=2)
        if self.hotkey:
            self.hotkey.close()
        self.agenda.close()
        self.server.stop()
