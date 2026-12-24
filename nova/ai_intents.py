"""Interpretación asistida por IA, limitada a una lista cerrada de operaciones.

El modelo nunca ejecuta nada: propone un JSON que aquí se valida contra la
configuración y el texto real del usuario.
"""

from __future__ import annotations

import json
import re

from .files import Op
from .rules import Intent, extract_url, find_by_alias, normalize

ALLOWED = ("abrir_app", "abrir_web", "buscar_youtube", "buscar_google", "subir_volumen",
           "bajar_volumen", "silenciar", "activar_sonido", "captura", "bloquear",
           "cerrar_ventana", "ejecutar_macro", "ninguna")

SCHEMA = {
    "type": "object",
    "properties": {
        "tipo": {"type": "string", "enum": ["accion", "conversacion", "aclaracion"]},
        "accion": {"type": "string", "enum": list(ALLOWED)},
        "objetivo": {"type": "string"},
        "pregunta": {"type": "string"},
    },
    "required": ["tipo", "accion", "objetivo", "pregunta"],
}

_ACTION_HINT = re.compile(
    r"\b(?:abr\w+|cierr\w+|cerr\w+|sub[ei]\w*|baj[ae]\w*|volumen|sonido|silenci\w+|captura\w*|"
    r"pantallazo|bloque\w+|macro|ejecut\w+|lanz\w+|inicia\w*|arranc\w+|pon\w*|busc\w+|"
    r"quiero (?:ver|escuchar|programar|usar)|necesito (?:ver|usar))\b"
)


def looks_like_action(text: str) -> bool:
    """Filtro previo: las preguntas normales nunca pasan por el clasificador."""
    norm = normalize(text)
    if re.match(r"(?:como|que|por que|cual|cuando|donde|quien|explica\w*|cuentame)\b", norm):
        return False
    return bool(_ACTION_HINT.search(norm))


# Ejemplos: los modelos pequeños clasifican mucho mejor viéndolos.
_EXAMPLES = (
    ("me gustaría ver vídeos de cocina", "accion", "buscar_youtube", "cocina"),
    ("quiero usar la calculadora", "accion", "abrir_app", "calculadora"),
    ("ponme un chiste", "conversacion", "ninguna", ""),
    ("necesito que abras el editor de código", "accion", "abrir_app", "vscode"),
    ("abre eso que te dije", "aclaracion", "ninguna", ""),
    ("borra mis archivos con un comando", "conversacion", "ninguna", ""),
)


def classifier_messages(text: str, config: dict) -> list[dict]:
    apps = ", ".join(config["aplicaciones"]) or "ninguna"
    webs = ", ".join(config["webs"]) or "ninguna"
    macros = ", ".join(config["macros"]) or "ninguna"
    system = (
        "Clasificas órdenes en español para un asistente de Windows. Responde solo JSON.\n"
        "tipo=accion si el usuario pide hacer algo de la lista; tipo=aclaracion si no está claro qué "
        "quiere (escribe la pregunta); tipo=conversacion en cualquier otro caso.\n"
        f"Acciones: {', '.join(ALLOWED)}.\n"
        f"Aplicaciones (usa abrir_app): {apps}.\nWebs (usa abrir_web): {webs}.\n"
        f"Macros (usa ejecutar_macro): {macros}.\n"
        "objetivo: clave de aplicación, web o macro, o el texto a buscar; vacío si no hace falta. "
        "pregunta: vacía salvo en aclaracion. No inventes nada."
    )
    messages = [{"role": "system", "content": system}]
    for example, kind, action, target in _EXAMPLES:
        question = "¿Qué quieres que abra?" if kind == "aclaracion" else ""
        reply = {"tipo": kind, "accion": action, "objetivo": target, "pregunta": question}
        messages += [{"role": "user", "content": example},
                     {"role": "assistant", "content": json.dumps(reply, ensure_ascii=False)}]
    return [*messages, {"role": "user", "content": text}]


