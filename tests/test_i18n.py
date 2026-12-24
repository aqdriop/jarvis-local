"""Ningún texto de los menús se queda sin traducir."""

import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "nova" / "ui" / "web"
# Marcas, símbolos, teclas y nombres que se escriben igual en todos los idiomas.
SAME = {"Nova AI", "NOVA", "Nova", "AI", "Enter", "Ctrl", "F9", "ctrl+alt+n", "datos/papelera", "English",
        "Español", "Deutsch", "Français", "ollama pull qwen2.5:3b"}


class _Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden, self.texts = 0, []

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in ("script", "svg", "style")
        if not self.hidden:
            self.texts += [v for k, v in attrs if k in ("placeholder", "title") and v]

    def handle_endtag(self, tag):
        self.hidden -= tag in ("script", "svg", "style")

    def handle_data(self, data):
        if not self.hidden:
            self.texts.append(data)


def translations() -> dict:
    source = (WEB / "textos.js").read_text(encoding="utf-8")
    return json.loads(source.split("window.NOVA_TEXTS = ")[1].rstrip(";\n"))


def used_texts() -> set[str]:
    parser = _Visible()
    parser.feed((WEB / "index.html").read_text(encoding="utf-8"))
    texts = list(parser.texts)
    for name in ("app.js", "workspace.js", "tour.js"):
        code = (WEB / name).read_text(encoding="utf-8")
        texts += re.findall(r"\bt\('((?:[^'\\]|\\.)*)'", code)
        texts += re.findall(r"(?:title|text): '([^']*)'", code)
    cleaned = {" ".join(t.split()) for t in texts}
    return {t for t in cleaned if re.search(r"[a-zA-ZáéíóúñÁÉÍÓÚÑ]{2}", t)
            and t not in SAME and not re.match(r"qwen2\.5:", t)}


class TranslationTests(unittest.TestCase):
    def test_every_menu_text_has_three_languages(self):
        data = translations()
        self.assertEqual(sorted(used_texts() - set(data)), [])
        for source, entry in data.items():
            self.assertEqual(len(entry), 3, source)
            self.assertTrue(all(entry), source)
            holes = sorted(re.findall(r"\{\d\}", source))
            for text in entry:
                self.assertEqual(sorted(re.findall(r"\{\d\}", text)), holes, source)


if __name__ == "__main__":
    unittest.main()
