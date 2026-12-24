"""Motor de reglas local: convierte órdenes directas en intenciones sin usar IA."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from . import files
from .config_manager import is_web_url


@dataclass(frozen=True)
class Intent:
    """Operación solicitada. ``action`` pertenece siempre a una lista cerrada."""

    action: str
    target: str = ""
    value: int | None = None
    pending: str = ""  # verbo que falta completar tras una aclaración
    ops: tuple = ()  # operaciones de archivos


_EDGE_PUNCTUATION = "¿¡?!.,;:\"'«»()…"
_UNITS = ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince "
          "dieciseis diecisiete dieciocho diecinueve veinte veintiuno veintidos veintitres "
          "veinticuatro veinticinco veintiseis veintisiete veintiocho veintinueve").split()
_TENS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70,
         "ochenta": 80, "noventa": 90, "cien": 100}

_PREFIXES = re.compile(
    r"^(?:(?:oye|hey|ok|hola|por favor|porfa|puedes|podrias|puede|quiero que|quiero|"
    r"necesito que|necesito|me) )+"
)
_SUFFIXES = re.compile(r"(?: (?:por favor|porfa|gracias|ahora|ahora mismo))+$")
_COMMAND_VERBS = (r"abr|cierr|cerr|sub|baj|aument|silenci|bloque|captur|tom|haz|sac|ejecut|"
                  r"lanz|inici|arranc|pon|busc|crea|borr|elimin|muev|mov|copi|renombr|edit|escrib|anad|agreg|deshag|deshac")
_OPEN = (r"(?:abre|abrir|abras|abreme|abrirme|lanza|lanzar|inicia|iniciar|ejecuta|ejecutar|arranca|"
         r"ve a|entra en|entra a|navega a|visita)")
_CLOSE = r"(?:cierra|cerrar|cierres|cierrame|cerrarme)"
_FILE_EXTENSIONS = {"exe", "bat", "cmd", "ps1", "txt", "doc", "docx", "pdf", "png", "jpg", "py", "msi",
                    "lnk", "vbs"}


def normalize(text: str) -> str:
    """Minúsculas, sin tildes ni puntuación exterior; conserva puntos internos de URLs."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    words = (w.strip(_EDGE_PUNCTUATION) for w in plain.split())
    return " ".join(w for w in words if w)


def spanish_number(text: str) -> int | None:
    """Entiende «40», «40%», «cuarenta» y «cuarenta y cinco» (Vosk dicta en palabras)."""
    text = text.replace("por ciento", "").replace("%", "").strip()
    if text.isdigit():
        return int(text)
    if text in _UNITS:
        return _UNITS.index(text)
    if text in _TENS:
        return _TENS[text]
    match = re.fullmatch(r"(\w+) y (\w+)", text)
    if match and match[1] in _TENS and match[2] in _UNITS[1:10]:
        return _TENS[match[1]] + _UNITS.index(match[2])
    return None


def extract_url(text: str) -> str | None:
    """Devuelve una URL http(s) si el texto es claramente una dirección web."""
    candidate = re.sub(r"\s+punto\s+", ".", text.strip().strip(_EDGE_PUNCTUATION), flags=re.I)
    candidate = re.sub(r"\s+(?:barra)\s+", "/", candidate, flags=re.I)
    if " " in candidate or not candidate:
        return None
    if candidate.lower().startswith(("http://", "https://")):
        return candidate if is_web_url(candidate) else None
    match = re.fullmatch(r"(?:[a-z0-9-]+\.)+([a-z]{2,})(?:[/?#]\S*)?", candidate, re.I)
    if not match or match[1].lower() in _FILE_EXTENSIONS:
        return None
    return "https://" + candidate


def find_by_alias(name: str, items: dict) -> list[str]:
    """Claves de ``items`` cuyo nombre o alias coincide exactamente con ``name``."""
    wanted = normalize(name)
    if not wanted:
        return []
    found = []
    for key, item in items.items():
        names = [key.replace("_", " "), item.get("nombre", ""), *item.get("alias", [])]
        if wanted in {normalize(n) for n in names}:
            found.append(key)
    return found


