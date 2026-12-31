import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nova import diagnostico
from nova.agent import Agent
from nova.chats import Chats
from nova.events import EventBus
from nova.history import History

from tests.helpers import FakeActions, FakeOllama, temp_config


class ChatsTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.folder, ignore_errors=True))
        self.chats = Chats(self.folder / "chats.json")

    def test_there_is_always_a_current_chat(self):
        self.assertEqual(self.chats.current(), "principal")
        self.assertEqual(self.chats.list()[0]["titulo"], "Chat principal")

    def test_new_chat_becomes_current_and_keeps_the_others(self):
        first = self.chats.current()
        new = self.chats.create()
        self.assertEqual(self.chats.current(), new["id"])
        self.assertEqual({c["id"] for c in self.chats.list()}, {first, new["id"]})

    def test_a_chat_takes_the_first_thing_said_in_it(self):
        new = self.chats.create()["id"]
        self.chats.name(new, "  crea una carpeta   cocina en el escritorio y dentro un script de Python con mucho más texto")
        self.assertEqual(self.chats.title(new), "crea una carpeta cocina en el escritorio")  # 40 caracteres
        self.chats.name(new, "otra cosa")  # ya tiene nombre: no cambia
        self.assertTrue(self.chats.title(new).startswith("crea una carpeta"))

    def test_switching_to_an_unknown_chat_fails(self):
        self.assertFalse(self.chats.switch("no-existe"))
        self.assertEqual(self.chats.current(), "principal")

    def test_a_damaged_file_gives_the_default_chat(self):
        self.chats.path.write_text("{no es json", encoding="utf-8")
        self.assertEqual(self.chats.current(), "principal")
        self.assertEqual(len(self.chats.list()), 1)

    def test_choice_survives_a_restart(self):
        new = self.chats.create()["id"]
        self.assertEqual(Chats(self.folder / "chats.json").current(), new)
        self.assertEqual(json.loads((self.folder / "chats.json").read_text(encoding="utf-8"))["actual"], new)


class HistoryChatTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.folder, ignore_errors=True))
        self.history = History(self.folder / "h.jsonl")
        self.history.add("qué hora es", "Son las 18:00.", "ok", "texto", chat="a", via="orden directa")
        self.history.add("abre YouTube", "Abierto.", "ok", "voz", chat="b", via="IA")
        self.history.add("borra algo", "No se pudo.", "error", "texto", chat="a", via="IA")

    def test_each_entry_remembers_its_chat_and_how_it_was_done(self):
        entries = self.history.entries()
        self.assertEqual((entries[0]["chat"], entries[0]["via"]), ("a", "IA"))
        self.assertEqual((entries[2]["chat"], entries[2]["via"]), ("a", "orden directa"))

    def test_search_by_text_chat_and_errors(self):
        self.assertEqual([e["comando"] for e in self.history.search("YOUTUBE")], ["abre YouTube"])
        self.assertEqual({e["comando"] for e in self.history.search(chat="a")}, {"qué hora es", "borra algo"})
        self.assertEqual([e["comando"] for e in self.history.search(only_errors=True)], ["borra algo"])
        self.assertEqual(self.history.search("nada de esto"), [])

    def test_old_entries_without_chat_belong_to_the_main_chat(self):
        with self.history.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"fecha": "2026-01-01 10:00:00", "origen": "texto", "comando": "vieja",
                                     "resultado": "ok", "estado": "ok"}) + "\n")
        self.assertEqual([e["comando"] for e in self.history.search(chat="principal")], ["vieja"])


class AgentRestoreTests(unittest.TestCase):
    def test_restoring_a_chat_keeps_the_last_ia_answers_only(self):
        agent = Agent(None)
        entries = [
            {"comando": "tercera", "resultado": "R3", "estado": "ok", "via": "IA"},
            {"comando": "orden", "resultado": "R2", "estado": "ok", "via": "orden directa"},
            {"comando": "segunda", "resultado": "R2b", "estado": "ok", "via": "IA"},
            {"comando": "fallida", "resultado": "x", "estado": "error", "via": "IA"},
            {"comando": "primera", "resultado": "R1", "estado": "ok", "via": "IA"},
            {"comando": "cuarta", "resultado": "R4", "estado": "ok", "via": "IA"},
        ]
        agent.restore(entries)
        contents = [m["content"] for turn in agent.history for m in turn]
        self.assertEqual(contents, ["primera", "R1", "segunda", "R2b", "tercera", "R3"][-6:])
        self.assertLessEqual(len(agent.history), 3)


class ChatActionsTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeOllama()
        self.addCleanup(self.fake.close)
        config = temp_config(self, ollama={"url": self.fake.url, "ordenes_rapidas": True})
        from nova.assistant import Assistant
        self.assistant = Assistant(config, EventBus(), History(config.path.parent / "h.jsonl"),
                                   FakeActions(config), start_voice=False)
        self.addCleanup(self.assistant.shutdown)

    def test_new_chat_clears_the_ia_memory(self):
        self.assistant.agent.history = [[{"role": "user", "content": "x"}]]
        self.assistant.new_chat()
        self.assertEqual(self.assistant.agent.history, [])

    def test_cannot_switch_chats_while_nova_is_answering(self):
        other = self.assistant.new_chat()
        first = self.assistant.chats.list()[0]["id"]
        self.assistant._answering.set()
        self.assertFalse(self.assistant.open_chat(first))
        self.assertEqual(self.assistant.chats.current(), other)
        self.assistant._answering.clear()
        self.assertTrue(self.assistant.open_chat(first))
        self.assertEqual(self.assistant.chats.current(), first)


class DiagnosticsTests(unittest.TestCase):
    def test_skipped_checks_do_not_run(self):
        ran = []

        def ok(_config):
            ran.append("ok")
            return "bien"

        def broken(_config):
            ran.append("roto")
            raise RuntimeError("falla")

        def skipped(_config):
            ran.append("micro")
            return "no debería"

        fake = (("Uno", ok), ("Dos", broken), ("Micrófono", skipped))
        with mock.patch.object(diagnostico, "CHECKS", fake):
            results = diagnostico.run_checks(None, skip=("Micrófono",))
        self.assertEqual(results, [("Uno", True, "bien"), ("Dos", False, "falla")])
        self.assertNotIn("micro", ran)


if __name__ == "__main__":
    unittest.main()
