"""Informe de la verificación: publica un check run con los resultados (solo en CI)."""
import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
results: list[str] = []
failed: list[str] = []


def note(text):
    print(text, flush=True)
    results.append(str(text))


def check(name, function):
    try:
        detail = function()
        note(f"OK    {name}: {detail}")
    except Exception as exc:
        failed.append(name)
        note(f"FALLO {name}: {type(exc).__name__}: {exc}\n{traceback.format_exc()[-1500:]}")


def publish(name, summary=None, text=""):
    if not os.environ.get("GH_TOKEN"):
        return
    body = {"name": name, "head_sha": os.environ["GITHUB_SHA"], "status": "completed",
            "conclusion": "neutral",
            "output": {"title": name, "summary": (summary or "\n".join(results))[:65000] or "-",
                       "text": text[:65000]}}
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8") as handle:
        json.dump(body, handle)
    subprocess.run(["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/check-runs", "--input", handle.name],
                   check=False, stdout=subprocess.DEVNULL)


def finish(name):
    publish(name)
    sys.exit(1 if failed else 0)
