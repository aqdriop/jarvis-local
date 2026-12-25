"""Grabador real: graba ratón y teclado sobre una ventana y repite la macro en otra posición."""
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from common import ROOT, check, finish, note

from nova import win32
from nova.actions import SystemActions
from nova.config_manager import ConfigManager
from nova.macro_engine import MacroRunner, describe_step, validate_macro
from nova.recorder import Recorder

win32.set_dpi_awareness()
import pyautogui  # noqa: E402

work = Path(tempfile.mkdtemp())
config = ConfigManager(work / "config.json")
TEXT = "Hola Nova 123 ¡ñandú!"


class Diana:
    def __init__(self, geometry="600x340+200+150"):
        self.file = work / f"estado{time.monotonic_ns()}.json"
        self.process = subprocess.Popen([sys.executable, str(ROOT / "tests/e2e/diana.py"), str(self.file), geometry])
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            time.sleep(0.5)
            window = next((w for w in win32.list_windows() if w.title == "NovaDiana"), None)
            if window and self.file.exists():
                win32.activate_window(window.handle)
                time.sleep(1)
                return
        raise AssertionError("la ventana de prueba no se abrió")

    def state(self):
        for _ in range(20):
            try:
                return json.loads(self.file.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                time.sleep(0.1)
        raise AssertionError("sin estado")

    def centre(self, name):
        x, y, w, h = self.state()["cajas"][name]
        return x + w // 2, y + h // 2

    def close(self):
        self.process.kill()
        self.process.wait()
        time.sleep(1)


def perform(diana, hotkey=True):
    """Lo que haría el usuario."""
    pyautogui.moveTo(*diana.centre("caja"), duration=0.5)
    pyautogui.click()
    time.sleep(0.5)
    pyautogui.write("Hola Nova 123 ", interval=0.04)
    for char in "¡ñandú!":
        win32.type_character(char)
        time.sleep(0.04)
    pyautogui.press("enter")
    time.sleep(0.8)
    pyautogui.moveTo(*diana.centre("azul"), duration=0.5)
    pyautogui.click()
    time.sleep(0.8)
    x, y = diana.centre("zona")
    pyautogui.moveTo(x - 80, y, duration=0.3)
    pyautogui.mouseDown()
    pyautogui.moveTo(x + 80, y, duration=0.6)
    pyautogui.mouseUp()
    time.sleep(0.8)
    pyautogui.moveTo(x, y, duration=0.3)
    pyautogui.doubleClick(interval=0.08)
    time.sleep(0.8)
    for _ in range(3):
        win32.mouse_wheel(-1, False)
        time.sleep(0.05)
    time.sleep(0.8)
    if hotkey:
        pyautogui.hotkey("ctrl", "shift", "f9")


def expected(state):
    got = {k: state[k] for k in ("texto", "azul", "enter", "dobles", "rueda", "arrastre")}
    assert got["texto"] == TEXT and got["azul"] == 1 and got["enter"] == 1 and got["dobles"] == 1, got
    assert got["rueda"] == -360 and 150 <= got["arrastre"] <= 170, got
    return got


recorded: list = []


def record():
    done = threading.Event()
    result = {}

    def finished(steps, reason):
        result.update(steps=steps, reason=reason)
        done.set()

    diana = Diana()
    try:
        recorder = Recorder(finished)
        recorder.start()
        perform(diana)
        assert done.wait(10), "el atajo no detuvo la grabación"
        time.sleep(1)
        original = expected(diana.state())
    finally:
        diana.close()
    recorded.extend(result["steps"])
    errors = validate_macro({"nombre": "g", "pasos": recorded}, config.snapshot())
    assert result["reason"] == "atajo" and not errors, (result["reason"], errors, recorded)
    listing = "".join(f"\n   {describe_step(s, config.snapshot())}" for s in recorded)
    return f"{original}{listing}"


def replay():
    diana = Diana("600x340+420+330")  # otra posición: la macro debe recolocarla
    progress = []
    try:
        runner = MacroRunner(SystemActions(config), lambda *_: True, lambda *a: progress.append(a))
        runner.run({"nombre": "grabada", "confirmar_inicio": False, "pasos": recorded}, threading.Event())
        time.sleep(1.5)
        return f"{expected(diana.state())}"
    except Exception:
        note(f"estado={diana.state()} progreso={progress[-3:]}")
        raise
    finally:
        diana.close()


def emergency():
    """Mover el ratón durante la reproducción detiene la macro."""
    steps = [{"accion": "mover", "puntos": [[i * 50, 300 + i, 300] for i in range(100)]}]
    win32.move_cursor(100, 100)

    def interfere():
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:  # solo cuando la macro ya está moviendo el ratón
            x, y = win32.cursor_position()
            if x >= 305 and abs(y - 300) < 3:
                win32.move_cursor(800, 600)
                return
            time.sleep(0.02)

    threading.Thread(target=interfere, daemon=True).start()
    try:
        MacroRunner(SystemActions(config), lambda *_: True, lambda *a: None).run(
            {"nombre": "m", "confirmar_inicio": False, "pasos": steps}, threading.Event())
    except Exception as exc:
        assert "has movido el ratón" in str(exc), exc
        return str(exc)
    raise AssertionError("la macro no se detuvo")


if __name__ == "__main__":
    check("grabar ratón y teclado", record)
    check("repetir lo grabado", replay)
    check("parada al mover el ratón", emergency)
    finish("e2e-grabar")