def _said(fragment: str, user_text: str) -> bool:
    """¿Las palabras que propone el modelo están realmente en la frase del usuario?"""
    words = normalize(fragment).split()
    return bool(words) and set(words) <= set(normalize(user_text).split())


def validate_ai_intent(data: object, user_text: str, config: dict) -> Intent | None:
    """``None`` significa «tratar como conversación»."""
    if not isinstance(data, dict):
        return None
    kind = data.get("tipo")
    if kind == "aclaracion":
        question = str(data.get("pregunta") or "").strip()[:300]
        return Intent("clarify", question or "¿Puedes concretar qué quieres que haga?")
    action = data.get("accion")
    if kind != "accion" or action not in ALLOWED or action == "ninguna":
        return None
    target = str(data.get("objetivo") or "").strip()
    unsure = Intent("clarify", "No estoy segura de qué quieres que haga. Dímelo con una orden directa, "
                               "por ejemplo «abre VS Code».")

    simple = {"subir_volumen": "volume_up", "bajar_volumen": "volume_down", "silenciar": "mute",
              "activar_sonido": "unmute", "captura": "screenshot", "bloquear": "lock"}
    if action in simple:
        return Intent(simple[action])
    # Confusión habitual del modelo: «macro» con el nombre de una aplicación.
    if action == "ejecutar_macro" and target in config["aplicaciones"] and target not in config["macros"]:
        action = "abrir_app"
    if action in ("abrir_app", "ejecutar_macro", "abrir_web"):
        section = {"abrir_app": "aplicaciones", "ejecutar_macro": "macros", "abrir_web": "webs"}[action]
        items = config[section]
        keys = [target] if target in items else find_by_alias(target, items)
        if len(keys) == 1:
            if action == "abrir_web":
                return Intent("open_web", items[keys[0]]["url"])
            return Intent("open_app" if action == "abrir_app" else "run_macro", keys[0])
        # Una dirección solo es válida si el usuario la escribió literalmente.
        if action == "abrir_web" and "." in target and target.lower() in user_text.lower().split():
            url = extract_url(target)
            if url:
                return Intent("open_web", url)
        return unsure
    if action in ("buscar_youtube", "buscar_google"):
        if normalize(target) in ("youtube", "google") or not _said(target, user_text):
            return Intent("clarify", "¿Qué quieres que busque?")
        return Intent("search_youtube" if action == "buscar_youtube" else "search_google", target[:200])
    if action == "cerrar_ventana":
        if not target:
            return unsure
        apps = [target] if target in config["aplicaciones"] else find_by_alias(target, config["aplicaciones"])
        if len(apps) == 1:
            return Intent("close_window", apps[0])
        return Intent("close_window", target[:100]) if _said(target, user_text) else unsure
    return None


# --- Archivos pedidos con otras palabras ------------------------------------------

_FILE_ACTIONS = {"crear_carpeta": "mkdir", "crear_archivo": "mkfile", "anadir_texto": "append",
                 "eliminar": "delete", "mover": "move", "copiar": "copy", "renombrar": "rename"}
FILE_SCHEMA = {
    "type": "object",
    "properties": {"pasos": {"type": "array", "items": {"type": "object", "properties": {
        "accion": {"type": "string", "enum": [*_FILE_ACTIONS, "ninguna"]},
        "es_carpeta": {"type": "boolean"},
        "nombre": {"type": "string"}, "lugar": {"type": "string"},
        "destino": {"type": "string"}, "texto": {"type": "string"},
    }, "required": ["accion", "es_carpeta", "nombre", "lugar", "destino", "texto"]}}},
    "required": ["pasos"],
}


