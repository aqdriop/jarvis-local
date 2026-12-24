"""Órdenes de archivos, permisos y deshacer, sobre carpetas temporales."""

import json
import tempfile
import unittest
from pathlib import Path

from nova.ai_intents import mentions_files, validate_file_plan
from nova.assistant import Assistant
from nova.events import EventBus
from nova.files import Denied, FileError, FileManager, Op, parse
from nova.history import History
from nova.rules import RuleEngine
from tests.helpers import FakeActions, FakeOllama, temp_config, wait_until


class ParseTests(unittest.TestCase):
    def one(self, text):
        operations = parse(text)
        self.assertIsNotNone(operations, text)
        self.assertEqual(len(operations), 1, text)
        return operations[0]

    def test_create_in_both_orders_and_reversed(self):
        self.assertEqual(self.one("crea una carpeta llamada Tal en documentos"), Op("mkdir", "Tal", "documentos"))
        self.assertEqual(self.one("en descargas crea la carpeta Fotos de Verano"),
                         Op("mkdir", "Fotos de Verano", "descargas"))
        self.assertEqual(self.one("crea la carpeta Tal al revés").name, "laT")
        self.assertEqual(self.one("crea una carpeta llamada Hola en descargas del revés"),
                         Op("mkdir", "aloH", "descargas"))
        first, second = parse("crea una carpeta Uno y dentro otra llamada Dos")
        self.assertEqual((first, second), (Op("mkdir", "Uno"), Op("mkdir", "Dos", "Uno")))

    def test_other_operations(self):
        self.assertEqual(self.one("crea un archivo nota.txt con el texto ¡Hola, mundo!").text, "¡Hola, mundo!")
        self.assertEqual(self.one("elimina la carpeta Viejo de descargas"),
                         Op("delete", "Viejo", "descargas", folder=True))
        self.assertEqual(self.one("renombra el archivo a.txt a b.txt"),
                         Op("rename", "a.txt", "", "b.txt", folder=False))
        self.assertEqual(self.one("mueve el archivo a.txt de descargas a documentos"),
                         Op("move", "a.txt", "descargas", "documentos", folder=False))
        self.assertEqual(self.one("añade «pan, leche» al archivo compra").text, "pan, leche")
        self.assertEqual(self.one("cambia leche por pan en el archivo compra").old, "leche")
        self.assertEqual(self.one("qué hay en documentos"), Op("list", where="documentos", folder=True))
        self.assertEqual(self.one("deshaz").kind, "undo")

    def test_rules_keep_other_commands(self):
        engine = RuleEngine({"voz": {"palabra_clave": "nova"}, "aplicaciones": {}, "macros": {}, "webs": {}})
        self.assertEqual(engine.parse("nova, crea la carpeta X").ops, (Op("mkdir", "X"),))
        self.assertEqual(engine.parse("sube el volumen").action, "volume_up")
        self.assertEqual(engine.parse("no borres la carpeta X").action, "clarify")
        for text in ("abre youtube", "haz una captura", "¿cómo creo una carpeta?"):
            self.assertIsNone(parse(text), text)


