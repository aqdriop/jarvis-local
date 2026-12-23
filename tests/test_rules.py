import unittest

from nova.config_manager import DEFAULT_CONFIG
from nova.rules import RuleEngine, extract_url, spanish_number


class RuleEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = RuleEngine(DEFAULT_CONFIG)

    def check(self, text, action, target="", value=None):
        intent = self.engine.parse(text)
        self.assertIsNotNone(intent, text)
        self.assertEqual((intent.action, intent.value), (action, value), text)
        if action != "clarify":
            self.assertEqual(intent.target, target, text)

    def test_open_apps_and_webs(self):
        self.check("abre VS Code", "open_app", "vscode")
        self.check("Nova, ábreme el Bloc de notas, por favor", "open_app", "bloc_de_notas")
        self.check("¿Puedes abrir Roblox Studio?", "open_app", "roblox_studio")
        self.check("abre roblox", "open_web", "https://www.roblox.com")
        self.check("abre youtube", "open_web", "https://www.youtube.com")
        self.check("abre la web github.com/ollama", "open_web", "https://github.com/ollama")
        self.check("ve a wikipedia punto org", "open_web", "https://wikipedia.org")

    def test_search_keeps_accents(self):
        self.check("busca canción de José en YouTube", "search_youtube", "canción de José")
        self.check("Nova busca en google el tiempo en Córdoba", "search_google", "el tiempo en Córdoba")

    def test_volume_including_spoken_numbers(self):
        self.check("sube el volumen", "volume_up")
        self.check("sube el volumen un poco", "volume_up")
        self.check("baja el volumen en veinte", "volume_down", value=20)
        self.check("pon el volumen al cuarenta y cinco por ciento", "volume_set", value=45)
        self.check("pon el volumen al 70%", "volume_set", value=70)
        self.check("sube el volumen al máximo", "volume_set", value=100)
        self.check("silencia", "mute")
        self.check("quita el silencio", "unmute")
        self.check("activa el sonido", "unmute")
        self.check("pone el volumen al cuarenta", "volume_set", value=40)
        self.check("bloquea al equipo", "lock")
        self.check("pon el volumen al doscientos", "clarify")

    def test_system_commands(self):
        for text in ("toma una captura", "haz una captura de pantalla", "captura de pantalla", "captura la pantalla"):
            self.check(text, "screenshot")
        self.check("bloquea el equipo", "lock")
        self.check("cancela", "cancel")

    def test_close(self):
        self.check("cierra la ventana", "close_window")
        self.check("cierra VS Code", "close_window", "vscode")
        self.check("cierra Informe Anual", "close_window", "Informe Anual")
        self.check("cierra", "clarify")
        self.check("cierra todo", "clarify")
        self.check("apaga el equipo", "clarify")

    def test_macros(self):
        self.check("ejecuta la macro nota de prueba", "run_macro", "nota_de_prueba")
        self.check("macro publicar", "run_macro", "roblox_publicar")
        self.check("ejecuta la macro", "clarify")

    def test_negations_and_questions_never_execute(self):
        self.check("no abras youtube", "clarify")
        self.check("no bloquees el equipo", "clarify")
        for text in ("cómo abro youtube", "qué es el volumen", "explícame cómo se cierra un programa en C",
                     "cuéntame un chiste", "inicia una conversación conmigo"):
            self.assertIsNone(self.engine.parse(text), text)

    def test_unknown_or_dangerous_targets_ask_instead(self):
        for text in ("abre photoshop", "abre virus.exe", "abre", "abre youtube y sube el volumen"):
            self.check(text, "clarify")

    def test_helpers(self):
        self.assertEqual(spanish_number("noventa y nueve"), 99)
        self.assertIsNone(spanish_number("muchísimo"))
        self.assertIsNone(extract_url("informe.pdf"))
        self.assertIsNone(extract_url("file:///C:/Windows"))
        self.assertEqual(extract_url("http://localhost:8000"), "http://localhost:8000")


if __name__ == "__main__":
    unittest.main()
