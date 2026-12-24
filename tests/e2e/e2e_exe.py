"""Instala NovaAI-Instalar.exe como un usuario y comprueba el programa instalado (solo CI)."""
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from common import ROOT, check, finish

from nova import win32

SETUP = ROOT / "dist" / "NovaAI-Instalar.exe"
TARGET = Path(tempfile.mkdtemp(prefix="nova ")) / "Programas ñ" / "Nova AI"
EXE = TARGET / "NovaAI.exe"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def install():
    subprocess.run([str(SETUP), *SILENT, f"/DIR={TARGET}", "/TASKS=desktopicon"], check=True, timeout=300)
    assert EXE.is_file()
    size = sum(f.stat().st_size for f in TARGET.rglob("*") if f.is_file())
    return f"instalador {SETUP.stat().st_size / 1e6:.0f} MB; instalado {size / 1e6:.0f} MB en {TARGET}"


def diagnose():
    report = TARGET.parent / "informe.txt"
    # PATH mínimo y otra carpeta de trabajo: no debe depender de Python ni del repositorio.
    environment = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    environment["PATH"] = os.path.join(os.environ["SystemRoot"], "System32")
    code = subprocess.run([str(EXE), "--diagnostico", str(report)], cwd=tempfile.gettempdir(),
                          env=environment, timeout=180).returncode
    text = report.read_text("utf-8") if report.exists() else "sin informe"
    assert code == 0, f"código {code}\n{text}"
    return "\n" + text


def window_of_nova():
    return next((w for w in win32.list_windows() if w.title == "Nova AI"), None)


def launch():
    process = subprocess.Popen([str(EXE)], cwd=tempfile.gettempdir())
    window = None
    for _ in range(90):
        time.sleep(1)
        window = window_of_nova()
        if window:
            break
    log = TARGET / "datos" / "nova.log"
    text = lambda: log.read_text("utf-8") if log.exists() else ""  # noqa: E731
    assert window and process.poll() is None, text() or "sin ventana"
    time.sleep(8)
    assert process.poll() is None, text()
    win32.request_close(window.handle)
    process.wait(30)
    config = json.loads((TARGET / "config.json").read_text("utf-8"))
    assert config["voz"]["ruta_modelo_vosk"]
    assert "Error" not in text() and "Traceback" not in text(), text()
    return f"abre ventana, crea config.json y cierra con código {process.returncode}; log={text()!r}"


def launch_hidden():
    process = subprocess.Popen([str(EXE), "--oculta"], cwd=tempfile.gettempdir())
    try:
        time.sleep(15)
        assert process.poll() is None and not window_of_nova(), "debía arrancar escondida"
        subprocess.run([str(EXE)], cwd=tempfile.gettempdir(), check=True, timeout=60)
        for _ in range(30):
            if window_of_nova():
                break
            time.sleep(1)
        log = TARGET / "datos" / "nova.log"
        text = log.read_text("utf-8") if log.exists() else ""
        assert window_of_nova() and "Traceback" not in text, text or "no se mostró"
        return "el .exe arranca escondido junto al reloj y abrirlo otra vez lo muestra"
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        process.wait(30)
        time.sleep(3)


def upgrade_keeps_data():
    path = TARGET / "config.json"
    config = json.loads(path.read_text("utf-8"))
    config["voz"]["velocidad"] = 201
    path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    install()
    assert json.loads(path.read_text("utf-8"))["voz"]["velocidad"] == 201
    return "reinstalar conserva config.json"


def uninstall():
    subprocess.run([str(TARGET / "unins000.exe"), *SILENT], check=True, timeout=180)
    for _ in range(30):
        if not EXE.exists():
            break
        time.sleep(1)
    assert not EXE.exists()
    return f"desinstalado; quedan: {sorted(p.name for p in TARGET.glob('*'))}"


check("instalar", install)
check("diagnóstico del .exe", diagnose)
check("abrir y cerrar", launch)
check("escondida junto al reloj", launch_hidden)
check("actualizar", upgrade_keeps_data)
check("desinstalar", uninstall)
finish("e2e-exe")