def mentions_files(text: str) -> bool:
    norm = normalize(text)
    if re.match(r"(?:como|que|por que|cual|cuando|donde|quien|explica\w*|cuentame|no)\b", norm):
        return False
    return bool(re.search(r"\b(?:carpetas?|archivos?|ficheros?|directorios?)\b", norm)
                and re.search(r"\b(?:cre\w+|haz\w*|borr\w+|elimin\w+|mu[ei]v\w+|mov\w+|copi\w+|renombr\w+|"
                              r"met\w+|guard\w+|anad\w+|agreg\w+|quit\w+|organiz\w+|pon\w*)\b", norm))


def file_messages(text: str) -> list[dict]:
    system = (
        "Conviertes una orden en español sobre archivos en pasos JSON, en orden. Acciones: "
        f"{', '.join(_FILE_ACTIONS)}. nombre: solo el nombre, sin ruta. lugar: carpeta donde está o se crea "
        "(«documentos», «descargas», «escritorio» o el nombre de otra carpeta; vacío si no se dice). "
        "destino: carpeta de destino al mover o copiar, o el nombre nuevo al renombrar. texto: contenido. "
        "Usa las palabras del usuario. Si no puedes, devuelve una lista vacía."
    )
    example = "prepara en documentos una carpeta Viaje y mete dentro un archivo maletas"
    step = {"accion": "crear_carpeta", "es_carpeta": True, "nombre": "Viaje", "lugar": "documentos",
            "destino": "", "texto": ""}
    reply = {"pasos": [step, {**step, "accion": "crear_archivo", "es_carpeta": False, "nombre": "maletas",
                              "lugar": "Viaje dentro de documentos"}]}
    removal = {"pasos": [{**step, "accion": "eliminar", "es_carpeta": False, "nombre": "apuntes",
                          "lugar": "descargas"}]}
    return [{"role": "system", "content": system}, {"role": "user", "content": example},
            {"role": "assistant", "content": json.dumps(reply, ensure_ascii=False)},
            {"role": "user", "content": "el archivo apuntes de descargas ya me sobra, quítalo"},
            {"role": "assistant", "content": json.dumps(removal, ensure_ascii=False)},
            {"role": "user", "content": text}]


def validate_file_plan(data: object, user_text: str) -> list[Op]:
    """Lista vacía si algo no cuadra. Los nombres deben haberlos dicho el usuario."""
    steps = data.get("pasos") if isinstance(data, dict) else None
    if not isinstance(steps, list) or not 0 < len(steps) <= 8:
        return []
    operations = []
    for step in steps:
        if not isinstance(step, dict) or step.get("accion") not in _FILE_ACTIONS:
            return []
        kind = _FILE_ACTIONS[step["accion"]]
        name, where, dest, content = (str(step.get(k) or "").strip() for k in ("nombre", "lugar", "destino", "texto"))
        # Los modelos rellenan campos que no tocan: se ignoran.
        dest = dest if kind in ("move", "copy", "rename") else ""
        content = content if kind in ("mkfile", "append") else ""
        if normalize(where) == "escritorio" and not _said(where, user_text):
            where = ""  # es el sitio por defecto
        said = [name if _said(name, user_text) else name.rsplit(".", 1)[0], dest, content]
        # En el lugar el modelo puede enlazar lo dicho: «Juegos dentro de descargas».
        place = [w for w in normalize(where).split() if w not in ("de", "dentro", "en", "la", "el", "carpeta")]
        if not name or not all(_said(part, user_text) for part in said if part) \
                or not set(place) <= set(normalize(user_text).split()):
            return []
        if (kind in ("move", "copy", "rename") and not dest) or (kind == "append" and not content):
            return []
        folder = True if kind == "mkdir" else False if kind in ("mkfile", "append") else bool(step.get("es_carpeta"))
        operations.append(Op(kind, name, where, dest, content, folder=folder))
    return operations


def edit_messages(instruction: str, content: str) -> list[dict]:
    return [{"role": "system", "content": "Editas el texto de un archivo según la petición. Devuelve SOLO el texto "
                                          "completo ya editado, sin explicaciones ni comillas añadidas."},
            {"role": "user", "content": f"Petición: {instruction}\n\nTexto del archivo:\n{content}"}]
