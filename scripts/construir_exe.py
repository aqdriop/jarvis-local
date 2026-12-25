"""Genera ``dist/NovaAI/NovaAI.exe`` con PyInstaller (solo en Windows).

    python -m pip install -r requirements.txt pyinstaller==6.22.3
    python scripts/construir_exe.py

El instalador de un solo archivo se compila después con Inno Setup:
    ISCC.exe instalador\\nova.iss
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist" / "NovaAI"
sys.path.insert(0, str(ROOT))

from nova.ui import logo  # noqa: E402


def make_icon(path: Path) -> None:
    logo.draw().save(path, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])


def main() -> int:
    if sys.platform != "win32":
        print("El .exe solo se puede construir en Windows.", file=sys.stderr)
        return 1
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    icon = build / "nova.ico"
    make_icon(icon)
    command = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
        "--name", "NovaAI", "--icon", str(icon), "--paths", str(ROOT), "--specpath", str(build),
        "--distpath", str(ROOT / "dist"), "--workpath", str(build),
        "--collect-all", "vosk", "--collect-all", "webview",
        "--collect-all", "faster_whisper", "--collect-all", "ctranslate2", "--collect-all", "piper_tts",
        "--collect-all", "onnxruntime", "--collect-submodules", "nova",
        "--add-data", f"{ROOT / 'nova' / 'ui' / 'web'};nova/ui/web",
    ]
    modules = ("main", "pyttsx3.drivers", "pyttsx3.drivers.sapi5", "comtypes.stream", "pycaw.pycaw", "pystray._win32")
    for module in modules:
        command += ["--hidden-import", module]
    subprocess.run([*command, str(ROOT / "main.pyw")], check=True, cwd=ROOT)

    # Junto al .exe: modelo de voz, carpeta de imágenes y documentación.
    subprocess.run([sys.executable, str(ROOT / "scripts" / "descargar_modelo_vosk.py"), str(DIST / "models")],
                   check=True)
    (DIST / "imagenes").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "imagenes" / "LEEME.txt", DIST / "imagenes")
    shutil.copy2(ROOT / "README.md", DIST / "LEEME.md")
    print(f"Listo: {DIST / 'NovaAI.exe'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
