"""Interfaz real: navegación, órdenes, macro con diálogo, capturas y ciclo de vida de main.pyw."""
import base64
import io
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from common import ROOT, check, finish, note, publish

from nova import win32
from nova.assistant import Assistant
from nova.config_manager import ConfigManager
from nova.events import EventBus
from nova.history import History

win32.set_dpi_awareness()
work = Path(tempfile.mkdtemp())


def shot(window, name, width=1000):
    from PIL import ImageGrab

    window.attributes("-topmost", True)
    pump(window, 1.2)
    box = (window.winfo_rootx(), window.winfo_rooty(),
           window.winfo_rootx() + window.winfo_width(), window.winfo_rooty() + window.winfo_height())
    image = ImageGrab.grab(bbox=box).convert("RGB")
    image.thumbnail((width, width))
    for quality in (70, 55, 40, 28):
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=quality, optimize=True)
        encoded = base64.b64encode(buffer.getvalue()).decode()
        if len(encoded) < 128000:
            break
    publish(f"shot-{name}", summary=encoded[:64000], text=encoded[64000:])
    note(f"captura {name}: {image.size} calidad {quality}")


def pump(window, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        window.update()
        time.sleep(0.02)


def ui():
    from nova.ui.app import NovaApp

    errors = []
    config = ConfigManager(work / "config.json")
    events = EventBus()
    assistant = Assistant(config, events, History(work / "historial.jsonl"))
    app = NovaApp(config, assistant)
    app.report_callback_exception = lambda *info: errors.append("".join(traceback.format_exception(*info)))
    app.geometry("1100x720+0+0")
    pump(app, 8)
    home = app.pages["Inicio / Asistente"]
    for text in ("ayuda", "qué hora es", "toma una captura", "abre photoshop", "¿Qué es un agujero negro?"):
        home.entry.insert(0, text)
        home.send()
        pump(app, 3)
    shot(app, "inicio")
    app.show("Accesos y macros")
    app.pages["Accesos y macros"].preview("nota_de_prueba")
    assistant.run_macro("roblox_publicar")
    pump(app, 3)
    shot(app, "macros")
    app.show("Configuración")
    settings = app.pages["Configuración"]
    for tab in ("Voz", "IA local", "Aplicaciones", "Macros"):
        settings.tabs.set(tab)
        pump(app, 1)
        shot(app, "config-" + tab.split()[0].lower(), 900)
    assert settings.save(), "no se pudo guardar"
    assert settings.save(), "segundo guardado"
    settings.load_app("vscode")
    settings.save_app()
    settings.load_macro("nota_de_prueba")
    settings.save_macro(True)
    pump(app, 2)
    app.show("Historial")
    pump(app, 1)
    shot(app, "historial", 900)

    # Confirmación visible: una macro pide permiso y el usuario la rechaza.
    from nova.ui.common import ConfirmDialog

    assistant.run_macro("nota_de_prueba")
    pump(app, 2)
    dialogs = [w for w in app.winfo_children() if isinstance(w, ConfirmDialog)]
    assert len(dialogs) == 1, dialogs
    shot(dialogs[0], "dialogo", 700)
    dialogs[0]._answer(False)
    pump(app, 2)
    entries = assistant.history.entries(20)
    app.close()
    assert not errors, errors
    return "\n" + "\n".join(f"   {e['estado']}: {e['comando']} → {e['resultado'][:200]}" for e in reversed(entries))


def lifecycle():
    """Lanza el programa como lo haría el usuario y comprueba que Ollama nace y muere con él."""
    from nova.ollama_client import OllamaClient

    client = OllamaClient()
    assert not client.is_alive()
    clone = work / "copia"
    shutil.copytree(ROOT, clone, ignore=shutil.ignore_patterns(".git", "datos", "models"))
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    process = subprocess.Popen([str(pythonw), str(clone / "main.pyw")])
    window = None
    for _ in range(60):
        time.sleep(1)
        window = next((w for w in win32.list_windows() if w.title == "Nova AI"), None)
        if window and client.is_alive():
            break
    log = clone / "datos" / "nova.log"
    assert window and process.poll() is None, log.read_text("utf-8") if log.exists() else "sin ventana"
    alive = client.is_alive()
    second = subprocess.Popen([str(pythonw), str(clone / "main.pyw")])
    time.sleep(4)
    box = next((w for w in win32.list_windows() if w.pid != window.pid and w.title == "Nova AI"), None)
    if box:
        win32.request_close(box.handle)
    second.wait(10)
    win32.request_close(window.handle)
    process.wait(20)
    time.sleep(3)
    assert alive and not client.is_alive(), (alive, client.is_alive())
    text = log.read_text("utf-8") if log.exists() else ""
    return ("pythonw abrió la ventana, inició Ollama y al cerrar lo detuvo; "
            f"2.ª instancia avisada={bool(box)}; log={text!r}")


check("interfaz", ui)
check("main.pyw y ciclo de vida", lifecycle)
finish("e2e-ui")
