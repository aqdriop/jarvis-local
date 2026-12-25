"""Aviso de nueva versión. Solo lee la lista pública de versiones de GitHub; no envía nada tuyo."""
from __future__ import annotations

import json
import re
import urllib.request

REPO = "aqdriop/jarvis-local"
PAGINA = f"https://github.com/{REPO}/releases"


def numero(texto: str) -> tuple[int, int, int] | None:
    """«v1.1.0-beta.1» -> (1, 1, 0). La etiqueta beta no cuenta: la versión numérica sí."""
    found = re.match(r"v?(\d+)\.(\d+)\.(\d+)", str(texto or "").strip())
    return tuple(int(x) for x in found.groups()) if found else None


def nueva_version(actual: str, releases: list[dict]) -> dict | None:
    """La versión publicada más alta si es mayor que la instalada; si no, None."""
    current = numero(actual)
    best = None
    for release in releases:
        if release.get("draft"):
            continue
        version = numero(release.get("tag_name", ""))
        if version and current and version > current and (best is None or version > best[0]):
            best = (version, release)
    if best is None:
        return None
    release = best[1]
    return {"version": release["tag_name"], "url": release.get("html_url") or PAGINA,
            "beta": bool(release.get("prerelease"))}


def publicadas(timeout: float = 5) -> list[dict]:
    request = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases?per_page=10",
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "NovaAI"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    return data if isinstance(data, list) else []
