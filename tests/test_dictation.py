import unittest

from nova.dictation import apply


def say(*phrases):
    state = {"text": "", "selected": None}
    for phrase in phrases:
        state = apply(state["text"], phrase, state["selected"])
    return state


class DictationTests(unittest.TestCase):
    def test_words_said_one_by_one_add_up(self):
        self.assertEqual(say("hola", "amigo", "qué tal")["text"], "hola amigo qué tal")

    def test_voice_corrections(self):
        self.assertEqual(say("hola amigo", "borra la última palabra")["text"], "hola")
        self.assertEqual(say("hola amigo mío", "borra la palabra amigo")["text"], "hola mío")
        self.assertEqual(say("voy a casa hoy", "cambia casa por caña")["text"], "voy a caña hoy")
        self.assertEqual(say("el niño come", "corrige el niño por la niña")["text"], "la niña come")
        self.assertEqual(say("hola amigo", "borrar todo")["text"], "")

    def test_select_then_say_or_delete(self):
        chosen = say("hola amigo mío", "selecciona la palabra amigo")
        self.assertEqual(chosen["selected"], 1)
        self.assertEqual(apply(chosen["text"], "primo", 1)["text"], "hola primo mío")
        self.assertEqual(apply(chosen["text"], "bórrala", 1)["text"], "hola mío")

    def test_ordinary_sentences_are_not_treated_as_corrections(self):
        for phrase in ("cambia la foto por otra", "borra la palabra perro", "selecciona todos", "borra la carpeta"):
            self.assertEqual(say("mira", phrase)["text"], f"mira {phrase}")

    def test_corrections_in_the_other_languages(self):
        cases = {
            "en": ("the cat sleeps", "change cat to hat", "delete the last word", "delete everything", "the hat"),
            "de": ("das Haus ist groß", "ersetze Haus durch Boot", "lösche das letzte Wort", "alles löschen",
                   "das Boot ist"),
            "fr": ("le chat dort", "remplace chat par chien", "efface le dernier mot", "efface tout", "le chien"),
        }
        for language, (text, replace, last, clear, expected) in cases.items():
            state = apply(text, replace, None, language)
            state = apply(state["text"], last, None, language)
            self.assertEqual(state["text"], expected, language)
            self.assertEqual(apply(state["text"], clear, None, language)["text"], "", language)
        chosen = apply("der Hund bellt", "markiere das Wort Hund", None, "de")
        self.assertEqual(chosen["selected"], 1)
        self.assertEqual(apply(chosen["text"], "lösche es", 1, "de")["text"], "der bellt")

    def test_bad_selection_is_ignored(self):
        self.assertEqual(apply("hola", "amigo", 7)["text"], "hola amigo")


if __name__ == "__main__":
    unittest.main()