class Folders(unittest.TestCase):
    """Un usuario de mentira en una carpeta temporal."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.home = root / "yo"
        self.known = {n: self.home / n for n in ("escritorio", "documentos", "descargas")}
        for folder in self.known.values():
            folder.mkdir(parents=True)
        self.system = root / "Windows"
        self.system.mkdir()
        self.app = root / "nova"
        self.app.mkdir()
        self.mode = "preguntar"
        self.manager = FileManager(self.app / "datos", self.app, lambda: self.mode, self.known,
                                   [self.system], self.home)

    def do(self, text):
        return [self.manager.run(self.manager.plan(op)) for op in parse(text)]


class ManagerTests(Folders):
    def test_full_cycle_with_undo(self):
        docs = self.known["documentos"]
        self.do("crea una carpeta Viajes en documentos")
        self.do("crea un archivo lista en Viajes con el texto pan")
        note = docs / "Viajes" / "lista.txt"
        self.do("añade leche al archivo lista en Viajes")
        self.assertEqual(note.read_text(encoding="utf-8"), "pan\nleche\n")
        self.do("cambia pan por agua en el archivo lista de Viajes")
        self.manager.undo()
        self.assertEqual(note.read_text(encoding="utf-8"), "pan\nleche\n")
        self.do("elimina la carpeta viajes de documentos")
        self.assertFalse((docs / "Viajes").exists())
        self.manager.undo()
        self.assertEqual(note.read_text(encoding="utf-8"), "pan\nleche\n")
        self.do("mueve la carpeta Viajes a descargas")
        self.assertTrue((self.known["descargas"] / "Viajes" / "lista.txt").exists())
        self.manager.undo()
        self.assertTrue(note.exists())
        self.assertIn("lista.txt", self.do("qué hay en la carpeta Viajes")[0])

    def test_nested_new_folders(self):
        self.do("crea una carpeta Uno y dentro otra llamada Dos")
        self.assertTrue((self.known["escritorio"] / "Uno" / "Dos").is_dir())
        self.do("crea la carpeta C en B dentro de documentos")
        self.assertTrue((self.known["documentos"] / "B" / "C").is_dir())

    def test_nothing_is_overwritten_and_names_are_checked(self):
        self.do("crea la carpeta A")
        for text in ("crea la carpeta A", "crea la carpeta CON", "crea la carpeta a<b", "elimina la carpeta nada"):
            with self.assertRaises(FileError, msg=text):
                self.do(text)

    def test_protected_essential_and_own_folders(self):
        op = Op("mkdir", "X", str(self.system))
        self.assertTrue(self.manager.plan(op).protected)
        self.mode = "prohibir"
        with self.assertRaises(Denied):
            self.manager.plan(op)
        self.mode = "sin_preguntar"
        for target in (str(self.system), str(self.known["documentos"]), str(self.home), str(self.app)):
            with self.assertRaises(Denied, msg=target):
                self.manager.plan(Op("delete", target))
        with self.assertRaises(Denied):
            self.manager.plan(Op("mkdir", "X", str(self.app)))
        with self.assertRaises(FileError):
            self.manager.plan(Op("mkdir", "X", str(self.known["documentos"] / ".." / ".." / "Windows")))

    def test_link_to_protected_folder_counts_as_protected(self):
        try:
            (self.known["escritorio"] / "atajo").symlink_to(self.system, target_is_directory=True)
        except OSError:
            self.skipTest("sin permiso para crear enlaces")
        self.assertTrue(self.manager.plan(Op("mkdir", "X", "atajo")).protected)

    def test_programs_are_not_opened(self):
        (self.known["escritorio"] / "virus.bat").write_text("x")
        with self.assertRaises(Denied):
            self.do("abre el archivo virus.bat")


class AssistantFileTests(Folders):
    """Confirmaciones según carpeta y ajuste."""

    def setUp(self):
        super().setUp()
        self.fake = FakeOllama()
        self.addCleanup(self.fake.close)
        config = temp_config(self, ollama={"url": self.fake.url})
        self.events = EventBus()
        history = History(config.path.parent / "h.jsonl")
        self.assistant = Assistant(config, self.events, history, FakeActions(config), start_voice=False,
                                   file_manager=self.manager)
        self.addCleanup(self.assistant.shutdown)
        self.asked, self.answer, self.shown = [], False, []

    def say(self, text):
        before = len(self.assistant.history.entries())

        def pump():
            while not self.events.queue.empty():
                event = self.events.queue.get()
                if event.name == "confirm":
                    self.asked.append(event.data[0].message)
                    event.data[0].answer(self.answer)
                elif event.name == "terminal":
                    self.shown.append(event.data[0])
            return len(self.assistant.history.entries()) > before

        self.assistant.submit(text)
        self.assertTrue(wait_until(pump), text)
        pump()
        return self.assistant.history.entries()[0]

    def test_permissions(self):
        self.say("crea la carpeta Libre")
        self.assertEqual(self.asked, [])
        self.assertIn("New-Item", self.shown[0])
        self.assertEqual(self.say("elimina la carpeta Libre")["estado"], "cancelado")
        self.assertTrue((self.known["escritorio"] / "Libre").exists())
        self.assertEqual(self.say(f"crea la carpeta X en {self.system}")["estado"], "cancelado")
        self.assertFalse((self.system / "X").exists())
        self.mode = "sin_preguntar"
        asked = len(self.asked)
        self.say(f"crea la carpeta X en {self.system}")
        self.assertTrue((self.system / "X").exists())
        self.assertEqual(len(self.asked), asked)

    def test_free_wording_goes_through_the_model_and_asks(self):
        step = {"accion": "crear_carpeta", "es_carpeta": True, "nombre": "Recetas", "lugar": "documentos",
                "destino": "", "texto": ""}
        self.fake.replies = [json.dumps({"pasos": [step]})]
        self.answer = True
        self.say("oye, me vendría bien tener en documentos una carpeta Recetas, créamela")
        self.assertTrue((self.known["documentos"] / "Recetas").is_dir())
        self.assertEqual(len(self.asked), 1)

    def test_model_cannot_invent_names(self):
        step = {"accion": "eliminar", "es_carpeta": True, "nombre": "Fotos", "lugar": "", "destino": "", "texto": ""}
        self.assertEqual(validate_file_plan({"pasos": [step]}, "borra esa carpeta vieja"), [])
        self.assertTrue(mentions_files("quiero que borres esa carpeta vieja"))
        self.assertFalse(mentions_files("¿cómo se borra una carpeta?"))

    def test_model_extra_fields_and_links_are_tolerated(self):
        step = {"accion": "crear_carpeta", "es_carpeta": True, "nombre": "Juegos",
                "lugar": "Juegos dentro de descargas", "destino": "inventado", "texto": "inventado"}
        operation, = validate_file_plan({"pasos": [step]}, "pon en descargas una carpeta Juegos")
        self.assertEqual((operation.dest, operation.text), ("", ""))

    def test_ai_edit_shows_new_text_first(self):
        note = self.known["escritorio"] / "carta.txt"
        note.write_text("ola", encoding="utf-8")
        self.fake.replies = ["Hola."]
        self.answer = True
        self.say("corrige el archivo carta")
        self.assertIn("Hola.", self.asked[0])
        self.assertEqual(note.read_text(encoding="utf-8"), "Hola.\n")


if __name__ == "__main__":
    unittest.main()
