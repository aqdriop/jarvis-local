"""Nova escondida junto al reloj: cierre, segunda apertura, avisos y salir (Windows real)."""
import json
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from common import ROOT, check, finish

from nova import win32
from nova.assistant import Assistant
from nova.config_manager import ConfigManager
from nova.events import EventBus
from nova.history import History

work = Path(tempfile.mkdtemp())


def visible():
    return next((w for w in win32.list_windows() if w.title == "Nova AI"), None)


def wait_for(condition, what, seconds=45):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.5)
    raise AssertionError(what)


def tray_and_quit():
    import webview

    from nova.ui.app import create

    config = ConfigManager(work / "config.json")
    assistant = Assistant(config, EventBus(), History(work / "historial.jsonl"))
    _, _, host = create(config, assistant, hidden=True)
    failures = []

    def drive():
        try:
            time.sleep(8)
            assert host.tray and not visible(), "debía arrancar escondida, con icono"
            host.show()
            wait_for(visible, "no se mostró")
            win32.request_close(visible().handle)
            wait_for(lambda: not visible(), "cerrar no la escondió")
            time.sleep(2)
            host.show()
            wait_for(visible, "no volvió después de esconderse")
        except Exception as exc:
            failures.append(f"{type(exc).__name__}: {exc}")
        finally:
            host.quit()

    webview.start(drive, gui="edgechromium", private_mode=True)
    host.close_tray()
    assistant.shutdown()
    assert not failures, failures
    return "arranca escondida, se muestra, al cerrar se esconde y «Salir» la cierra"


def hidden_program():
    clone = work / "copia"
    shutil.copytree(ROOT, clone, ignore=shutil.ignore_patterns(".git", "datos", "models"))
    pythonw = str(Path(sys.executable).with_name("pythonw.exe"))
    program = [pythonw, str(clone / "main.pyw")]
    log = clone / "datos" / "nova.log"
    text = lambda: log.read_text("utf-8") if log.exists() else ""  # noqa: E731

    def stop(process):
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        process.wait(20)
        time.sleep(2)

    first = subprocess.Popen([*program, "--oculta"])
    try:
        time.sleep(10)
        assert first.poll() is None and not visible(), f"escondida: {text()}"
        assert subprocess.run(program, timeout=20).returncode == 0
        wait_for(visible, f"abrirla otra vez no la mostró: {text()}")
    finally:
        stop(first)

    past = (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds")
    (clone / "datos" / "agenda.json").write_text(json.dumps(
        {"recordatorios": [{"id": 1, "texto": "prueba", "cuando": past, "repetir": ""}], "rutinas": []}), "utf-8")
    second = subprocess.Popen([*program, "--oculta"])
    try:
        wait_for(visible, f"un aviso pendiente no la mostró: {text()}")
    finally:
        stop(second)

    win32.set_autostart(True)
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, win32.RUN_KEY) as key:
        command = winreg.QueryValueEx(key, win32.RUN_NAME)[0]
    win32.set_autostart(False)
    assert command.endswith("--oculta"), command
    return f"--oculta no abre ventana; la 2.ª apertura y los avisos la muestran; arranque={command!r}; log={text()!r}"


check("icono junto al reloj", tray_and_quit)
check("programa escondido", hidden_program)
finish("e2e-bandeja")
