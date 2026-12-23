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


def make_icon(path: Path) -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((4, 4, 252, 252), fill=(15, 23, 42, 255))
    draw.ellipse((40, 40, 216, 216), outline=(34, 211, 238, 255), width=22)
    draw.ellipse((92, 92, 164, 164), fill=(34, 211, 238, 255))
    image.save(path, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])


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
        "--collect-all", "vosk", "--collect-all", "customtkinter", "--collect-submodules", "nova",
    ]
    for module in ("main", "pyttsx3.drivers", "pyttsx3.drivers.sapi5", "comtypes.stream", "pycaw.pycaw"):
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
