import copy
import json
import unittest
from pathlib import Path

from nova.config_manager import (CONFIG_PATH, DEFAULT_CONFIG, ConfigError, ConfigManager, is_loopback_url,
                                 validate_config)
from nova.history import History
from tests.helpers import temp_config


class ConfigTests(unittest.TestCase):
    def test_shipped_config_is_valid(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(validate_config(data), [])
        self.assertEqual(data["ollama"]["modelo"], "qwen2.5:1.5b")

    def test_save_is_persistent(self):
        manager = temp_config(self)
        manager.set_value("ollama", "modelo", "llama3.2:1b")
        self.assertEqual(ConfigManager(manager.path).section("ollama")["modelo"], "llama3.2:1b")

    def test_missing_keys_are_completed_without_restoring_deleted_items(self):
        manager = temp_config(self)
        data = manager.snapshot()
        del data["voz"]["volumen"]
        data["macros"] = {}
        manager.path.write_text(json.dumps(data), encoding="utf-8")
        loaded = ConfigManager(manager.path)
        self.assertEqual(loaded.section("voz")["volumen"], 0.9)
        self.assertEqual(loaded.section("macros"), {})

    def test_broken_file_is_backed_up_and_preserved(self):
        manager = temp_config(self)
        manager.path.write_text("{ esto no es json", encoding="utf-8")
        loaded = ConfigManager(manager.path)
        self.assertTrue(loaded.warnings)
        self.assertEqual(manager.path.read_text(encoding="utf-8"), "{ esto no es json")
        self.assertTrue(list(Path(manager.path.parent).glob("config.invalido-*.json")))

    def test_remote_ollama_is_rejected(self):
        for url in ("http://example.com:11434", "http://192.168.1.10:11434", "https://localhost:11434",
                    "http://localhost.evil.com", "http://localhost@evil.com"):
            self.assertFalse(is_loopback_url(url), url)
        data = copy.deepcopy(DEFAULT_CONFIG)
        data["ollama"]["url"] = "http://example.com"
        with self.assertRaises(ConfigError):
            temp_config(self).save(data)

    def test_wrong_types_are_reported(self):
        data = copy.deepcopy(DEFAULT_CONFIG)
        data["voz"]["volumen"] = "alto"
        data["voz"]["escucha_continua"] = "no"
        data["webs"]["google"]["url"] = "file:///etc"
        self.assertEqual(len(validate_config(data)), 3)


class HistoryTests(unittest.TestCase):
    def test_persistent_and_newest_first(self):
        path = temp_config(self).path.parent / "h.jsonl"
        History(path).add("uno", "bien")
        History(path).add("dos", "mal", "error")
        with path.open("a", encoding="utf-8") as handle:
            handle.write("línea dañada\n")
        self.assertEqual([e["comando"] for e in History(path).entries()], ["dos", "uno"])
        History(path).clear()
        self.assertEqual(History(path).entries(), [])


if __name__ == "__main__":
    unittest.main()
