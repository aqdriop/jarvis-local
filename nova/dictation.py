"""Dictado: añade lo oído al texto y entiende las correcciones por voz.

Las órdenes de corrección tienen que ser la frase completa y, cuando nombran una
palabra, esa palabra tiene que estar ya dictada; así «cambia la foto» se escribe
tal cual en lugar de borrar nada.
"""

from __future__ import annotations

import re

from .rules import normalize

MAX_LENGTH = 2000

_CLEAR = re.compile(r"(borra|borrar|elimina) (todo|el dictado|todo el dictado)")
_LAST = re.compile(r"(borra|borrar|quita|quitar|elimina) (la )?ultima( palabra)?")
_REMOVE = re.compile(r"(borra|borrar|quita|quitar|elimina) la palabra (.+)")
_SELECT = re.compile(r"(selecciona|seleccionar|marca) (la palabra )?(.+)")
_REPLACE = re.compile(r"(cambia|cambiar|corrige|corregir|sustituye) (la palabra )?(.+?) por (.+)")
_SELECTED = re.compile(r"(borra|borrar|quitala|borrala|eliminala)")


def _find(words: list[str], wanted: str) -> tuple[int, int] | None:
    """Última aparición de ``wanted`` (una o varias palabras) como (inicio, longitud)."""
    target = normalize(wanted).split()
    plain = [normalize(w) for w in words]
    for start in range(len(plain) - len(target), -1, -1):
        if target and plain[start:start + len(target)] == target:
            return start, len(target)
    return None


def apply(text: str, heard: str, selected: int | None = None) -> dict:
    """Devuelve ``{"text", "selected", "note"}`` tras oír ``heard``."""
    words, spoken = text.split(), heard.split()
    plain = normalize(heard)
    if selected is not None and not 0 <= selected < len(words):
        selected = None

    def result(new_words: list[str], note: str = "", choose: int | None = None) -> dict:
        return {"text": " ".join(new_words)[:MAX_LENGTH], "selected": choose, "note": note}

    if not spoken:
        return result(words, choose=selected)
    if selected is not None and _SELECTED.fullmatch(plain):
        return result(words[:selected] + words[selected + 1:], f"Borrada «{words[selected]}»")
    if words and _CLEAR.fullmatch(plain):
        return result([], "Dictado borrado")
    if words and _LAST.fullmatch(plain):
        return result(words[:-1], f"Borrada «{words[-1]}»")
    if (match := _REMOVE.fullmatch(plain)) and (found := _find(words, match.group(2))):
        start, size = found
        return result(words[:start] + words[start + size:], f"Borrada «{' '.join(words[start:start + size])}»")
    if (match := _REPLACE.fullmatch(plain)) and (found := _find(words, match.group(3))):
        start, size = found
        # La parte nueva se toma de lo oído, para conservar tildes y eñes.
        new = spoken[len(spoken) - len(match.group(4).split()):]
        return result(words[:start] + new + words[start + size:],
                      f"Cambiada «{' '.join(words[start:start + size])}» por «{' '.join(new)}»")
    if (match := _SELECT.fullmatch(plain)) and (found := _find(words, match.group(3))):
        return result(words, f"Seleccionada «{words[found[0]]}»: di la palabra correcta", found[0])
    if selected is not None:
        return result(words[:selected] + spoken + words[selected + 1:],
                      f"Cambiada «{words[selected]}» por «{heard}»")
    return result(words + spoken)
