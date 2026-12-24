import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from nova import hotkey
from nova.agenda import Agenda, AgendaError, parse_when


class AgendaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "agenda.json"
        self.reminded, self.ran = [], []
        self.agenda = Agenda(self.path, self.reminded.append, self.ran.append)

    def test_when(self):
        now = datetime(2026, 3, 1, 10, 0)
        self.assertEqual(parse_when(20, now=now), datetime(2026, 3, 1, 10, 20))
        self.assertEqual(parse_when(clock="17:30", now=now), datetime(2026, 3, 1, 17, 30))
        self.assertEqual(parse_when(clock="9", now=now), datetime(2026, 3, 2, 9, 0))
        self.assertEqual(parse_when(clock="9:00", day="mañana", now=now), datetime(2026, 3, 2, 9, 0))
        for bad in ({"minutes": -1}, {"clock": "25:00"}, {}, {"clock": "9:00", "day": "hoy"}):
            with self.assertRaises(AgendaError, msg=bad):
                parse_when(now=now, **bad)

    def test_reminders_fire_once_or_repeat_and_survive_restarts(self):
        now = datetime.now()
        self.agenda.add_reminder("pizza", now + timedelta(minutes=1))
        self.agenda.add_reminder("agua", now + timedelta(minutes=1), "diario")
        reloaded = Agenda(self.path, self.reminded.append, self.ran.append)
        reloaded.tick(now)
        self.assertEqual(self.reminded, [])
        reloaded.tick(now + timedelta(hours=1))
        self.assertEqual([r["texto"] for r in self.reminded], ["pizza", "agua"])
        self.assertTrue(self.reminded[0]["tarde"])
        left = reloaded.snapshot()["recordatorios"]
        self.assertEqual([r["texto"] for r in left], ["agua"])
        self.assertGreater(datetime.fromisoformat(left[0]["cuando"]), now + timedelta(hours=23))
        self.assertEqual(reloaded.remove_reminder("agu"), "agua")

    def test_routines_run_once_a_day_at_their_time(self):
        later = (datetime.now() + timedelta(hours=1)).replace(second=0, microsecond=0)
        self.agenda.save_routine("Estudio", "abre youtube", f"{later:%H:%M}")
        if later.date() != datetime.now().date():
            self.skipTest("cerca de medianoche")
        self.agenda.tick(later - timedelta(minutes=1))
        self.agenda.tick(later + timedelta(minutes=1))
        self.agenda.tick(later + timedelta(minutes=2))
        self.assertEqual(len(self.ran), 1)
        self.agenda.tick(later + timedelta(days=1, hours=2))  # demasiado tarde: no se lanza
        self.assertEqual(len(self.ran), 1)
        self.agenda.remove_routine("estudio")
        self.assertEqual(self.agenda.snapshot()["rutinas"], [])

    def test_damaged_file(self):
        self.path.write_text("{", encoding="utf-8")
        self.assertEqual(Agenda(self.path, print, print).snapshot(), {"recordatorios": [], "rutinas": []})

    def test_hotkey_text(self):
        self.assertEqual(hotkey.parse("Ctrl+Alt+N"), (3, ord("N")))
        for bad in ("n", "shift+n", "ctrl+", "ctrl+alt+n+m"):
            with self.assertRaises(ValueError, msg=bad):
                hotkey.parse(bad)
