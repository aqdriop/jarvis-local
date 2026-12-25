"""Puente de la interfaz web y lectura por frases (sin ventana)."""

import json
import unittest

from nova.assistant import Assistant, SentenceSplitter
from nova.events import EventBus
from nova.history import History
from nova.ui.api import Api

from .helpers import FakeActions, FakeOllama, temp_config, wait_until


class Host:
    def __init__(self):
        self.raised = 0

    def minimize(self):
        pass

    def attention(self):
        self.raised += 1

    def browse(self, kind):
        return None


class SentenceTests(unittest.TestCase):
    def test_sentences_come_out_as_soon_as_they_end(self):
        splitter = SentenceSplitter()
        self.assertEqual(splitter.feed("El cielo es"), [])
        self.assertEqual(splitter.feed(" azul. Por la"), ["El cielo es azul."])
        self.assertEqual(splitter.feed(" luz.\n"), ["Por la luz."])
        self.assertEqual(splitter.feed("Pi vale 3.14 más o menos"), [])
        self.assertEqual(splitter.flush(), "Pi vale 3.14 más o menos")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeOllama()
        self.addCleanup(self.fake.close)
        config = temp_config(self, ollama={"url": self.fake.url})
        self.events = EventBus()
        history = History(config.path.parent / "historial.jsonl")
        self.assistant = Assistant(config, self.events, history, FakeActions(config), start_voice=False)
        self.addCleanup(self.assistant.shutdown)
        self.host = Host()
        self.api = Api(self.assistant, self.events, self.host)
        self.seen = []

    def poll_until(self, name):
        def found():
            self.seen.extend(self.api.poll())
            return any(e["name"] == name for e in self.seen)

        self.assertTrue(wait_until(found), [e["name"] for e in self.seen])
        event = next(e for e in self.seen if e["name"] == name)
        json.dumps(self.seen)  # todo lo que va a la página debe ser serializable
        return event["data"]

    def test_command_reaches_the_page(self):
        self.api.submit("qué hora es")
        command, result, status, entry = self.poll_until("action")
        self.assertEqual((command, status), ("qué hora es", "ok"))
        self.assertEqual(entry["resultado"], result)

    def test_confirmation_from_the_page(self):
        self.api.run_macro("nota_de_prueba")
        key, title, message = self.poll_until("confirm")
        self.assertIn("Nota de prueba", title)
        self.assertEqual(self.host.raised, 1)
        self.api.answer_confirm(key, False)
        self.assertEqual(self.poll_until("macro_end")[1], "cancelado")

    def test_cancel_closes_the_dialog(self):
        self.api.run_macro("nota_de_prueba")
        key = self.poll_until("confirm")[0]
        self.api.cancel()
        self.assertEqual(self.poll_until("confirm_closed"), [key])

    def test_settings_are_limited_and_validated(self):
        self.assertFalse(self.api.save_settings({"macros": {}})["ok"])
        self.assertFalse(self.api.save_settings({"ollama": {"url": "http://example.com"}})["ok"])
        saved = self.api.save_settings({"voz": {"velocidad": 200}, "interfaz": {"intro": False}})
        self.assertTrue(saved["ok"], saved)
        self.assertEqual(saved["config"]["voz"]["velocidad"], 200)
        self.assertFalse(saved["config"]["interfaz"]["intro"])
        self.assertFalse(self.api.set_toggle("voz_tts", True)["ok"])

    def test_macro_and_app_editing(self):
        self.assertFalse(self.api.save_macro("x", "{", True)["ok"])
        bad = json.dumps({"nombre": "Mala", "pasos": [{"accion": "terminal", "texto": "del"}]})
        self.assertIn("no permitida", self.api.save_macro("x", bad, True)["error"])
        good = json.dumps({"nombre": "Foto", "pasos": [{"accion": "captura"}]})
        self.assertIn("foto", self.api.save_macro("foto", good, True)["config"]["macros"])
        self.assertTrue(self.api.delete_macro("foto")["ok"])
        self.assertTrue(self.api.save_app("Mi App", {"nombre": "Mi App", "rutas": ["a.exe"]})["ok"])
        self.assertTrue(self.api.delete_app("mi_app")["ok"])

    def test_recording_is_saved_with_a_unique_name(self):
        self.api._recorded([{"accion": "captura"}], "atajo")
        steps, reason = self.poll_until("recorded")
        self.assertEqual((steps, reason), (["Tomar una captura"], "atajo"))
        self.assertFalse(self.api.save_recording("  ")["ok"])
        first = self.api.save_recording("Mi macro")
        self.assertEqual(first["key"], "mi_macro")
        self.assertTrue(first["config"]["macros"]["mi_macro"]["minimizar"])
        self.assertFalse(self.api.save_recording("Mi macro")["ok"])  # ya no queda nada pendiente
        self.api._recorded([{"accion": "captura"}], "boton")
        self.assertEqual(self.api.save_recording("Mi macro")["key"], "mi_macro_2")

    def test_only_intended_methods_are_public(self):
        public = {name for name in vars(self.api) if not name.startswith("_")}
        self.assertEqual(public, set())


if __name__ == "__main__":
    unittest.main()
