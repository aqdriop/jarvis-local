"""Recordatorios, temporizadores y rutinas. Se guardan en ``datos/agenda.json``."""

from __future__ import annotations

import copy
import json
import logging
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from .rules import normalize

CATCH_UP = timedelta(minutes=10)  # una rutina programada no se lanza horas tarde
REPEATS = ("", "diario", "semanal")


class AgendaError(ValueError):
    pass


def parse_clock(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"\s*(\d{1,2})(?:[:.h](\d{2}))?\s*", text)
    if not match or int(match[1]) > 23 or int(match[2] or 0) > 59:
        raise AgendaError(f"No entiendo la hora «{text}». Usa HH:MM, por ejemplo 17:30.")
    return int(match[1]), int(match[2] or 0)


def parse_when(minutes: object = None, clock: str = "", day: str = "", now: datetime | None = None) -> datetime:
    """«en 20 minutos», «a las 17:00», «mañana a las 9» o una fecha AAAA-MM-DD."""
    now = now or datetime.now()
    if minutes not in (None, "", 0, "0"):
        try:
            amount = float(str(minutes).replace(",", "."))
        except ValueError:
            raise AgendaError(f"«{minutes}» no es un número de minutos.") from None
        if not 0 < amount <= 60 * 24 * 366:
            raise AgendaError("Los minutos tienen que ser un número positivo de menos de un año.")
        return now + timedelta(minutes=amount)
    if not clock:
        raise AgendaError("Falta cuándo: indica los minutos o la hora.")
    hour, minute = parse_clock(clock)
    wanted = normalize(day)
    date = now.date()
    if wanted == "manana":
        date += timedelta(days=1)
    elif wanted not in ("", "hoy"):
        try:
            date = datetime.strptime(day.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise AgendaError(f"No entiendo el día «{day}». Usa hoy, mañana o AAAA-MM-DD.") from None
    when = datetime(date.year, date.month, date.day, hour, minute)
    if when <= now:
        if wanted:
            raise AgendaError("Esa hora ya ha pasado.")
        when += timedelta(days=1)
    return when


class Agenda:
    def __init__(self, path: Path, on_reminder: Callable[[dict], None], on_routine: Callable[[dict], None],
                 on_change: Callable[[], None] = lambda: None):
        self.path = path
        self.on_reminder = on_reminder
        self.on_routine = on_routine
        self.on_change = on_change
        self._lock = threading.RLock()
        self._closing = threading.Event()
        self._thread: threading.Thread | None = None
        self._data = {"recordatorios": [], "rutinas": []}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self._data["recordatorios"] = [r for r in data["recordatorios"] if datetime.fromisoformat(r["cuando"])]
            self._data["rutinas"] = [r for r in data["rutinas"] if r["nombre"] and r["instrucciones"]]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            logging.exception("La agenda está dañada; se guarda una copia y se empieza de cero")
            try:
                path.replace(path.with_suffix(".dañada"))
            except OSError:
                pass

    def snapshot(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._data)

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.path)
        self.on_change()

    # --- Recordatorios -------------------------------------------------------
    def add_reminder(self, text: str, when: datetime, repeat: str = "") -> dict:
        text = " ".join(str(text).split())[:200]
        if not text:
            raise AgendaError("Falta qué recordar.")
        if repeat not in REPEATS:
            raise AgendaError("Solo se puede repetir «diario» o «semanal».")
        with self._lock:
            number = max((r["id"] for r in self._data["recordatorios"]), default=0) + 1
            item = {"id": number, "texto": text, "cuando": when.isoformat(timespec="seconds"), "repetir": repeat}
            self._data["recordatorios"].append(item)
            self._data["recordatorios"].sort(key=lambda r: r["cuando"])
            self._save()
        return item

    def remove_reminder(self, which: object) -> str:
        """Por número o por parte del texto."""
        with self._lock:
            items = self._data["recordatorios"]
            wanted = normalize(str(which))
            found = [r for r in items if str(r["id"]) == str(which).strip()] \
                or [r for r in items if wanted and wanted in normalize(r["texto"])]
            if len(found) != 1:
                raise AgendaError("No encuentro ese recordatorio." if not found
                                  else "Hay varios parecidos; dime cuál.")
            items.remove(found[0])
            self._save()
            return found[0]["texto"]

    # --- Rutinas -------------------------------------------------------------
    def find_routine(self, name: str) -> dict | None:
        with self._lock:
            return next((r for r in self._data["rutinas"] if normalize(r["nombre"]) == normalize(name)), None)

    def save_routine(self, name: str, instructions: str, clock: str = "") -> dict:
        name = " ".join(str(name).split())[:60]
        instructions = str(instructions).strip()[:1000]
        if not name or not instructions:
            raise AgendaError("La rutina necesita un nombre y lo que hay que hacer.")
        if clock.strip():
            clock = "{:02d}:{:02d}".format(*parse_clock(clock))
        item = {"nombre": name, "instrucciones": instructions, "hora": clock.strip(), "ultima": ""}
        with self._lock:
            old = self.find_routine(name)
            if old:
                self._data["rutinas"].remove(old)
            # Si su hora de hoy acaba de pasar, no se lanza nada más guardarla.
            if item["hora"] and datetime.now().time() >= datetime.strptime(item["hora"], "%H:%M").time():
                item["ultima"] = datetime.now().date().isoformat()
            self._data["rutinas"].append(item)
            self._save()
        return item

    def remove_routine(self, name: str) -> None:
        with self._lock:
            found = self.find_routine(name)
            if not found:
                raise AgendaError(f"No hay ninguna rutina «{name}».")
            self._data["rutinas"].remove(found)
            self._save()

    # --- Reloj ----------------------------------------------------------------
    def tick(self, now: datetime | None = None) -> None:
        now = now or datetime.now()
        reminders, routines = [], []
        with self._lock:
            for item in list(self._data["recordatorios"]):
                when = datetime.fromisoformat(item["cuando"])
                if when > now:
                    continue
                reminders.append({**item, "tarde": now - when > timedelta(minutes=2)})
                if item["repetir"]:
                    step = timedelta(days=1 if item["repetir"] == "diario" else 7)
                    while when <= now:
                        when += step
                    item["cuando"] = when.isoformat(timespec="seconds")
                else:
                    self._data["recordatorios"].remove(item)
            for item in self._data["rutinas"]:
                if not item["hora"] or item.get("ultima") == now.date().isoformat():
                    continue
                hour, minute = parse_clock(item["hora"])
                due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if due <= now < due + CATCH_UP:
                    item["ultima"] = now.date().isoformat()
                    routines.append(dict(item))
            if reminders or routines:
                self._save()
        for item in reminders:
            self.on_reminder(item)
        for item in routines:
            self.on_routine(item)

    def start(self) -> None:
        def run() -> None:
            while not self._closing.wait(1):
                try:
                    self.tick()
                except Exception:  # un fallo no debe parar el reloj
                    logging.exception("Error en la agenda")

        self._thread = threading.Thread(target=run, daemon=True, name="agenda")
        self._thread.start()

    def close(self) -> None:
        self._closing.set()
        if self._thread:
            self._thread.join(timeout=2)
