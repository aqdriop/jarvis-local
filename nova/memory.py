"""Lo que el usuario pide recordar. Se guarda en ``datos/memoria.json`` y la IA lo tiene siempre presente."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from .rules import normalize

MAX_FACTS = 60
MAX_LENGTH = 300


class MemoryError_(ValueError):
    """No se puede guardar o encontrar ese recuerdo."""


class Memory:
    def __init__(self, path: Path, on_change=lambda: None):
        self.path = path
        self.on_change = on_change
        self._lock = threading.Lock()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self._facts = [str(f) for f in data if str(f).strip()][:MAX_FACTS]
        except (OSError, ValueError, TypeError):
            self._facts = []

    def facts(self) -> list[str]:
        with self._lock:
            return list(self._facts)

    def _save(self, facts: list[str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)
        self._facts = facts

    def add(self, fact: str) -> str:
        fact = " ".join(str(fact).split())[:MAX_LENGTH]
        if not fact:
            raise MemoryError_("No me has dicho qué recordar.")
        with self._lock:
            if normalize(fact) not in map(normalize, self._facts):
                if len(self._facts) >= MAX_FACTS:
                    raise MemoryError_("Ya recuerdo demasiadas cosas: borra alguna en Configuración → Memoria.")
                self._save([*self._facts, fact])
        self.on_change()
        return fact

    def remove(self, which: str) -> str:
        """Por el texto o una parte de él; si encajan varios, no se borra ninguno."""
        wanted = normalize(str(which))
        with self._lock:
            found = [f for f in self._facts if normalize(f) == wanted] or \
                    [f for f in self._facts if wanted and wanted in normalize(f)]
            if len(found) != 1:
                raise MemoryError_("Hay varios recuerdos así; dime cuál con más detalle." if found
                                   else "No recuerdo nada parecido.")
            self._save([f for f in self._facts if f != found[0]])
        self.on_change()
        return found[0]
