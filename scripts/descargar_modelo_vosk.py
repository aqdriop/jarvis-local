"""Descarga explícita del modelo Vosk en español (unos 39 MB) desde alphacephei.com.

Uso:  python scripts/descargar_modelo_vosk.py [carpeta_destino]
Es el único script del proyecto que descarga algo y solo se ejecuta si tú lo lanzas.
"""

import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

NAME = "vosk-model-small-es-0.42"
URL = f"https://alphacephei.com/vosk/models/{NAME}.zip"


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "models"
    final = target / NAME
    if (final / "am" / "final.mdl").is_file():
        print(f"El modelo ya está en {final}")
        return 0
    target.mkdir(parents=True, exist_ok=True)
    print(f"Descargando {URL}")
    with tempfile.TemporaryDirectory() as temporary:
        archive = Path(temporary) / "modelo.zip"
        urllib.request.urlretrieve(URL, archive)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(target)  # extractall ya sanea rutas «..»
    if not (final / "am" / "final.mdl").is_file():
        print("La descarga no contiene el modelo esperado.", file=sys.stderr)
        return 1
    print(f"Modelo instalado en {final}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
