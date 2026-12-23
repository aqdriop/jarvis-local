"""Lanzador sin consola (``pythonw main.pyw``)."""

import os
import sys
from pathlib import Path

ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

# Con pythonw no hay salida estándar y algunas librerías fallan al escribir en ella.
if sys.stdout is None or sys.stderr is None:
    sink = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or sink
    sys.stderr = sys.stderr or sink

from main import main  # noqa: E402

raise SystemExit(main())
