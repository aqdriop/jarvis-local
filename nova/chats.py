"""Chats: conversaciones separadas. Cada entrada del historial dice a qué chat pertenece."""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path

from .config_manager import PROJECT_DIR

PRINCIPAL = "principal"
NUEVO, PRINCIPAL_TITULO = "Chat nuevo", "Chat principal"
TITULOS_PROVISIONALES = (NUEVO, PRINCIPAL_TITULO)


class Chats:
    def __init__(self, path: Path | str = PROJECT_DIR / "datos" / "chats.json"):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        chats = [c for c in data.get("chats", []) if isinstance(c, dict) and isinstance(c.get("id"), str)]
        if not chats:
            chats = [{"id": PRINCIPAL, "titulo": PRINCIPAL_TITULO}]
        ids = {c["id"] for c in chats}
        actual = data.get("actual")
        return {"chats": chats, "actual": actual if actual in ids else chats[0]["id"]}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def list(self) -> list[dict]:
        with self._lock:
            return [dict(c) for c in self._load()["chats"]]

    def current(self) -> str:
        with self._lock:
            return self._load()["actual"]

    def create(self) -> dict:
        with self._lock:
            data = self._load()
            chat = {"id": uuid.uuid4().hex[:10], "titulo": NUEVO}
            data["chats"].append(chat)
            data["actual"] = chat["id"]
            self._save(data)
            return dict(chat)

    def switch(self, chat_id: str) -> bool:
        with self._lock:
            data = self._load()
            if chat_id not in {c["id"] for c in data["chats"]}:
                return False
            data["actual"] = chat_id
            self._save(data)
            return True

    def name(self, chat_id: str, text: str) -> None:
        """Un chat sin nombre toma el primer texto que escribiste en él."""
        title = " ".join(str(text).split())[:40]
        if not title:
            return
        with self._lock:
            data = self._load()
            for chat in data["chats"]:
                if chat["id"] == chat_id and chat.get("titulo") in TITULOS_PROVISIONALES:
                    chat["titulo"] = title
                    self._save(data)
                    return

    def title(self, chat_id: str) -> str:
        for chat in self.list():
            if chat["id"] == chat_id:
                return chat["titulo"]
        return ""
