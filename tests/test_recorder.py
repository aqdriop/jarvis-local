"""Conversión de lo grabado en pasos y reproducción con un teclado y ratón simulados."""

import os
import threading
import unittest

from nova.macro_engine import MacroError, MacroRunner, describe_step, validate_macro
from nova.recorder import SYSTEM_WINDOW, Event, Target, build_steps, compose, stable_title, trim_stop_click
from nova.win32 import Window

from .helpers import FakeActions, temp_config

NOTEPAD = Target("*apuntes.txt - Bloc de notas", rect=(10, 20, 800, 600))
TASKBAR = Target(system=True)


def key(t, vk, char="", window=NOTEPAD, hold=0.05):
    return [Event(t, "keydown", vk=vk, char=char, window=window), Event(t + hold, "keyup", vk=vk)]


def click(t, x, y, window=NOTEPAD, button="left"):
    return [Event(t, "down", x, y, button, window=window), Event(t + 0.05, "up", x, y, button)]


def build(*groups):
    return build_steps(sorted((e for group in groups for e in group), key=lambda e: e.time))


def only(steps, *actions):
    return [s for s in steps if s["accion"] in actions]


def macro(steps):
    return {"nombre": "Grabada", "confirmar_inicio": False, "minimizar": True, "pasos": steps}


class BuildTests(unittest.TestCase):
    def test_click_waits_for_its_window(self):
        steps = build(click(1.0, 100, 200))
        self.assertEqual(steps[0], {"accion": "esperar_ventana", "titulo": "Bloc de notas", "activar": True,
                                    "timeout": 30, "posicion": [10, 20, 800, 600]})
        self.assertEqual(steps[1], {"accion": "clic", "x": 100, "y": 200})

    def test_typing_becomes_one_text_and_pauses_are_kept(self):
        steps = build(key(1.0, 0x48, "H"), key(1.2, 0x4F, "o"), key(1.4, 0x20, " "), key(1.6, 0xBA, "ñ"),
                      key(3.0, 0x0D, "\r"))
        self.assertEqual([s["accion"] for s in steps], ["esperar_ventana", "escribir", "esperar", "teclas"])
        self.assertEqual(steps[1]["texto"], "Ho ñ")
        self.assertEqual(steps[3]["teclas"], "enter")

    def test_shortcuts_and_shift(self):
        ctrl = [Event(1.0, "keydown", vk=0xA2, window=NOTEPAD), Event(1.4, "keyup", vk=0xA2)]
        steps = build(ctrl, key(1.1, 0x53, "\x13"))
        self.assertEqual(only(steps, "teclas"), [{"accion": "teclas", "teclas": "ctrl+s"}])
        shift = [Event(1.0, "keydown", vk=0xA0, window=NOTEPAD), Event(1.4, "keyup", vk=0xA0)]
        self.assertEqual(only(build(shift, key(1.1, 0x41, "A")), "escribir")[0]["texto"], "A")
        self.assertEqual(only(build(shift, key(1.1, 0x09, "\t")), "teclas")[0]["teclas"], "shift+tab")

    def test_altgr_writes_the_symbol(self):
        ctrl = [Event(1.0, "keydown", vk=0xA2, window=NOTEPAD), Event(1.4, "keyup", vk=0xA2)]
        altgr = [Event(1.0, "keydown", vk=0xA5, window=NOTEPAD), Event(1.4, "keyup", vk=0xA5)]
        steps = build(ctrl, altgr, key(1.1, 0x32, "@"))
        self.assertEqual(only(steps, "escribir", "teclas"), [{"accion": "escribir", "texto": "@"}])

    def test_windows_key_alone_and_start_menu(self):
        steps = build(key(1.0, 0x5B), key(2.0, 0x42, "b", window=TASKBAR), key(2.2, 0x0D, "\r", window=TASKBAR),
                      key(4.0, 0x58, "x"))
        self.assertEqual([s["accion"] for s in only(steps, "teclas", "escribir")],
                         ["teclas", "escribir", "teclas", "escribir"])
        self.assertEqual(only(steps, "teclas")[0]["teclas"], "win")
        self.assertEqual(only(steps, "escribir")[0]["ventana"], SYSTEM_WINDOW)
        self.assertEqual(len(only(steps, "esperar_ventana")), 2)

    def test_held_key_keeps_its_duration(self):
        steps = build(key(1.0, 0x57, "w", hold=2.0))
        self.assertEqual(only(steps, "teclas", "escribir"), [{"accion": "teclas", "teclas": "w", "duracion": 2.0}])

    def test_double_click_drag_wheel_and_movement(self):
        double = build(click(1.0, 50, 50), click(1.2, 51, 50))
        self.assertEqual(only(double, "clic"), [{"accion": "clic", "x": 50, "y": 50, "clics": 2}])
        drag = build([Event(1.0, "down", 10, 10, window=NOTEPAD), Event(1.2, "move", 60, 60),
                      Event(1.4, "up", 90, 90)])
        self.assertEqual(only(drag, "arrastrar")[0]["puntos"], [[0, 10, 10], [199, 60, 60], [399, 90, 90]])
        wheel = build([Event(1 + i / 10, "wheel", 5, 5, delta=-1, window=NOTEPAD) for i in range(3)])
        self.assertEqual(only(wheel, "rueda"), [{"accion": "rueda", "x": 5, "y": 5, "muescas": -3}])
        moved = build([Event(1 + i / 20, "move", i * 30, 100) for i in range(5)], click(1.3, 120, 100))
        self.assertEqual([s["accion"] for s in moved], ["mover", "esperar_ventana", "clic"])

    def test_stop_click_is_removed(self):
        steps = build(click(1.0, 5, 5), click(3.0, 400, 1060, window=TASKBAR))
        self.assertEqual(trim_stop_click(steps)[-1], {"accion": "clic", "x": 5, "y": 5})

    def test_titles_and_dead_keys(self):
        self.assertEqual(stable_title("● main.py - jarvis - Visual Studio Code"), "Visual Studio Code")
        self.assertEqual(stable_title("Calculadora"), "Calculadora")
        self.assertEqual(compose("´", "a"), "á")
        self.assertEqual(compose("¨", "u"), "ü")
        self.assertEqual(compose("´", "t"), "´t")

    def test_everything_recorded_is_a_valid_macro(self):
        ctrl = [Event(5.0, "keydown", vk=0x11, window=NOTEPAD), Event(5.6, "keyup", vk=0x11)]
        steps = build(click(1.0, 1, 1), click(2.0, 9, 9, button="right"), click(5.1, 7, 7), ctrl,
                      key(5.2, 0xBB, ""), key(8.0, 0x57, "w", hold=1), key(10, 0x5B),
                      [Event(12, "down", 1, 1, window=TASKBAR), Event(12.5, "up", 80, 80)],
                      [Event(13, "wheel", 5, 5, delta=0.5, horizontal=True, window=NOTEPAD)],
                      [Event(14 + i / 20, "move", i * 40, 3) for i in range(1000)])
        config = temp_config(self).snapshot()
        self.assertEqual(validate_macro(macro(steps), config), [])
        for step in steps:
            self.assertTrue(describe_step(step, config))
        self.assertEqual(only(steps, "clic")[-1]["modificadores"], "ctrl")