class RuleEngine:
    def __init__(self, config: dict):
        self.config = config

    def parse(self, text: str) -> Intent | None:
        """Intención reconocida, petición de aclaración o ``None`` (pregunta abierta)."""
        words = [(normalize(w), w.strip(_EDGE_PUNCTUATION)) for w in text.split()]
        words = [(n, o) for n, o in words if n]
        norm = " ".join(n for n, _ in words)
        if not norm:
            return None

        start = 0
        wake = normalize(self.config.get("voz", {}).get("palabra_clave", "nova"))
        prefix = re.match(rf"^(?:(?:oye|hey|ok|hola) )?{re.escape(wake)}(?: |$)", norm)
        if prefix:
            start = prefix.end()
        polite = _PREFIXES.match(norm[start:])
        if polite:
            start += polite.end()
        command = _SUFFIXES.sub("", norm[start:])
        if not command:
            return None
        skipped = len(norm[:start].split())

        def raw(match: re.Match, group: str) -> str:
            """Fragmento original (con tildes y mayúsculas) de un grupo capturado."""
            first = skipped + len(command[: match.start(group)].split())
            count = len(match[group].split())
            return " ".join(o for _, o in words[first: first + count])

        def full(pattern: str) -> re.Match | None:
            return re.fullmatch(pattern, command)

        if re.match(rf"no (?:{_COMMAND_VERBS})", command):
            return Intent("clarify", "De acuerdo, no haré nada.")
        if full(r"(?:cancela|cancelar|detente|para|alto|stop|callate|silencio)(?: (?:todo|la macro|la tarea))?"):
            return Intent("cancel")
        if full(r"ayuda|que puedes hacer|que sabes hacer"):
            return Intent("help")
        if full(r"(?:que hora es|dime la hora)"):
            return Intent("time")
        if full(r"(?:que dia es(?: hoy)?|que fecha es(?: hoy)?|dime la fecha)"):
            return Intent("date")

        # La palabra clave ya se quitó arriba; aquí se mira el texto con sus comillas.
        said = text.strip()
        if start:
            said = " ".join(said.split()[len(norm[:start].split()):])
        operations = files.parse(said)
        if operations:
            return Intent("files", ops=tuple(operations))

        intent = self._volume(command)
        if intent:
            return intent
        if full(r"(?:(?:toma|tomar|haz|hacer|hazme|saca|sacar|realiza)(?: una| la)? )?"
                r"(?:captura(?: de (?:la )?pantalla)?|pantallazo|foto de (?:la )?pantalla)"
                r"|captura(?:r)? (?:la )?pantalla"):
            return Intent("screenshot")
        if full(r"(?:bloquea|bloquear)(?: el| al| la| mi)? (?:equipo|pantalla|ordenador|pc|computadora|sesion)"):
            return Intent("lock")
        if full(r"(?:apaga|reinicia|formatea|apagar|reiniciar)(?: el| mi)? (?:equipo|ordenador|pc|computadora)"
                r"|cierra (?:la )?sesion"):
            return Intent("clarify", "Por seguridad no puedo apagar, reiniciar ni cerrar la sesión. "
                                     "Sí puedo bloquear el equipo.")

        match = full(r"(?:busca|buscar|buscame) (?P<q>.+?) en (?P<e>youtube|you tube|google|internet)") \
            or full(r"(?:busca|buscar|buscame) en (?P<e>youtube|you tube|google|internet) (?P<q>.+)")
        if match:
            engine = "youtube" if match["e"].startswith("you") else "google"
            return Intent("search_" + engine, raw(match, "q"))

        match = full(r"(?:(?:ejecuta|ejecutar|ejecutada|inicia|lanza|corre|arranca|haz) )?"
                     r"(?:la )?macro(?: de)?(?: (?P<x>.+))?")
        if match:
            return self._macro(match["x"] or "")

        match = full(rf"{_CLOSE}(?: (?P<x>.+))?")
        if match:
            return self._close(match, raw)

        match = full(rf"(?P<v>{_OPEN})(?: (?P<x>.+))?")
        if match:
            return self._open(match, raw)
        return None

    def _volume(self, command: str) -> Intent | None:
        noun = r"(?:el )?(?:volumen|sonido|audio)"
        amount = r"(?: (?:en |un )?(?P<n>\d+ ?%?(?: por ciento)?|[a-z]+(?: y [a-z]+)?(?: por ciento)?))?"
        for action, verbs, adverb in (("volume_up", "sube|subir|aumenta|aumentar", "mas"),
                                      ("volume_down", "baja|bajar|reduce|reducir", "menos")):
            if re.fullmatch(rf"(?:{verbs}) {noun} un poco", command):
                return Intent(action)
            match = re.fullmatch(rf"(?:(?:{verbs})(?:le)? {noun}|{adverb} volumen){amount}", command)
            if match:
                text = match["n"] or ""
                if not text:
                    return Intent(action)
                if text == "maximo":
                    return Intent("volume_set", value=100)
                number = spanish_number(text)
                if number is None:
                    return None
                return Intent(action, value=min(number, 100))
        setter = r"(?:(?:pon|pone|ponme|poner|ajusta|sube|subir|baja|bajar) )?"
        match = re.fullmatch(rf"{setter}{noun} (?:al|a|en) (?P<n>.+)", command)
        if match:
            text = match["n"]
            number = {"maximo": 100, "minimo": 0, "la mitad": 50}.get(text, spanish_number(text))
            if number is None or number > 100:
                return Intent("clarify", "Dime un volumen entre 0 y 100.")
            return Intent("volume_set", value=number)
        if re.fullmatch(rf"(?:activa|activar|reactiva|restaura|devuelve) {noun}"
                        r"|quita(?:r)? (?:el )?silencio|desilencia", command):
            return Intent("unmute")
        if re.fullmatch(rf"(?:silencia|silenciar|mutea|enmudece)(?: {noun}| el equipo)?"
                        r"|silencio (?:el )?(?:sonido|audio)"
                        rf"|(?:quita|quitar|desactiva) {noun}", command):
            return Intent("mute")
        return None

    def _macro(self, name: str) -> Intent:
        macros = self.config.get("macros", {})
        found = find_by_alias(name, macros)
        wanted = set(name.split()) - {"de", "la", "el"}
        if not found and wanted:
            found = [k for k, m in macros.items()
                     if wanted <= set(normalize(m.get("nombre", "").replace(":", " ")).split())]
        if len(found) == 1:
            return Intent("run_macro", found[0])
        options = ", ".join(macros[k]["nombre"] for k in (found or macros)) or "ninguna"
        return Intent("clarify", f"¿Qué macro quieres ejecutar? Opciones: {options}.", pending="ejecuta la macro")

    def _close(self, match: re.Match, raw) -> Intent:
        target = match["x"]
        if not target:
            return Intent("clarify", "¿Qué ventana o aplicación quieres cerrar?", pending="cierra")
        if re.fullmatch(r"(?:(?:la|esta|esa) )?ventana(?: (?:actual|activa))?|esto|eso", target):
            return Intent("close_window")
        if re.fullmatch(r"(?:todo|todas(?: las ventanas)?|todas las aplicaciones)", target):
            return Intent("clarify", "Cierro las ventanas de una en una para no perder trabajo. "
                                     "¿Cuál quieres cerrar?", pending="cierra")
        clean = re.sub(r"^(?:(?:la ventana|la aplicacion|el programa)(?: de)? |el |la )", "", target)
        offset = len(target.split()) - len(clean.split())
        original = " ".join(raw(match, "x").split()[offset:])
        apps = find_by_alias(clean, self.config.get("aplicaciones", {}))
        return Intent("close_window", apps[0] if len(apps) == 1 else original)

    def _open(self, match: re.Match, raw) -> Intent | None:
        verb, target = match["v"], match["x"]
        explicit = verb.startswith(("abr", "ve", "entra", "navega", "visita"))
        if not target:
            return Intent("clarify", "¿Qué quieres que abra?", pending="abre") if explicit else None
        clean = re.sub(r"^(?:(?:la aplicacion|el programa|la app|la web|la pagina web|la pagina|el sitio)"
                       r"(?: de)? |el |la )", "", target)
        offset = len(target.split()) - len(clean.split())
        original = " ".join(raw(match, "x").split()[offset:])

        apps = find_by_alias(clean, self.config.get("aplicaciones", {}))
        webs = find_by_alias(clean, self.config.get("webs", {}))
        if len(apps) + len(webs) > 1:
            return Intent("clarify", f"«{original}» coincide con varios elementos configurados. "
                                     "Usa un nombre más concreto.", pending="abre")
        if apps:
            return Intent("open_app", apps[0])
        if webs:
            return Intent("open_web", self.config["webs"][webs[0]]["url"])
        url = extract_url(original)
        if url:
            return Intent("open_web", url)
        macros = find_by_alias(clean, self.config.get("macros", {}))
        if len(macros) == 1:
            return Intent("run_macro", macros[0])
        if not explicit:
            return None
        if " y " in f" {clean} ":
            return Intent("clarify", "Dime una sola orden cada vez, o crea una macro para encadenar pasos.")
        return Intent("clarify", f"No tengo «{original}» configurado. Añade la aplicación o la web en "
                                 "Configuración, o dime su dirección (por ejemplo, ejemplo.com).")
