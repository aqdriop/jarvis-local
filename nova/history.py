"""Historial persistente en formato JSON Lines (una entrada por línea)."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from .config_manager import PROJECT_DIR

MAX_BYTES = 2_000_000
KEEP_ENTRIES = 3000


class History:
    def __init__(self, path: Path | str = PROJECT_DIR / "datos" / "historial.jsonl"):
        self.path = Path(path)
        self._lock = threading.Lock()

    def add(self, command: str, result: str, status: str = "ok", source: str = "texto",
            chat: str = "principal", via: str = "") -> dict:
        entry = {
            "fecha": datetime.now().isoformat(sep=" ", timespec="seconds"),
            "origen": source,
            "comando": command,
            "resultado": result,
            "estado": status,
            "chat": chat,
            "via": via,  # cómo se resolvió: orden directa, IA, macro, agenda…
        }
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            if self.path.stat().st_size > MAX_BYTES:
                lines = self.path.read_text(encoding="utf-8").splitlines(keepends=True)
                self.path.write_text("".join(lines[-KEEP_ENTRIES:]), encoding="utf-8")
        return entry

    def entries(self, limit: int = 300) -> list[dict]:
        """Las entradas más recientes primero. Las líneas dañadas se ignoran."""
        with self._lock:
            if not self.path.exists():
                return []
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        result: list[dict] = []
        for line in reversed(lines):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                result.append(entry)
                if len(result) >= limit:
                    break
        return result

    def search(self, text: str = "", only_errors: bool = False, chat: str = "", limit: int = 300) -> list[dict]:
        """Entradas que contienen el texto, más recientes primero. Sin texto, todas."""
        needle = " ".join(str(text).lower().split())
        found = []
        for entry in self.entries(limit=10**6):
            if only_errors and entry.get("estado") != "error":
                continue
            if chat and entry.get("chat", "principal") != chat:
                continue
            haystack = f"{entry.get('comando', '')} {entry.get('resultado', '')} {entry.get('origen', '')}".lower()
            if needle and needle not in haystack:
                continue
            found.append(entry)
            if len(found) >= limit:
                break
        return found

    def clear(self) -> None:
        with self._lock:
            self.path.unlink(missing_ok=True)
