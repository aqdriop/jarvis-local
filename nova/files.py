"""Carpetas y archivos: órdenes en español, permisos, ejecución y deshacer.

Nada de esto pasa por una consola: se hace con Python y en la «Terminal» de Nova
se muestra el comando de PowerShell equivalente.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import threading
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path

PERMISSION_MODES = ("preguntar", "prohibir", "sin_preguntar")
MAX_TEXT_BYTES = 2_000_000
MAX_UNDO = 50


class FileError(RuntimeError):
    pass


class Denied(FileError):
    """El usuario o la configuración no lo permiten."""


@dataclass(frozen=True)
class Op:
    kind: str  # mkdir, mkfile, write, append, replace, read, list, open, delete, move, copy, rename, edit, undo
    name: str = ""
    where: str = ""
    dest: str = ""
    text: str = ""
    old: str = ""
    folder: bool | None = None


# --- Órdenes en español -------------------------------------------------------

def plain(word: str) -> str:
    decomposed = unicodedata.normalize("NFKD", word.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip("¿¡?!.,;:«»\"'()…")


_QUOTED = re.compile(r"«([^»]*)»|\"([^\"]*)\"|“([^”]*)”|(?<!\w)'([^']*)'(?!\w)|(\S+)")
_PREFIX = re.compile(r"^(?:(?:oye|hey|ok|hola|nova|por favor|porfa|puedes|podrias|puede|quiero que|quiero|"
                     r"necesito que|necesito|me) )+")
_SUFFIX = re.compile(r"(?: (?:por favor|porfa|gracias))+$")

_MAKE = r"(?:crea|crear|creame|crees|haz|hacer|hazme|genera|nueva|nuevo)"
_ART = r"(?:(?:la|el|una|un) )?"
_FOLDER = r"(?:carpeta|directorio)"
_FILE = r"(?:archivo|fichero|documento)"
_KIND = rf"{_ART}(?P<k>{_FOLDER}|{_FILE})(?: de texto)?"
_NAMED = r"(?: (?:nueva|nuevo))?(?: (?:llamad[ao]|que se llame|con (?:el )?nombre(?: de)?|de nombre))?"
_IN = r"(?:en|dentro de)"
_CONTENT = r"(?: (?:con (?:el )?(?:texto|contenido)|que (?:diga|ponga)) (?P<t>.+))?"
_DELETE = r"(?:elimina|eliminar|eliminame|borra|borrar|borrame|suprime)"
_REVERSED = r"(?: (?:al|del) reves)"


def parse(text: str) -> list[Op] | None:
    """Lista de operaciones si ``text`` es una orden de archivos; si no, ``None``."""
    tokens = []  # (forma normalizada, original, entre comillas)
    for match in _QUOTED.finditer(text.strip()):
        if match[5] is not None:
            tokens.append((plain(match[5]), match[5], False))
        else:
            quoted = next(g for g in match.groups()[:4] if g is not None)
            tokens.append((f"q{len(tokens)}q", quoted, True))
    tokens = [t for t in tokens if t[0]]
    norm = " ".join(t[0] for t in tokens)
    start = 0
    polite = _PREFIX.match(norm)
    if polite:
        start = polite.end()
    command = _SUFFIX.sub("", norm[start:])
    skipped = len(norm[:start].split())

    def raw(match: re.Match, group: str, content: bool = False) -> str:
        value = match.groupdict().get(group)
        if not value:
            return ""
        first = skipped + len(command[: match.start(group)].split())
        words = [o if quoted else (o if content else o.strip("¿¡?!,;:«»\"'()…").rstrip("."))
                 for _, o, quoted in tokens[first: first + len(value.split())]]
        return " ".join(words).strip()

    def full(pattern: str) -> re.Match | None:
        return re.fullmatch(pattern, command)

    def is_folder(match: re.Match) -> bool:
        return match["k"] in ("carpeta", "directorio")

    if full(r"(?:deshaz|deshacer|deshazlo|desaz)(?: (?:eso|lo ultimo|lo que (?:has hecho|hiciste)|el ultimo cambio))?"):
        return [Op("undo")]

    # Crear: «crea una carpeta X en Y», «en Y crea la carpeta X», «… al revés», «… y dentro otra Z».
    before = full(rf"{_IN} (?P<w>.+?) {_MAKE} {_KIND}{_NAMED} (?P<n>.+?){_CONTENT}")
    after = before or full(rf"{_MAKE} {_KIND}{_NAMED} (?P<n>.+?)(?: {_IN} (?P<w>.+?))?{_CONTENT}")
    if after:
        name, where, content = raw(after, "n"), raw(after, "w"), raw(after, "t", content=True)
        reverse = re.compile(rf"{_REVERSED}$", re.I)
        flipped = False
        for label in ("name", "where"):
            value = {"name": name, "where": where}[label]
            if re.search(r"(?: (?:al|del) rev[eé]s)$", value, re.I):
                flipped = True
                value = reverse.sub("", plain_tail(value))
                name, where = (value, where) if label == "name" else (name, value)
        inner = re.fullmatch(rf"(.+?) y (?:dentro|en ella)(?: de (?:ella|esa))?(?: (?:crea|pon|haz))?"
                             rf"(?: (?:otra|una|un))?(?: {_FOLDER})?(?: (?:llamada|que se llame))? (.+)", name, re.I)
        if flipped:
            name = name[::-1]
        if inner and is_folder(after):
            first, second = inner[1], inner[2]
            return [Op("mkdir", first, where), Op("mkdir", second, f"{where}\x00{first}" if where else first)]
        if not is_folder(after):
            return [Op("mkfile", name, where, text=content)]
        if content:
            return None
        return [Op("mkdir", name, where)]

    match = full(rf"{_DELETE} {_KIND}{_NAMED} (?P<n>.+?)(?: (?:de|que esta en|{_IN}) (?P<w>.+))?")
    if match:
        return [Op("delete", raw(match, "n"), raw(match, "w"), folder=is_folder(match))]

    match = full(rf"(?:renombra|renombrar|cambia(?:le)? (?:el )?nombre (?:a|de)) {_KIND} (?P<n>.+?)"
                 rf"(?: (?:de|{_IN}) (?P<w>.+?))? (?:a|por|como) (?P<d>.+)")
    if match:
        return [Op("rename", raw(match, "n"), raw(match, "w"), raw(match, "d"), folder=is_folder(match))]

    match = full(rf"(?P<v>mueve|mover|copia|copiar) {_KIND} (?P<n>.+?)(?: (?:de|desde) (?P<w>.+?))?"
                 rf" (?:a|al|hacia|{_IN}) (?P<d>.+)")
    if match:
        kind = "move" if match["v"].startswith("m") else "copy"
        return [Op(kind, raw(match, "n"), raw(match, "w"), raw(match, "d"), folder=is_folder(match))]

    match = full(rf"(?:abre|abrir|abreme) {_KIND} (?P<n>.+?)(?: (?:de|{_IN}) (?P<w>.+))?")
    if match:
        return [Op("open", raw(match, "n"), raw(match, "w"), folder=is_folder(match))]

    known = r"(?:(?:el|la|mis) )?(?:escritorio|documentos|descargas|imagenes|musica|videos)"
    match = full(rf"(?:que (?:hay|tengo)|lista(?:r|me)?|muestra(?:me)?|ensename) (?:{_IN} |(?:el )?contenido de )?"
                 rf"(?:(?:la )?carpeta (?P<n>.+?)(?: (?:de|{_IN}) (?P<w>.+))?|(?P<k>{known}))")
    if match:
        return [Op("list", raw(match, "n"), raw(match, "w") or raw(match, "k"), folder=True)]

    match = full(rf"(?:lee|leer|leeme|muestra(?:me)?) {_ART}{_FILE} (?P<n>.+?)(?: (?:de|{_IN}) (?P<w>.+))?")
    if match:
        return [Op("read", raw(match, "n"), raw(match, "w"), folder=False)]

    target = rf"(?:al|en el|dentro del) {_FILE}(?: llamado)? (?P<n>.+?)(?: (?:de|{_IN}) (?P<w>.+))?"
    match = full(rf"(?:anade|anadir|agrega|agregar) (?P<t>.+?) {target}")
    if match:
        return [Op("append", raw(match, "n"), raw(match, "w"), text=raw(match, "t", content=True), folder=False)]
    match = full(rf"(?:cambia|cambiar|reemplaza|sustituye) (?P<o>.+?) por (?P<t>.+?) {target}")
    if match:
        return [Op("replace", raw(match, "n"), raw(match, "w"), old=raw(match, "o", content=True),
                   text=raw(match, "t", content=True), folder=False)]
    match = full(rf"(?:escribe|escribir|pon) (?P<t>.+?) {target}")
    if match:
        return [Op("write", raw(match, "n"), raw(match, "w"), text=raw(match, "t", content=True), folder=False)]

    match = full(rf"(?:edita|editar|corrige|mejora|traduce|reescribe|modifica) (?:.*?)\b(?:el|mi) {_FILE}"
                 rf" (?P<n>\S+)(?: (?:de|{_IN}) (?P<w>(?:el |mis )?(?:escritorio|documentos|descargas)))?(?: .*)?")
    if match:
        return [Op("edit", raw(match, "n"), raw(match, "w"), text=text.strip(), folder=False)]
    return None


def plain_tail(value: str) -> str:
    """Quita la tilde de «revés» al final para poder recortarlo."""
    return re.sub(r"rev[eé]s$", "reves", value, flags=re.I)


# --- Carpetas del sistema -----------------------------------------------------

_KNOWN_IDS = {  # FOLDERID_* de Windows: respeta carpetas redirigidas a OneDrive
    "escritorio": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documentos": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "descargas": "374DE290-123F-4565-9164-39C4925E467B",
    "imagenes": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "musica": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}
_ENGLISH = {"escritorio": "Desktop", "documentos": "Documents", "descargas": "Downloads",
            "imagenes": "Pictures", "musica": "Music", "videos": "Videos"}
_SPOKEN = {"escritorio": "escritorio", "desktop": "escritorio", "documentos": "documentos",
           "mis documentos": "documentos", "descargas": "descargas", "imagenes": "imagenes",
           "fotos": "imagenes", "musica": "musica", "videos": "videos"}


def _windows_folder(guid: str) -> Path | None:
    import ctypes

    buffer = ctypes.c_wchar_p()
    identifier = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(identifier), 0, None, ctypes.byref(buffer)):
        return None
    try:
        return Path(buffer.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(buffer)


def known_folders() -> dict[str, Path]:
    home = Path.home()
    folders = {}
    for name, guid in _KNOWN_IDS.items():
        found = _windows_folder(guid) if sys.platform == "win32" else None
        folders[name] = found or home / _ENGLISH[name]
    return folders


def protected_folders() -> list[Path]:
    """Carpetas delicadas de Windows: se aplica el ajuste del usuario."""
    drive = os.environ.get("SystemDrive", "C:") + os.sep
    paths = [os.environ.get(v) for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432",
                                         "ProgramData", "APPDATA", "LOCALAPPDATA")]
    paths += [str(Path.home() / "AppData")]
    if sys.platform == "win32":
        paths += [drive + n for n in ("Users", "Recovery", "Boot", "System Volume Information", "$Recycle.Bin")]
    else:
        paths += ["/etc", "/usr", "/bin", "/boot", "/var"]
    return [Path(p) for p in paths if p]


def _key(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _inside(path: Path, root: Path) -> bool:
    a, b = _key(path), _key(root)
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def quote(path: object) -> str:
    return "'" + str(path).replace("'", "''") + "'"


_RESERVED = re.compile(r"^(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?$", re.I)
_EXECUTABLE = {".exe", ".bat", ".cmd", ".com", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".msi", ".scr",
               ".lnk", ".url", ".reg", ".hta", ".pif", ".cpl", ".jar", ".py", ".pyw", ".msc"}


def check_name(name: str) -> str:
    name = name.strip()
    if (not name or len(name) > 150 or name in (".", "..") or name.endswith((".", " "))
            or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name) or _RESERVED.match(name)):
        raise FileError(f"«{name}» no es un nombre válido en Windows.")
    return name


@dataclass
class Step:
    """Una operación ya resuelta a rutas concretas."""

    kind: str
    path: Path
    target: Path | None = None
    text: str = ""
    command: str = ""
    protected: bool = False
    destructive: bool = False  # borra o sobrescribe contenido
    summary: str = ""


class FileManager:
    def __init__(self, data_dir: Path, app_dir: Path, mode=lambda: "preguntar",
                 known: dict[str, Path] | None = None, protected: list[Path] | None = None,
                 home: Path | None = None):
        self.data_dir = Path(data_dir)
        self.app_dir = Path(app_dir)
        self.mode = mode
        self.home = Path(home or Path.home())
        self.known = known or known_folders()
        self.protected = protected_folders() if protected is None else protected
        self._lock = threading.Lock()

    # --- Rutas ----------------------------------------------------------------
    def _spoken_folder(self, words: str) -> Path | None:
        name = re.sub(r"^(?:(?:el|la|mi|mis|los|las) )?(?:(?:carpeta|directorio) (?:de )?)?",
                      "", " ".join(plain(w) for w in words.split()))
        key = _SPOKEN.get(name)
        return self.known[key] if key else None

    def _child(self, folder: Path, name: str, is_folder: bool | None) -> list[Path]:
        """Hijos directos que se llaman así, sin distinguir mayúsculas; el archivo puede ir sin extensión."""
        wanted = name.casefold()
        try:
            entries = list(folder.iterdir())
        except OSError:
            return []
        entries = [e for e in entries if is_folder is None or e.is_dir() == is_folder]
        exact = [e for e in entries if e.name.casefold() == wanted]
        return exact or [e for e in entries if not e.is_dir() and e.stem.casefold() == wanted]

    def folder_from(self, words: str) -> Path:
        """«documentos», «fotos dentro de documentos», «proyectos de descargas» o una ruta escrita."""
        words = words.strip()
        if not words:
            return self.known["escritorio"]
        if "\x00" in words:  # carpeta recién creada dentro de otra
            where, name = words.rsplit("\x00", 1)
            return self.folder_from(where) / check_name(name)
        if re.match(r"^(?:[a-zA-Z]:[\\/]|/|~|%)", words):
            return Path(os.path.expanduser(os.path.expandvars(words)))
        direct = self._spoken_folder(words)
        if direct:
            return direct
        parts = re.split(r"\s+(?:dentro de|en)\s+(?=\S)", words, flags=re.I)
        if len(parts) == 1:
            tail = re.fullmatch(r"(.+?)\s+de\s+((?:(?:el|mi|mis) )?\S+)", words, re.I)
            if tail and self._spoken_folder(tail[2]):
                parts = [tail[1], tail[2]]
        if len(parts) > 1:  # «a dentro de b»: primero b
            base = self.folder_from(" en ".join(parts[1:]))
        else:
            base = None
        chain = [p for p in re.split(r"[\\/]", parts[0]) if p]
        head = re.sub(r"^(?:(?:el|la|mi) )?(?:(?:carpeta|directorio) (?:(?:llamada|de nombre) )?)?", "",
                      chain[0], flags=re.I)
        if base is None:
            spoken = self._spoken_folder(head)
            if spoken:
                path = spoken
            else:
                found = [m for root in self.known.values() for m in self._child(root, head, True)]
                found = list(dict.fromkeys(found))
                if len(found) > 1:
                    listing = "; ".join(str(f) for f in found[:4])
                    raise FileError(f"Hay varias carpetas «{head}»: {listing}. Dime en cuál.")
                path = found[0] if found else self.known["escritorio"] / check_name(head)
        else:
            matches = self._child(base, head, True)
            path = matches[0] if matches else base / check_name(head)
        for part in chain[1:]:
            path = path / check_name(part)
        return path

    def find(self, name: str, where: str, is_folder: bool | None) -> Path:
        if re.match(r"^(?:[a-zA-Z]:[\\/]|/|~|%)", name):
            path = Path(os.path.expanduser(os.path.expandvars(name)))
            if not path.exists():
                raise FileError(f"No existe {path}.")
            return path
        if not where and self._spoken_folder(name) and is_folder:
            return self._spoken_folder(name)
        roots = [self.folder_from(where)] if where else list(self.known.values())
        found = list(dict.fromkeys(m for root in roots for m in self._child(root, check_name(name), is_folder)))
        kind = "la carpeta" if is_folder else "el archivo"
        if not found:
            place = f"en {roots[0]}" if where else "en el escritorio, documentos ni descargas"
            raise FileError(f"No encuentro {kind} «{name}» {place}.")
        if len(found) > 1:
            listing = "; ".join(str(f) for f in found[:4])
            raise FileError(f"Hay varias coincidencias: {listing}. Dime en qué carpeta.")
        return found[0]

    # --- Permisos ---------------------------------------------------------------
    def guard(self, path: Path, removing: bool = False) -> bool:
        """Rechaza lo que no se toca nunca y dice si la ruta es de las protegidas."""
        text = str(path)
        if text.startswith(("\\\\", "//")):
            raise Denied("No trabajo con rutas de red ni rutas especiales.")
        if not path.is_absolute():
            raise Denied("La ruta debe ser completa.")
        for part in path.parts[1:]:
            if part == ".." or part.endswith((".", " ")) or (sys.platform == "win32" and ":" in part):
                raise Denied(f"La ruta {path} no es válida.")
        real = Path(os.path.realpath(path))
        candidates = [Path(os.path.abspath(path)), real]
        for candidate in candidates:
            if _inside(candidate, self.app_dir) or _inside(candidate, self.data_dir):
                raise Denied("No modifico los archivos de la propia Nova.")
        if removing:
            essential = [self.home, self.app_dir, *self.known.values(), *self.protected]
            for candidate in candidates:
                if candidate.parent == candidate or any(_inside(root, candidate) for root in essential):
                    raise Denied(f"{candidate} es una carpeta esencial: no la borro ni la muevo, "
                                 "sea cual sea el ajuste.")
        return any(_inside(c, root) for c in candidates for root in self.protected
                   # La carpeta de usuarios es delicada salvo la propia de cada uno.
                   if not (_inside(c, self.home) and _inside(self.home, root)))

    # --- Preparar --------------------------------------------------------------
    def plan(self, op: Op) -> Step:
        kind = op.kind
        if kind in ("mkdir", "mkfile"):
            name = check_name(op.name)
            if kind == "mkfile" and not Path(name).suffix:
                name += ".txt"
            path = self.folder_from(op.where) / name
            step = Step(kind, path, text=op.text)
            if path.exists():
                raise FileError(f"Ya existe {path}.")
            step.command = (f"New-Item -ItemType Directory -Force -Path {quote(path)}" if kind == "mkdir" else
                            f"New-Item -ItemType File -Path {quote(path)}"
                            + (f" -Value {quote(op.text)}" if op.text else ""))
            step.summary = f"crear {'la carpeta' if kind == 'mkdir' else 'el archivo'} {path}"
        elif kind in ("write", "append", "replace", "read", "edit"):
            path = self.find(op.name, op.where, False)
            step = Step(kind, path, text=op.text)
            if kind == "read":
                step.command, step.summary = f"Get-Content -Path {quote(path)}", f"leer {path}"
            elif kind == "append":
                step.command = f"Add-Content -Path {quote(path)} -Value {quote(op.text)}"
                step.summary = f"añadir texto a {path}"
            else:
                step.destructive = True
                if kind == "replace":
                    content = self.read(path)
                    if op.old not in content:
                        raise FileError(f"No encuentro «{op.old}» en {path.name}.")
                    step.text = content.replace(op.old, op.text)
                    step.command = (f"(Get-Content {quote(path)} -Raw).Replace({quote(op.old)}, {quote(op.text)})"
                                    f" | Set-Content {quote(path)}")
                    step.summary = f"cambiar «{op.old}» por «{op.text}» en {path}"
                else:
                    step.command = f"Set-Content -Path {quote(path)} -Value {quote(op.text[:200])}"
                    step.summary = f"reemplazar el contenido de {path}"
        elif kind in ("list", "open"):
            if kind == "list" and not op.name:
                path = self.folder_from(op.where)
            else:
                path = self.find(op.name, op.where, op.folder)
            if kind == "open" and path.is_file() and path.suffix.lower() in _EXECUTABLE:
                raise Denied(f"No abro {path.name}: podría ejecutar un programa.")
            step = Step(kind, path)
            step.command = f"{'Get-ChildItem' if kind == 'list' else 'Invoke-Item'} -Path {quote(path)}"
            step.summary = f"{'ver el contenido de' if kind == 'list' else 'abrir'} {path}"
        elif kind == "delete":
            path = self.find(op.name, op.where, op.folder)
            step = Step(kind, path, destructive=True, command=f"Remove-Item -Recurse -Path {quote(path)}",
                        summary=f"eliminar {'la carpeta' if path.is_dir() else 'el archivo'} {path}")
        elif kind in ("move", "copy", "rename"):
            path = self.find(op.name, op.where, op.folder)
            if kind == "rename":
                name = check_name(op.dest)
                if path.is_file() and not Path(name).suffix:
                    name += path.suffix
                target = path.parent / name
                command = f"Rename-Item -Path {quote(path)} -NewName {quote(name)}"
                summary = f"renombrar {path} como {name}"
            else:
                target = self.folder_from(op.dest) / path.name
                verb, spoken = ("Move-Item", "mover") if kind == "move" else ("Copy-Item -Recurse", "copiar")
                command = f"{verb} -Path {quote(path)} -Destination {quote(target)}"
                summary = f"{spoken} {path} a {target.parent}"
            if target.exists() and _key(target) != _key(path):
                raise FileError(f"Ya existe {target}; no sobrescribo nada.")
            if _inside(target, path) and _key(target) != _key(path):
                raise FileError("No se puede meter una carpeta dentro de sí misma.")
            step = Step(kind, path, target, command=command, summary=summary)
        else:
            raise FileError("Esa operación no está permitida.")

        reading = kind in ("read", "list", "open")
        protected = False
        if not reading:
            protected = self.guard(step.path, removing=kind in ("delete", "move", "rename"))
            if step.target is not None:
                protected = self.guard(step.target) or protected
        step.protected = protected
        if protected and self.mode() == "prohibir":
            raise Denied(f"No puedo {step.summary}: has prohibido tocar carpetas protegidas "
                         "(Configuración → Archivos).")
        return step

    # --- Ejecutar ----------------------------------------------------------------
    def read(self, path: Path) -> str:
        try:
            if path.stat().st_size > MAX_TEXT_BYTES:
                raise FileError(f"{path.name} es demasiado grande (más de 2 MB).")
            data = path.read_bytes()
        except OSError as exc:
            raise FileError(f"No se pudo leer {path.name}: {exc}") from exc
        if b"\x00" in data:
            raise FileError(f"{path.name} no es un archivo de texto.")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("cp1252", errors="replace")

    def _store(self, source: Path, copy: bool = False) -> Path:
        """Guarda en la papelera propia (sirve para deshacer)."""
        slot = self.data_dir / "papelera" / uuid.uuid4().hex
        slot.mkdir(parents=True)
        kept = slot / source.name
        if copy:
            shutil.copy2(source, kept)
        else:
            shutil.move(str(source), str(kept))
        return kept

    def run(self, step: Step) -> str:
        path, target = step.path, step.target
        undo: list[dict] = []
        try:
            if step.kind == "mkdir":
                missing = [p for p in (path, *path.parents) if not p.exists()]
                path.mkdir(parents=True)
                undo = [{"op": "remove", "path": str(p)} for p in missing]
                result = f"He creado la carpeta {path}"
            elif step.kind == "mkfile":
                missing = [p for p in path.parents if not p.exists()]
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("x", encoding="utf-8") as handle:
                    handle.write(step.text)
                undo = [{"op": "remove", "path": str(p)} for p in (path, *missing)]
                result = f"He creado el archivo {path}"
            elif step.kind in ("write", "append", "replace", "edit"):
                previous = self.read(path)
                kept = self._store(path, copy=True)
                content = step.text
                if step.kind == "append":
                    content = previous + ("" if not previous or previous.endswith("\n") else "\n") + step.text + "\n"
                path.write_text(content, encoding="utf-8")
                undo = [{"op": "restore", "path": str(path), "from": str(kept)}]
                result = f"He actualizado {path}"
            elif step.kind == "delete":
                kept = self._store(path)
                undo = [{"op": "move", "path": str(kept), "to": str(path)}]
                result = f"He eliminado {path}. Di «deshaz» para recuperarlo."
            elif step.kind in ("move", "rename", "copy"):
                missing = [p for p in target.parents if not p.exists()]
                target.parent.mkdir(parents=True, exist_ok=True)
                if step.kind == "copy":
                    (shutil.copytree if path.is_dir() else shutil.copy2)(path, target)
                    undo = [{"op": "discard", "path": str(target)}]
                    result = f"He copiado {path.name} en {target.parent}"
                else:
                    shutil.move(str(path), str(target))
                    undo = [{"op": "move", "path": str(target), "to": str(path)}]
                    result = f"Ahora está en {target}"
                undo += [{"op": "remove", "path": str(p)} for p in missing]
            elif step.kind == "read":
                content = self.read(path)
                return content[:1500] + ("…" if len(content) > 1500 else "") or "El archivo está vacío."
            elif step.kind == "list":
                entries = sorted(path.iterdir(), key=lambda e: (not e.is_dir(), e.name.casefold()))
                names = [e.name + ("\\" if e.is_dir() else "") for e in entries[:40]]
                more = f"\n… y {len(entries) - 40} más" if len(entries) > 40 else ""
                return f"{path}:\n" + ("\n".join(names) + more if names else "(vacía)")
            elif step.kind == "open":
                os.startfile(str(path))  # type: ignore[attr-defined]
                return f"He abierto {path}"
            else:
                raise FileError("Esa operación no está permitida.")
        except PermissionError as exc:
            raise FileError(f"Windows no lo permite: {path} necesita permisos de administrador o está en uso. "
                            "Nova no puede saltarse esa protección.") from exc
        except (OSError, shutil.Error) as exc:
            raise FileError(f"No se pudo completar: {exc}") from exc
        self._remember(step.summary, undo)
        return result

    # --- Deshacer ------------------------------------------------------------------
    def _journal(self) -> list[dict]:
        try:
            data = json.loads((self.data_dir / "deshacer.json").read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _write_journal(self, entries: list[dict]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "deshacer.json").write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")

    def _remember(self, summary: str, undo: list[dict]) -> None:
        with self._lock:
            self._write_journal((self._journal() + [{"summary": summary, "undo": undo}])[-MAX_UNDO:])

    def last_change(self) -> str:
        entries = self._journal()
        return entries[-1]["summary"] if entries else ""

    def undo(self) -> str:
        with self._lock:
            entries = self._journal()
            if not entries:
                raise FileError("No hay ningún cambio de archivos que deshacer.")
            entry = entries[-1]
            try:
                for action in entry["undo"]:
                    path = Path(action["path"])
                    if action["op"] == "remove":  # solo lo que creó Nova y sigue vacío o es el archivo
                        if path.is_dir():
                            if any(path.iterdir()):
                                raise FileError(f"{path} ya tiene contenido; no la quito.")
                            path.rmdir()
                        elif path.exists():
                            self._store(path)
                    elif action["op"] == "discard":
                        if path.exists():
                            self._store(path)
                    elif action["op"] == "move":
                        destination = Path(action["to"])
                        if destination.exists():
                            raise FileError(f"Ya hay algo en {destination}; no lo sobrescribo.")
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(path), str(destination))
                    elif action["op"] == "restore":
                        if path.exists():
                            self._store(path)
                        shutil.copy2(action["from"], path)
            except OSError as exc:
                raise FileError(f"No se pudo deshacer: {exc}") from exc
            finally:
                self._write_journal(entries[:-1])
        return f"Deshecho: {entry['summary']}"
