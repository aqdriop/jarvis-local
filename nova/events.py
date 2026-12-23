"""Comunicación hilo de trabajo → interfaz mediante una cola (nunca widgets directos)."""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass, field


@dataclass
class Event:
    name: str
    data: tuple = ()


@dataclass(eq=False)
class ConfirmRequest:
    title: str
    message: str
    accepted: bool = False
    done: threading.Event = field(default_factory=threading.Event)

    def answer(self, accepted: bool) -> None:
        if not self.done.is_set():
            self.accepted = accepted
            self.done.set()


class EventBus:
    def __init__(self):
        self.queue: queue.Queue[Event] = queue.Queue()

    def emit(self, name: str, *data) -> None:
        self.queue.put(Event(name, data))
