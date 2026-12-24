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
    """El mismo logo de la aplicación: una «N» de cristal con los cuatro líquidos."""
    from PIL import Image, ImageDraw

    mask = Image.new("L", (256, 256), 0)
    pen = ImageDraw.Draw(mask)
    for line in ((72, 196, 72, 60), (72, 60, 184, 196), (184, 196, 184, 60)):
        pen.line(line, fill=255, width=46)
    for x, y in ((72, 196), (72, 60), (184, 196), (184, 60)):
        pen.ellipse((x - 23, y - 23, x + 23, y + 23), fill=255)
    liquid = Image.new("RGBA", (256, 256))
    paint = ImageDraw.Draw(liquid)
    for top, color in ((0, (56, 189, 248)), (91, (146, 84, 44)), (128, (255, 90, 31)), (165, (233, 196, 106))):
        paint.rectangle((0, top, 256, 256), fill=(*color, 255))
    image = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    ImageDraw.Draw(image).rounded_rectangle((4, 4, 252, 252), radius=56, fill=(9, 11, 28, 255))
    image.paste(liquid, (0, 0), mask)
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
        "--collect-all", "vosk", "--collect-all", "webview",
        "--collect-all", "faster_whisper", "--collect-all", "ctranslate2", "--collect-all", "piper_tts",
        "--collect-all", "onnxruntime", "--collect-submodules", "nova",
        "--add-data", f"{ROOT / 'nova' / 'ui' / 'web'};nova/ui/web",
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
