import copy
import threading
import unittest

from nova.config_manager import DEFAULT_CONFIG
from nova.macro_engine import (MacroCancelled, MacroError, MacroRunner, is_critical_step, needs_start_confirmation,
                               validate_macro)
from nova.win32 import Window
from tests.helpers import FakeActions, temp_config


class FakeDriver:
    def __init__(self):
        self.events = []
        self.window = Window(1, "Sin título: Bloc de notas", "Notepad.exe", 4242)
        self.active = None
        self.image_point = (10, 20)

    def check_failsafe(self):
        pass

    def find_window(self, titles):
        return self.window if any(t.lower() in self.window.title.lower() for t in titles) else None

    def activate(self, window):
        self.active = window
        return True

    def active_window(self):
        return self.active

    def hotkey(self, keys):
        self.events.append(("keys", keys))

    def write(self, text, cancel, still_focused):
        self.events.append(("write", text))

    def click(self, x, y, button="left", clicks=1):
        self.events.append(("click", x, y))

    def locate(self, image, confidence):
        return self.image_point


def macro(*steps, **extra):
    return {"nombre": "Prueba", "confirmar_inicio": False, "pasos": list(steps), **extra}


WAIT = {"accion": "esperar_ventana", "titulo": "Bloc de notas", "timeout": 0.5, "activar": True}


class ValidationTests(unittest.TestCase):
    def errors(self, value):
        return validate_macro(value, DEFAULT_CONFIG)

    def test_default_macros_are_valid(self):
        for value in DEFAULT_CONFIG["macros"].values():
            self.assertEqual(self.errors(value), [])

    def test_rejects_unsafe_or_malformed_steps(self):
        bad = [
            {"accion": "shell", "comando": "del *"},
            {"accion": "abrir_app", "app": "cmd"},
            {"accion": "abrir_web", "url": "file:///C:/"},
            {"accion": "esperar", "segundos": 9999},
            {"accion": "esperar", "segundos": True},
            {"accion": "teclas", "teclas": "ctrl+nada", "ventana": "x"},
            {"accion": "escribir", "texto": "sin ventana"},
            {"accion": "clic", "x": "10", "y": 2, "ventana": "x"},
            {"accion": "clic_imagen", "imagen": "a.exe", "ventana": "x"},
            {"accion": "captura", "eval": "1+1"},
        ]
        for step in bad:
            self.assertTrue(self.errors(macro(step)), step)
        self.assertTrue(self.errors({"nombre": "vacía", "pasos": []}))

    def test_critical_detection(self):
        self.assertTrue(is_critical_step({"accion": "teclas", "teclas": "shift+delete"}))
        self.assertTrue(is_critical_step({"accion": "teclas", "teclas": "alt+p"}))
        self.assertTrue(is_critical_step({"accion": "clic", "x": 1, "y": 1, "descripcion": "Publicar juego"}))
        self.assertFalse(is_critical_step({"accion": "teclas", "teclas": "ctrl+n"}))
        self.assertTrue(needs_start_confirmation(macro({"accion": "captura"}, nombre="Borrar temporales")))


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.actions = FakeActions(temp_config(self))
        self.driver = FakeDriver()
        self.asked = []
        self.answer = True
        self.progress = []

    def run_macro(self, value, cancel=None):
        def confirm(title, message):
            self.asked.append((title, message))
            self.driver.active = None  # el diálogo roba el foco
            return self.answer

        runner = MacroRunner(self.actions, confirm, lambda *a: self.progress.append(a), lambda: self.driver)
        return runner.run(value, cancel or threading.Event())

    def test_successful_sequence(self):
        result = self.run_macro(macro(
            {"accion": "abrir_app", "app": "bloc_de_notas"}, WAIT,
            {"accion": "teclas", "teclas": "ctrl+n"}, {"accion": "escribir", "texto": "año"},
            {"accion": "clic", "x": 5, "y": 6}, {"accion": "captura"}))
        self.assertIn("completada", result)
        self.assertEqual(self.driver.events, [("keys", ["ctrl", "n"]), ("write", "año"), ("click", 5, 6)])
        self.assertEqual(self.progress[-1][3], "hecho")

    def test_uncalibrated_macro_does_nothing(self):
        value = macro({"accion": "abrir_app", "app": "bloc_de_notas"}, WAIT,
                      {"accion": "clic", "x": None, "y": None})
        with self.assertRaisesRegex(MacroError, "coordenadas"):
            self.run_macro(value)
        self.assertEqual(self.actions.calls, [])

    def test_missing_image_is_reported_before_starting(self):
        with self.assertRaisesRegex(MacroError, "falta la imagen"):
            self.run_macro(macro(WAIT, {"accion": "clic_imagen", "imagen": "imagenes/no_existe.png"}))

    def test_failure_stops_following_steps(self):
        value = macro({"accion": "esperar_ventana", "titulo": "No existe", "timeout": 0.2},
                      {"accion": "captura"})
        with self.assertRaisesRegex(MacroError, "paso 1"):
            self.run_macro(value)
        self.assertEqual(self.actions.calls, [])

    def test_wrong_focus_stops_typing(self):
        value = macro({"accion": "escribir", "texto": "secreto", "ventana": "Bloc de notas"})
        self.driver.active = Window(2, "Banco - Navegador", "browser.exe", 7)
        with self.assertRaisesRegex(MacroError, "foco"):
            self.run_macro(value)
        self.assertEqual(self.driver.events, [])

    def test_rejecting_confirmation_cancels(self):
        self.answer = False
        value = macro(WAIT, {"accion": "teclas", "teclas": "delete"})
        with self.assertRaises(MacroCancelled):
            self.run_macro(value)
        self.assertEqual(self.driver.events, [])

    def test_critical_step_asks_and_restores_focus(self):
        self.run_macro(macro(WAIT, {"accion": "teclas", "teclas": "delete"}))
        # Con «delete» se confirma al empezar (aunque confirmar_inicio sea false) y antes del paso.
        self.assertEqual([title for title, _ in self.asked], ["Ejecutar «Prueba»", "Acción crítica"])
        self.assertEqual(self.driver.events, [("keys", ["delete"])])

    def test_start_confirmation_lists_steps(self):
        value = copy.deepcopy(macro(WAIT, {"accion": "captura"}))
        value["confirmar_inicio"] = True
        self.run_macro(value)
        self.assertIn("1. Esperar la ventana", self.asked[0][1])

    def test_cancel_interrupts_wait(self):
        cancel = threading.Event()
        threading.Timer(0.3, cancel.set).start()
        with self.assertRaises(MacroCancelled):
            self.run_macro(macro({"accion": "esperar", "segundos": 30}), cancel)


if __name__ == "__main__":
    unittest.main()
