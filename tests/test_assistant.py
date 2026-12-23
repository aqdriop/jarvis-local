"""Flujo completo sin voz ni ventana: reglas, IA con lista cerrada, confirmaciones e historial."""

import json
import unittest

from nova.ai_intents import looks_like_action, validate_ai_intent
from nova.assistant import Assistant
from nova.config_manager import DEFAULT_CONFIG
from nova.events import EventBus
from nova.history import History
from nova.voice import VoiceError, find_model_dir, split_wake_word
from tests.helpers import FakeActions, FakeOllama, temp_config, wait_until


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeOllama()
        self.addCleanup(self.fake.close)
        config = temp_config(self, ollama={"url": self.fake.url})
        self.actions = FakeActions(config)
        self.history = History(config.path.parent / "h.jsonl")
        self.events = EventBus()
        self.assistant = Assistant(config, self.events, self.history, self.actions, start_voice=False)
        self.addCleanup(self.assistant.shutdown)
        self.messages = []
        self.asked = []
        self.answer = True

    def say(self, text, entries=1):
        before = len(self.history.entries())

        def pump():
            while not self.events.queue.empty():
                event = self.events.queue.get()
                if event.name == "confirm":
                    self.asked.append(event.data[0].message)
                    event.data[0].answer(self.answer)
                elif event.name == "message" and event.data[0] == "nova":
                    self.messages.append(event.data[1])
            return len(self.history.entries()) >= before + entries

        self.assistant.submit(text)
        self.assertTrue(wait_until(pump), text)
        pump()
        return self.history.entries()[0]

    def test_direct_commands_never_call_the_model(self):
        self.say("abre youtube")
        self.say("sube el volumen")
        self.say("silencia")
        self.assertEqual(self.actions.calls, [("open_url", "https://www.youtube.com"), ("volume", 10, None),
                                              ("mute", True)])
        self.assertEqual(self.fake.requests, [])

    def test_clarification_is_completed_by_next_answer(self):
        self.say("abre")
        self.say("el bloc de notas")
        self.assertEqual(self.actions.calls, [("open_app", "bloc_de_notas")])

    def test_open_question_goes_to_chat(self):
        entry = self.say("¿Qué es un agujero negro?")
        self.assertEqual(entry["resultado"], "Hola desde la IA.")
        self.assertNotIn("format", self.fake.requests[0][1])

    def test_model_action_requires_confirmation(self):
        reply = json.dumps({"tipo": "accion", "accion": "abrir_app", "objetivo": "vscode", "pregunta": ""})
        self.fake.replies = [reply, reply]
        self.say("me gustaría que abrieses el editor para programar")
        self.assertEqual(self.actions.calls, [("open_app", "vscode")])
        self.answer = False
        entry = self.say("me gustaría que abrieses el editor para programar")
        self.assertEqual(entry["estado"], "cancelado")
        self.assertEqual(len(self.actions.calls), 1)
        self.assertEqual(len(self.asked), 2)

    def test_missing_model_is_explained(self):
        self.fake.models = []
        entry = self.say("¿Quién fue Averroes?")
        self.assertEqual(entry["estado"], "error")
        self.assertIn("ollama pull", entry["resultado"])

    def test_ollama_down_keeps_direct_commands(self):
        self.fake.close()
        self.assertEqual(self.say("¿Quién fue Averroes?")["estado"], "error")
        self.say("toma una captura")
        self.assertEqual(self.actions.calls, [("screenshot",)])


class AiValidationTests(unittest.TestCase):
    def check(self, data, text="x"):
        return validate_ai_intent(data, text, DEFAULT_CONFIG)

    def test_closed_list(self):
        self.assertIsNone(self.check({"tipo": "accion", "accion": "ejecutar_comando", "objetivo": "del"}))
        self.assertIsNone(self.check("no es json"))
        self.assertEqual(self.check({"tipo": "accion", "accion": "abrir_app", "objetivo": "cmd.exe"}).action,
                         "clarify")

    def test_model_cannot_invent_urls(self):
        data = {"tipo": "accion", "accion": "abrir_web", "objetivo": "malware.example"}
        self.assertEqual(self.check(data, "abre algo divertido").action, "clarify")
        self.assertEqual(self.check(data, "quiero que abras malware.example").action, "open_web")

    def test_common_small_model_mistakes(self):
        macro = {"tipo": "accion", "accion": "ejecutar_macro", "objetivo": "calculadora"}
        self.assertEqual(self.check(macro).action, "open_app")
        search = {"tipo": "accion", "accion": "buscar_youtube", "objetivo": "youtube"}
        self.assertEqual(self.check(search).action, "clarify")

    def test_model_cannot_invent_searches_or_windows(self):
        search = {"tipo": "accion", "accion": "buscar_youtube", "objetivo": "cocina"}
        self.assertEqual(self.check(search, "pon algo de youtube").action, "clarify")
        self.assertEqual(self.check(search, "quiero ver algo de cocina").action, "search_youtube")
        close = {"tipo": "accion", "accion": "cerrar_ventana", "objetivo": "explorador"}
        self.assertEqual(self.check(close, "quita eso de en medio").action, "clarify")
        self.assertEqual(self.check(close, "quiero que cierres el explorador").action, "close_window")

    def test_prefilter(self):
        self.assertFalse(looks_like_action("¿Cómo se abre un fichero en Python?"))
        self.assertTrue(looks_like_action("me gustaría que abrieses el editor"))


class VoiceHelperTests(unittest.TestCase):
    def test_wake_word(self):
        self.assertEqual(split_wake_word("oye nova abre youtube", ["nova"]), "abre youtube")
        self.assertEqual(split_wake_word("Nova", ["nova"]), "")
        self.assertIsNone(split_wake_word("abre youtube", ["nova"]))
        self.assertIsNone(split_wake_word("ayer vimos una supernova", ["nova"]))

    def test_wake_word_as_vosk_hears_it(self):
        words = ["nova", "noba", "no va"]
        for heard, command in (("no va sube el volumen", "sube el volumen"), ("no va a abre youtube", "abre youtube"),
                               ("oye no va a qué hora es", "qué hora es"), ("no va", "")):
            self.assertEqual(split_wake_word(heard, words), command, heard)
        for heard in ("no va a llover hoy", "no va a abrir youtube", "eso no va sube", "no abre youtube"):
            self.assertIsNone(split_wake_word(heard, words), heard)

    def test_model_folder(self):
        root = temp_config(self).path.parent
        with self.assertRaises(VoiceError):
            find_model_dir(str(root / "no_existe"))
        model = root / "modelo" / "interior" / "am"
        model.mkdir(parents=True)
        (model / "final.mdl").write_bytes(b"x")
        self.assertEqual(find_model_dir(str(root / "modelo")), model.parent)


if __name__ == "__main__":
    unittest.main()
