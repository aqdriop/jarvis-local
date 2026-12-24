"""Orquestador: recibe órdenes, aplica reglas o IA, ejecuta y registra."""

from __future__ import annotations

import json
import queue
import re
import threading
from datetime import datetime

from . import ai_intents, files, ollama_client
from .actions import ActionError, SystemActions
from .config_manager import PROJECT_DIR, ConfigManager
from .events import ConfirmRequest, EventBus
from .history import History
from .macro_engine import MacroCancelled, MacroError, MacroRunner
from .rules import Intent, RuleEngine
from .voice import Speaker, VoiceListener

CHAT_PROMPT = (
    "Eres Nova, una asistente de escritorio que responde en español. Contesta en una a tres frases "
    "cortas, salvo que te pidan detalle. "
    "En esta conversación no puedes ejecutar acciones en el equipo: nunca digas que has abierto, "
    "cerrado o cambiado algo. Si te lo piden, sugiere una orden directa como «abre VS Code». "
    "No conoces información en tiempo real."
)
MAX_EDIT_CHARS = 2500  # lo que cabe en el contexto del modelo
HELP_TEXT = ("Con archivos: «crea una carpeta Viajes en documentos», «añade \'leche\' al archivo compra», "
             "«mueve el archivo notas a descargas», «elimina la carpeta Viajes», «deshaz». "
             "Además puedo abrir aplicaciones y webs («abre YouTube»), buscar («busca gatos en YouTube»), "
             "cambiar el volumen, hacer capturas, bloquear el equipo, cerrar ventanas y ejecutar macros "
             "(«ejecuta la macro nota de prueba»). Para lo demás consulto a la IA local.")
CONFIRM_TIMEOUT = 120


