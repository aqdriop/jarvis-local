"""Interfaz real (WebView2): intro, navegación, órdenes, diálogo y ciclo de vida de main.pyw."""
import base64
import io
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from common import ROOT, check, finish, note, publish

from nova import win32
from nova.assistant import Assistant
from nova.config_manager import ConfigManager
from nova.events import EventBus
from nova.history import History

win32.set_dpi_awareness()
work = Path(tempfile.mkdtemp())


def shot_full(name, width=1000):
    """Captura sin traer Nova al frente."""
    shot(name, width, focus=False)


def shot(name, width=1000, focus=True):
    from PIL import ImageGrab

    if focus:
        handle = next(w.handle for w in win32.list_windows() if w.title == "Nova AI")
        win32.activate_window(handle)
        time.sleep(0.3)
    image = ImageGrab.grab().convert("RGB")
    image.thumbnail((width, width))
    for quality in (70, 55, 40, 28):
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=quality, optimize=True)
        encoded = base64.b64encode(buffer.getvalue()).decode()
        if len(encoded) < 128000:
            break
    publish(f"shot-{name}", summary=encoded[:64000], text=encoded[64000:])
    note(f"captura {name}: {image.size} calidad {quality}")


def ui():
    import webview

    from nova.ui.app import create

    config = ConfigManager(work / "config.json")
    data = config.snapshot()
    data["ollama"]["ordenes_rapidas"] = True  # aquí se prueba la ventana; el agente se evalúa aparte
    config.save(data)
    events = EventBus()
    assistant = Assistant(config, events, History(work / "historial.jsonl"))
    window, _, _ = create(config, assistant, x=0, y=0, width=1024, height=728)
    failures, results = [], {}

    def js(code):
        return window.evaluate_js(code)

    def wait_js(code, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if js(code):
                return
            time.sleep(0.25)
        raise AssertionError(f"no se cumplió: {code}")

    def send(text):
        js(f"document.getElementById('input').value = {text!r};"
           "document.getElementById('composer').requestSubmit()")

    def record_from_ui():
        """Botón «Grabar macro»: minimizar, grabar, guardar y ejecutar desde la interfaz."""
        from e2e_grabar import Diana, expected, perform

        def click(element):
            time.sleep(0.8)
            js(f"document.getElementById('{element}').click()")

        diana = Diana()
        try:
            js("window.nova.show('quick')")
            click("record")
            wait_js("!document.getElementById('modal').hidden")
            click("modalYes")
            wait_js("!document.getElementById('recording').hidden")
            time.sleep(2)
            shot_full("grabando")
            handle = next(w.handle for w in win32.list_windows() if w.title == "NovaDiana")
            win32.activate_window(handle)
            perform(diana)
            wait_js("!document.getElementById('recorded').hidden")
            time.sleep(1)
            shot("grabado")
            js("document.getElementById('recordedName').value = 'Prueba grabada'")
            js("document.getElementById('recordedForm').requestSubmit()")
            wait_js("document.getElementById('recorded').hidden")
        finally:
            diana.close()
        saved = assistant.config.section("macros")["prueba_grabada"]
        results["grabados"] = len(saved["pasos"])
        diana = Diana("600x340+380+300")
        try:
            js("window.pywebview.api.run_macro('prueba_grabada')")
            wait_js("!document.getElementById('modal').hidden")
            click("modalYes")
            deadline = time.monotonic() + 90
            while assistant.macro_running and time.monotonic() < deadline:
                time.sleep(0.5)
            time.sleep(1.5)
            results["repetido"] = expected(diana.state())
        finally:
            diana.close()

    def tutorial_and_dictation():
        """Tutorial en el primer arranque y dictado desde el botón del micrófono."""
        wait_js("!document.getElementById('tour').hidden", 30)
        time.sleep(2.5)
        shot("tutorial")
        for number in range(2, js("window.NovaTour.steps") + 1):
            js("document.getElementById('tourNext').click()")
            time.sleep(1.2)
            if number in (4, 8):
                shot(f"tutorial-{number}")
        results["tutorial"] = js("document.getElementById('tourCount').textContent")
        js("document.getElementById('tourNext').click()")
        wait_js("document.getElementById('tour').hidden")
        deadline = time.monotonic() + 10
        while not assistant.config.section("interfaz")["tutorial_visto"] and time.monotonic() < deadline:
            time.sleep(0.2)
        assert assistant.config.section("interfaz")["tutorial_visto"]
        listener = assistant.listener

        def fake_dictation(enabled):  # aquí no hay modelo de voz; el micrófono real se prueba en e2e_voz
            listener.on_state("dictando" if enabled else "inactivo", "")
            if not enabled:
                listener.on_dictation_end()

        listener.set_dictation = fake_dictation
        js("document.getElementById('orb').click()")
        wait_js("document.getElementById('orb').dataset.state === 'dictando'", 60)
        for phrase in ("qué hora", "es", "borra la última palabra", "es"):
            listener.on_dictation(phrase)
            time.sleep(0.7)
        time.sleep(8)
        results["dictado"] = js("document.getElementById('input').value")
        assert results["dictado"] == "qué hora es", results
        assert not any(e["comando"] == "qué hora es" for e in assistant.history.entries(20))
        shot("dictado")
        js("document.getElementById('orb').click()")
        wait_js("document.getElementById('dictation').hidden && !document.getElementById('input').value", 30)
        time.sleep(2)
        assert any(e["comando"] == "qué hora es" for e in assistant.history.entries(20))
        folder = work / "archivos"
        folder.mkdir()
        assistant.files.known = {**assistant.files.known, "escritorio": folder}
        assistant.files.protected = []
        assistant.files.app_dir, assistant.files.data_dir = work / "nova", work / "datos"
        events.emit("busy", True)
        events.emit("agent_start", "crea la carpeta Pruebas Nova con un script", "prueba")
        events.emit("think", "Primero la carpeta y después el archivo.")
        with assistant.files.batch("prueba"):  # las herramientas reales; el modelo se evalúa aparte
            assistant.agent._read_outside, assistant.agent._user_text = False, ""
            assistant.agent.call("crear_carpeta", {"ruta": "Escritorio/Pruebas Nova"})
            assistant.agent.call("escribir_archivo", {"ruta": "Escritorio/Pruebas Nova/hola.py",
                                                      "contenido": "print('hola')\n"})
        events.emit("busy", False)
        assert (folder / "Pruebas Nova" / "hola.py").is_file()
        wait_js("(document.querySelector('.term')?.textContent || '').includes('New-Item')", 30)
        time.sleep(1)
        shot("chat-terminal")
        js("document.querySelector('.msg.nova .avatar').click()")
        wait_js("!document.getElementById('workspace').hidden")
        time.sleep(3)
        shot("taller")
        assert js("document.querySelectorAll('#wsStage .ws-card.done').length") == 2
        js("document.getElementById('undo').click()")
        deadline = time.monotonic() + 30
        while (folder / "Pruebas Nova").exists() and time.monotonic() < deadline:
            time.sleep(0.2)
        assert not (folder / "Pruebas Nova").exists()
        js("document.getElementById('wsClose').click()")
        results["archivos"] = "creada, vista y deshecha"
        js("window.nova.show('agenda')")
        js("document.getElementById('routineName').value = 'modo prueba';"
           "document.getElementById('routineSteps').value = 'abre youtube';"
           "document.getElementById('routineForm').requestSubmit()")
        wait_js("document.getElementById('routines').textContent.includes('modo prueba')", 30)
        assert assistant.agenda.find_routine("modo prueba")
        assistant.agenda.add_reminder("sacar la pizza", datetime.now() + timedelta(seconds=2))
        wait_js("!document.getElementById('modal').hidden", 30)
        time.sleep(0.8)
        shot("aviso")
        assert "pizza" in js("document.getElementById('modal').textContent")
        js("document.getElementById('modalYes').click()")
        wait_js("document.getElementById('modal').hidden")
        time.sleep(1)
        shot("agenda")
        results["agenda"] = "rutina guardada y aviso mostrado"
        js("window.nova.show('updates')")
        time.sleep(1)
        shot("actualizaciones")
        js("window.nova.show('home')")

    def drive():
        try:
            window.events.loaded.wait(30)
            js("window.__errors = []; window.addEventListener('error', e => window.__errors.push(e.message))")
            results["webgl2"] = js("!!document.createElement('canvas').getContext('webgl2')")
            results["reducido"] = js("matchMedia('(prefers-reduced-motion: reduce)').matches")
            note(str(results))
            wait_js("!document.getElementById('intro').hidden", 60)
            # Fotogramas por segundo que consigue la intro en esta máquina (sin GPU).
            js("window.__frames = 0; (function f(){ window.__frames++; requestAnimationFrame(f) })()")
            time.sleep(2.5)
            results["fps"] = js("window.__frames") / 2.5
            shot("intro-caida")
            results["intro"] = js("JSON.stringify(window.__intro)")
            wait_js("document.getElementById('intro').classList.contains('titled')", 90)
            shot("intro-espacio")
            wait_js("document.getElementById('intro').hidden", 90)
            tutorial_and_dictation()
            time.sleep(2)
            for text in ("ayuda", "qué hora es", "toma una captura", "¿Qué es un agujero negro?"):
                send(text)
                time.sleep(2)
            wait_js("[...document.querySelectorAll('#log li')].some(l => l.textContent.includes('agujero'))", 420)
            shot("inicio")
            js("window.nova.show('quick'); window.pywebview.api.run_macro('nota_de_prueba')")
            wait_js("!document.getElementById('modal').hidden")
            time.sleep(1)
            shot("dialogo")
            js("document.getElementById('modalNo').click()")
            wait_js("document.getElementById('modal').hidden")
            js("window.nova.show('quick'); window.pywebview.api.run_macro('roblox_publicar')")
            time.sleep(2)
            shot("macros")
            js("window.nova.show('settings')")
            time.sleep(1.5)
            shot("config-voz")
            results["mics"] = js("document.getElementById('mic').options.length")
            results["voices"] = js("document.getElementById('voice').options.length")
            js("document.getElementById('rate').value = 210; document.getElementById('save').click()")
            wait_js("document.querySelector('#toasts .toast') !== null")
            results["toast"] = js("document.querySelector('#toasts .toast').textContent")
            record_from_ui()
            js("window.nova.show('history')")
            time.sleep(1.5)
            shot("historial")
            results["errors"] = js("window.__errors")
        except Exception as exc:
            failures.append(f"{type(exc).__name__}: {exc}")
        finally:
            window.destroy()

    webview.start(drive, gui="edgechromium", private_mode=True)
    entries = assistant.history.entries(20)
    assistant.shutdown()
    assert not failures, failures
    assert not results["errors"], results
    assert ConfigManager(work / "config.json").section("voz")["velocidad"] == 210, results
    return (f"{results}\n" + "\n".join(f"   {e['estado']}: {e['comando']} → {e['resultado'][:160]}"
                                      for e in reversed(entries)))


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
