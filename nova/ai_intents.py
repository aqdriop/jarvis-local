"""Interpretación asistida por IA, limitada a una lista cerrada de operaciones.

El modelo nunca ejecuta nada: propone un JSON que aquí se valida contra la
configuración y el texto real del usuario.
"""

from __future__ import annotations

import json
import re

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