def _parse_json(text: str) -> object:
    try:
        return json.loads(text)
    except ValueError:
        return None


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
                 file_manager: files.FileManager | None = None):
        self.config = config
        self.events = events
        self.history = history or History()
        self.actions = actions or SystemActions(config)
        self.files = file_manager or files.FileManager(
            PROJECT_DIR / "datos", PROJECT_DIR, lambda: self.config.section("archivos")["permiso_protegidas"])
        self._commands: queue.Queue = queue.Queue()
        self._cancel = threading.Event()
        self._closing = threading.Event()
        self._macro_cancel = threading.Event()
        self._pull_cancel = threading.Event()
        self._macro_thread: threading.Thread | None = None
        self.hide_window = None  # lo pone la interfaz: minimizar al ejecutar macros grabadas
        self._confirmations: set[ConfirmRequest] = set()
        self._chat: list[dict] = []
        self._pending = ""
        self._answering = threading.Event()  # hay una respuesta de IA llegando
        self._hushed = threading.Event()  # el usuario pidió no leer el resto
        self.speaker = None
        self.listener = None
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
        threading.Thread(target=self._monitor, daemon=True, name="monitor-ollama").start()
        if self.listener and self.config.section("voz")["escucha_continua"]:
            self.listener.set_continuous(True)

    # --- Mensajes -----------------------------------------------------------
    def log(self, text: str, level: str = "info") -> None:
        self.events.emit("log", level, text)

    def say(self, text: str, speak: bool = True) -> None:
        self.events.emit("message", "nova", text)
        if speak and self.speaker:
            self.speaker.say(text)

    def record(self, command: str, result: str, status: str, source: str) -> None:
        try:
            self.history.add(command, result, status, source)
        except OSError as exc:
            self.log(f"No se pudo guardar el historial: {exc}", "error")
        self.events.emit("action", command, result, status)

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
            self.client.warm(model, CHAT_PROMPT, self._closing)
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
            self.record(text, "Cancelado.", "cancelado", source)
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
        if intent is None:
            self._ask_model(text, source, config)
        elif intent.action == "clarify":
            self._pending = intent.pending
            self.say(intent.target)
            self.record(text, intent.target, "aclaración", source)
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
        self.events.emit("terminal", command, output, status)

    def run_files(self, operations: tuple, command: str, source: str, from_ai: bool = False) -> None:
        results, status, shown = [], "ok", ""
        try:
            for op in operations:
                if self._cancel.is_set():
                    raise MacroCancelled()
                if op.kind == "undo":
                    shown = "# deshacer el último cambio"
                    results.append(self.files.undo())
                    self.terminal(shown, results[-1])
                    continue
                step = self.files.plan(op)
                shown = step.command
                if op.kind == "edit":
                    step.text = self._rewrite(op.text, step.path)
                    step.command = shown = f"Set-Content -Path {files.quote(step.path)} -Value <texto editado>"
                self._authorize(step, from_ai)
                results.append(self.files.run(step))
                self.terminal(step.command, results[-1])
        except MacroCancelled:
            results.append("De acuerdo, no hago nada más.")
            status = "cancelado"
            self.terminal(shown or command, results[-1], status)
        except (files.FileError, ollama_client.OllamaError) as exc:
            results.append(str(exc))
            status = "error"
            self.terminal(shown or f"# {command}", str(exc), status)
        except ollama_client.Cancelled:
            results.append("Operación cancelada.")
            status = "cancelado"
        result = "\n".join(results)
        self.say(result, speak=False)
        if self.speaker:  # no se leen rutas ni archivos enteros
            self.speaker.say({"ok": "Hecho.", "cancelado": "Cancelado."}.get(status, "No he podido hacerlo."))
        self.record(command, result[:2000], status, source)

    def _authorize(self, step: files.Step, from_ai: bool) -> None:
        """Pide permiso según la carpeta, el riesgo y los ajustes."""
        if step.kind in ("read", "list", "open"):
            return
        unattended = step.protected and self.files.mode() == "sin_preguntar"
        ai_check = from_ai and self.config.section("ollama")["confirmar_acciones_ia"]
        ask = ai_check or (not unattended and (step.protected or step.destructive))
        if not ask:
            return
        title = "Carpeta protegida" if step.protected else "Confirmar"
        warning = "\n\n⚠ Es una carpeta protegida de Windows o de tus programas." if step.protected else ""
        preview = f"\n\nTexto nuevo:\n{step.text[:600]}" if step.kind in ("edit", "write", "replace") else ""
        if not self.confirm(title, f"¿Puedo {step.summary}?{warning}{preview}\n\nComando: {step.command}",
                            self._cancel):
            raise MacroCancelled()

    def _rewrite(self, instruction: str, path) -> str:
        content = self.files.read(path)
        if len(content) > MAX_EDIT_CHARS:
            raise files.FileError(f"{path.name} es demasiado largo para que la IA lo edite "
                                  f"(máximo {MAX_EDIT_CHARS} caracteres).")
        model = self.config.section("ollama")["modelo"]
        if not self.client.is_alive():
            raise ollama_client.OllamaError("Para editar texto con la IA hace falta Ollama en marcha.")
        answer = self.client.chat(model, ai_intents.edit_messages(instruction, content), self._cancel).strip()
        if not answer:
            raise files.FileError("La IA no ha devuelto ningún texto.")
        return answer + "\n"

    def execute(self, intent: Intent, command: str, source: str) -> None:
        if intent.action == "files":
            self.run_files(intent.ops, command, source)
            return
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
        }
        handler = handlers.get(intent.action)
        if handler is None:  # lista cerrada: cualquier otra cosa se rechaza
            self.say("Esa operación no está permitida.")
            return
        try:
            result, status = handler(), "ok"
        except ActionError as exc:
            result, status = str(exc), "error"
        except MacroCancelled:
            result, status = "Operación cancelada.", "cancelado"
        except Exception as exc:
            result, status = f"Falló la automatización: {exc}", "error"
        shown = self._equivalent(intent)
        if shown:
            self.terminal(shown, result, status)
        self.say(result)
        self.record(command, result, status, source)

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
            self.record(command, result, status, source)

        self._macro_thread = threading.Thread(target=task, daemon=True, name="macro")
        self._macro_thread.start()

    # --- IA -----------------------------------------------------------------------
    def _ask_model(self, text: str, source: str, config: dict) -> None:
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
            if ai_intents.mentions_files(text):
                raw = self.client.chat(model, ai_intents.file_messages(text), self._cancel,
                                       schema=ai_intents.FILE_SCHEMA)
                operations = ai_intents.validate_file_plan(_parse_json(raw), text)
                if operations:
                    self.run_files(tuple(operations), text, source, from_ai=True)
                    return
                question = ("No he entendido qué hacer con los archivos. Dímelo así: «crea una carpeta Fotos en "
                            "documentos».")
                self.say(question)
                self.record(text, question, "aclaración", source)
                return
            if ai_intents.looks_like_action(text):
                raw = self.client.chat(model, ai_intents.classifier_messages(text, config), self._cancel,
                                       schema=ai_intents.SCHEMA)
                intent = ai_intents.validate_ai_intent(_parse_json(raw), text, config)
                if intent and intent.action == "clarify":
                    self.say(intent.target)
                    self.record(text, intent.target, "aclaración", source)
                    return
                if intent:
                    if config["ollama"]["confirmar_acciones_ia"] and not self.confirm(
                            "Confirmar interpretación",
                            f"He entendido que quieres {self.describe(intent)}.\n\n¿Lo hago?"):
                        self.say("De acuerdo, no hago nada.")
                        self.record(text, "Acción propuesta por la IA rechazada.", "cancelado", source)
                        return
                    self.execute(intent, text, source)
                    return
            messages = [{"role": "system", "content": CHAT_PROMPT}, *self._chat,
                        {"role": "user", "content": text}]
            self.events.emit("stream_start")
            sentences = SentenceSplitter()

            def on_text(piece: str) -> None:
                self.events.emit("stream", piece)
                # La voz empieza con la primera frase, sin esperar a la respuesta completa.
                if self.speaker and not self._hushed.is_set():
                    for sentence in sentences.feed(piece):
                        self.speaker.say(sentence)

            self._hushed.clear()
            self._answering.set()
            try:
                answer = self.client.chat(model, messages, self._cancel, on_text=on_text)
                if self.speaker and not self._hushed.is_set() and (rest := sentences.flush()):
                    self.speaker.say(rest)
            finally:
                self._answering.clear()
                self.events.emit("stream_end")
            self._chat = (self._chat + [{"role": "user", "content": text},
                                        {"role": "assistant", "content": answer}])[-12:]
            self.record(text, answer, "ok", source)
        except ollama_client.Cancelled:
            self.record(text, "Respuesta cancelada.", "cancelado", source)
        except ollama_client.OllamaError as exc:
            self.say(str(exc))
            self.record(text, str(exc), "error", source)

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
        self.server.stop()
