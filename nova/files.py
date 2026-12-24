"""Carpetas y archivos: rutas, permisos, ejecución y deshacer.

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
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

PERMISSION_MODES = ("preguntar", "prohibir", "sin_preguntar")
MAX_TEXT_BYTES = 2_000_000
MAX_UNDO = 50


class FileError(RuntimeError):
    pass


class Denied(FileError):
    """El usuario o la configuración no lo permiten."""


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
ALIASES = {"escritorio": "escritorio", "desktop": "escritorio", "documentos": "documentos",
           "documents": "documentos", "mis documentos": "documentos", "descargas": "descargas",
           "downloads": "descargas", "imagenes": "imagenes", "pictures": "imagenes", "fotos": "imagenes",
           "musica": "musica", "music": "musica", "videos": "videos"}


def plain(word: str) -> str:
    decomposed = unicodedata.normalize("NFKD", word.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip()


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
        self._batch: list[dict] | None = None

    # --- Rutas ----------------------------------------------------------------
    def resolve(self, text: str) -> Path:
        """«Escritorio/cocina/a.py», una ruta completa o un nombre suelto (en el escritorio)."""
        text = str(text).strip().strip("\"'")
        if not text:
            raise FileError("Falta la ruta.")
        text = os.path.expanduser(os.path.expandvars(text))
        if sys.platform != "win32":
            text = text.replace("\\", "/")
        # «/Escritorio/x» de un modelo es el Escritorio del usuario, no una carpeta en la raíz del disco.
        first = next((p for p in re.split(r"[\\/]+", text) if p), "")
        rooted_alias = text.startswith(("/", "\\")) and not text.startswith(("//", "\\\\")) \
            and plain(first) in ALIASES
        if not rooted_alias and re.match(r"^(?:[a-zA-Z]:|/|\\)", text):
            return Path(text)
        parts = [p for p in re.split(r"[\\/]+", text) if p not in ("", ".")]
        if not parts:
            return self.known["escritorio"]
        key = ALIASES.get(plain(parts[0]))
        if key:
            return self.known[key].joinpath(*parts[1:])
        return self.known["escritorio"].joinpath(*parts)

    def search(self, name: str, limit: int = 25) -> list[Path]:
        """Archivos y carpetas cuyo nombre contiene ``name``, en las carpetas del usuario."""
        wanted, found, visited = plain(name), [], 0
        if not wanted:
            return []
        for root in self.known.values():
            for folder, folders, names in os.walk(root):
                folders[:] = [f for f in folders if not f.startswith(".") and f not in ("node_modules", "venv")]
                for entry in (*folders, *names):
                    visited += 1
                    if wanted in plain(entry):
                        found.append(Path(folder) / entry)
                if len(found) >= limit or visited > 40_000:
                    return found[:limit]
        return found[:limit]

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
    def plan(self, kind: str, path: str, target: str = "", text: str = "") -> Step:
        """Comprueba la operación y la convierte en un paso ejecutable."""
        source = self.resolve(path)
        step = Step(kind, source, text=text)
        shown = quote(source)
        if kind == "mkdir":
            if source.is_file():
                raise FileError(f"Ya existe un archivo llamado {source}.")
            step.command = f"New-Item -ItemType Directory -Force -Path {shown}"
            step.summary = f"crear la carpeta {source}"
        elif kind == "write":
            if source.is_dir():
                raise FileError(f"{source} es una carpeta, no un archivo.")
            step.destructive = source.exists()
            step.command = f"Set-Content -Path {shown} -Value @'\n{text[:1200]}\n'@"
            step.summary = f"{'reemplazar el contenido de' if step.destructive else 'crear el archivo'} {source}"
        else:
            if not source.exists():
                similar = "; ".join(str(p) for p in self.search(source.name, 5))
                raise FileError(f"No existe {source}." + (f" Parecidos: {similar}" if similar else ""))
            if kind == "read":
                step.command, step.summary = f"Get-Content -Path {shown}", f"leer {source}"
            elif kind == "list":
                step.command, step.summary = f"Get-ChildItem -Path {shown}", f"ver el contenido de {source}"
            elif kind == "open":
                if source.is_file() and source.suffix.lower() in _EXECUTABLE:
                    raise Denied(f"No abro {source.name}: podría ejecutar un programa.")
                step.command, step.summary = f"Invoke-Item -Path {shown}", f"abrir {source}"
            elif kind == "delete":
                step.destructive = True
                step.command = f"Remove-Item -Recurse -Path {shown}"
                step.summary = f"eliminar {'la carpeta' if source.is_dir() else 'el archivo'} {source}"
            elif kind in ("move", "copy"):
                if not target.strip():
                    raise FileError("Falta el destino.")
                if not re.search(r"[\\/]", target) and plain(target) not in ALIASES:
                    goal = source.parent / target.strip()  # un nombre suelto es «renombrar»
                else:
                    goal = self.resolve(target)
                if goal.is_dir() and _key(goal) != _key(source):
                    goal = goal / source.name
                if goal.exists() and _key(goal) != _key(source):
                    raise FileError(f"Ya existe {goal}; no sobrescribo nada.")
                if _inside(goal, source) and _key(goal) != _key(source):
                    raise FileError("No se puede meter una carpeta dentro de sí misma.")
                check_name(goal.name)
                step.target = goal
                verb, spoken = ("Move-Item", "mover") if kind == "move" else ("Copy-Item -Recurse", "copiar")
                step.command = f"{verb} -Path {shown} -Destination {quote(goal)}"
                step.summary = f"{spoken} {source} a {goal}"
            else:
                raise FileError("Esa operación no está permitida.")

        if kind in ("mkdir", "write"):
            missing = source
            while not missing.exists() and missing != missing.parent:
                check_name(missing.name)
                missing = missing.parent
        if kind in ("read", "list", "open"):
            return step
        step.protected = self.guard(step.path, removing=kind in ("delete", "move"))
        if step.target is not None:
            step.protected = self.guard(step.target) or step.protected
        if step.protected and self.mode() == "prohibir":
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
                if path.is_dir():
                    return f"La carpeta {path} ya existía."
                missing = [p for p in (path, *path.parents) if not p.exists()]
                path.mkdir(parents=True)
                undo = [{"op": "remove", "path": str(p)} for p in missing]
                result = f"Carpeta creada: {path}"
            elif step.kind == "write":
                missing = [p for p in path.parents if not p.exists()]
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists():
                    kept = self._store(path, copy=True)
                    undo = [{"op": "restore", "path": str(path), "from": str(kept)}]
                else:
                    undo = [{"op": "discard", "path": str(path)}]
                    undo += [{"op": "remove", "path": str(p)} for p in missing]
                path.write_text(step.text, encoding="utf-8")
                result = f"Archivo guardado: {path}"
            elif step.kind == "delete":
                kept = self._store(path)
                undo = [{"op": "move", "path": str(kept), "to": str(path)}]
                result = f"Eliminado: {path} (se puede deshacer)"
            elif step.kind in ("move", "rename", "copy"):
                missing = [p for p in target.parents if not p.exists()]
                target.parent.mkdir(parents=True, exist_ok=True)
                if step.kind == "copy":
                    (shutil.copytree if path.is_dir() else shutil.copy2)(path, target)
                    undo = [{"op": "discard", "path": str(target)}]
                    result = f"Copiado en {target}"
                else:
                    shutil.move(str(path), str(target))
                    undo = [{"op": "move", "path": str(target), "to": str(path)}]
                    result = f"Ahora está en {target}"
                undo += [{"op": "remove", "path": str(p)} for p in missing]
            elif step.kind == "read":
                content = self.read(path)
                return content[:4000] + ("…" if len(content) > 4000 else "") or "(el archivo está vacío)"
            elif step.kind == "list":
                entries = sorted(path.iterdir(), key=lambda e: (not e.is_dir(), e.name.casefold()))
                names = [e.name + ("\\" if e.is_dir() else "") for e in entries[:80]]
                more = f"\n… y {len(entries) - 80} más" if len(entries) > 80 else ""
                return f"{path}:\n" + ("\n".join(names) + more if names else "(vacía)")
            elif step.kind == "open":
                os.startfile(str(path))  # type: ignore[attr-defined]
                return f"Abierto: {path}"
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

    @contextmanager
    def batch(self, summary: str):
        """Todo lo que se haga dentro se deshace de una sola vez."""
        self._batch = []
        try:
            yield
        finally:
            actions, self._batch = self._batch, None
            if actions:
                self._remember(summary, actions)

    def _remember(self, summary: str, undo: list[dict]) -> None:
        if self._batch is not None:
            self._batch[:0] = undo  # se deshace en orden inverso
            return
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