class Driver:
    def __init__(self):
        self.calls = []
        self.window = Window(1, "Bloc de notas", "notepad.exe", os.getpid() + 1)

    def check_failsafe(self):
        pass

    def find_window(self, titles):
        return self.window

    def activate(self, window):
        return True

    def active_window(self):
        return self.window

    def system_at(self, x, y):
        return y > 1000

    def system_focused(self):
        return True

    def __getattr__(self, name):
        return lambda *args, **kwargs: self.calls.append((name, args, kwargs))


class ReplayTests(unittest.TestCase):
    def run_steps(self, steps):
        config = temp_config(self)
        driver, hidden = Driver(), []
        runner = MacroRunner(FakeActions(config), lambda *a: True, lambda *a: None, lambda: driver,
                             hide=lambda: hidden.append(True))
        runner.run(macro(steps), threading.Event())
        return driver, hidden

    def test_recorded_steps_are_replayed_in_order(self):
        steps = build(click(1.0, 100, 200), key(1.2, 0x41, "a"), key(1.4, 0x57, "w", hold=0.7),
                      [Event(3, "down", 10, 10, window=NOTEPAD), Event(3.2, "up", 90, 90)],
                      [Event(4, "wheel", 5, 5, delta=-1, window=NOTEPAD)],
                      click(5, 300, 1050, window=TASKBAR))
        driver, hidden = self.run_steps(steps)
        self.assertEqual([c[0] for c in driver.calls], ["place", "click", "write", "hold", "drag", "scroll", "click"])
        self.assertEqual(hidden, [True])

    def test_taskbar_click_needs_the_taskbar_there(self):
        with self.assertRaisesRegex(MacroError, "barra de tareas"):
            self.run_steps([{"accion": "clic", "x": 5, "y": 5, "ventana": SYSTEM_WINDOW}])

    def test_bad_paths_are_rejected(self):
        config = temp_config(self).snapshot()
        for step in ({"accion": "mover", "puntos": []}, {"accion": "mover", "puntos": [[0, 1], [1, 2]]},
                     {"accion": "rueda", "x": 1, "y": 1, "muescas": 0, "ventana": "a"},
                     {"accion": "clic", "x": 1, "y": 1, "modificadores": "supr", "ventana": "a"}):
            self.assertTrue(validate_macro(macro([step]), config), step)


if __name__ == "__main__":
    unittest.main()
