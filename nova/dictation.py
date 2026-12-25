"""Dictado: añade lo oído al texto y entiende las correcciones por voz.

Las órdenes de corrección tienen que ser la frase completa y, cuando nombran una
palabra, esa palabra tiene que estar ya dictada; así «cambia la foto» se escribe
tal cual en lugar de borrar nada.
"""

from __future__ import annotations

import re

from .rules import normalize

MAX_LENGTH = 2000

# Por idioma hablado. Los textos llegan sin tildes ni signos (ver ``normalize``).
COMMANDS = {
    "es": {
        "clear": r"(borra|borrar|elimina) (todo|el dictado|todo el dictado)",
        "last": r"(borra|borrar|quita|quitar|elimina) (la )?ultima( palabra)?",
        "remove": r"(?:borra|borrar|quita|quitar|elimina) la palabra (?P<old>.+)",
        "select": r"(?:selecciona|seleccionar|marca) (?:la palabra )?(?P<old>.+)",
        "replace": r"(?:cambia|cambiar|corrige|corregir|sustituye) (?:la palabra )?(?P<old>.+?) por (?P<new>.+)",
        "selected": r"(borra|borrar|quitala|borrala|eliminala)",
    },
    "en": {
        "clear": r"(delete|clear|erase) (all|everything)",
        "last": r"(delete|remove|erase) (the )?last word",
        "remove": r"(?:delete|remove|erase) the word (?P<old>.+)",
        "select": r"select (?:the word )?(?P<old>.+)",
        "replace": r"(?:change|replace|correct) (?:the word )?(?P<old>.+?) (?:to|with|for) (?P<new>.+)",
        "selected": r"(delete|remove|erase)( it| that)?",
    },
    "de": {
        "clear": r"(alles loschen|losche alles)",
        "last": r"(?:losche|entferne) das letzte wort|letztes wort loschen",
        "remove": r"(?:losche|entferne) das wort (?P<old>.+)",
        "select": r"(?:markiere|wahle) (?:das wort )?(?P<old>.+?)(?: aus)?",
        "replace": r"(?:andere|ersetze|korrigiere) (?:das wort )?(?P<old>.+?) (?:in|durch|zu) (?P<new>.+)",
        "selected": r"(loschen|losche es|weg damit)",
    },
    "fr": {
        "clear": r"(efface|effacer|supprime) tout",
        "last": r"(efface|effacer|supprime) le dernier mot",
        "remove": r"(?:efface|effacer|supprime) le mot (?P<old>.+)",
        "select": r"(?:selectionne|selectionner) (?:le mot )?(?P<old>.+)",
        "replace": r"(?:remplace|change|corrige) (?:le mot )?(?P<old>.+?) (?:par|en) (?P<new>.+)",
        "selected": r"(efface|effacer|supprime)(?: le| la)?",
    },
}


def _find(words: list[str], wanted: str) -> tuple[int, int] | None:
    """Última aparición de ``wanted`` (una o varias palabras) como (inicio, longitud)."""
    target = normalize(wanted).split()
    plain = [normalize(w) for w in words]
    for start in range(len(plain) - len(target), -1, -1):
        if target and plain[start:start + len(target)] == target:
            return start, len(target)
    return None


def apply(text: str, heard: str, selected: int | None = None, language: str = "es") -> dict:
    """Devuelve ``{"text", "selected", "note"}`` tras oír ``heard``."""
    words, spoken = text.split(), heard.split()
    plain = normalize(heard)
    commands = COMMANDS.get(language, COMMANDS["es"])

    def said(name: str):
        return re.fullmatch(commands[name], plain)

    if selected is not None and not 0 <= selected < len(words):
        selected = None

    def result(new_words: list[str], note: str = "", choose: int | None = None) -> dict:
        return {"text": " ".join(new_words)[:MAX_LENGTH], "selected": choose, "note": note}

    if not spoken:
        return result(words, choose=selected)
    if selected is not None and said("selected"):
        return result(words[:selected] + words[selected + 1:], f"Borrada «{words[selected]}»")
    if words and said("clear"):
        return result([], "Dictado borrado")
    if words and said("last"):
        return result(words[:-1], f"Borrada «{words[-1]}»")
    if (match := said("remove")) and (found := _find(words, match.group("old"))):
        start, size = found
        return result(words[:start] + words[start + size:], f"Borrada «{' '.join(words[start:start + size])}»")
    if (match := said("replace")) and (found := _find(words, match.group("old"))):
        start, size = found
        # La parte nueva se toma de lo oído, para conservar tildes y eñes.
        new = spoken[len(spoken) - len(match.group("new").split()):]
        return result(words[:start] + new + words[start + size:],
                      f"Cambiada «{' '.join(words[start:start + size])}» por «{' '.join(new)}»")
    if (match := said("select")) and (found := _find(words, match.group("old"))):
        return result(words, f"Seleccionada «{words[found[0]]}»: di la palabra correcta", found[0])
    if selected is not None:
        return result(words[:selected] + spoken + words[selected + 1:],
                      f"Cambiada «{words[selected]}» por «{heard}»")
    return result(words + spoken)
