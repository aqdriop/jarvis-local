import unittest

from nova import hardware, updates


class HardwareTests(unittest.TestCase):
    def test_recommended_model_follows_memory(self):
        self.assertEqual(hardware.recomendado(32), "qwen2.5:7b")
        self.assertEqual(hardware.recomendado(16), "qwen2.5:7b")
        self.assertEqual(hardware.recomendado(12), "qwen2.5:3b")
        self.assertEqual(hardware.recomendado(8), "qwen2.5:3b")
        self.assertEqual(hardware.recomendado(4), "qwen2.5:1.5b")

    def test_unknown_memory_keeps_the_default(self):
        self.assertEqual(hardware.recomendado(0), "qwen2.5:7b")

    def test_memory_is_a_number(self):
        self.assertIsInstance(hardware.ram_gb(), float)


class UpdatesTests(unittest.TestCase):
    RELEASES = [
        {"tag_name": "v1.1.0-beta.1", "html_url": "a"},
        {"tag_name": "v1.1.1", "html_url": "b", "prerelease": False},
        {"tag_name": "v1.2.0", "html_url": "c", "draft": True},
    ]

    def test_only_a_higher_published_version_is_news(self):
        found = updates.nueva_version("1.1.0", self.RELEASES)
        self.assertEqual(found["version"], "v1.1.1")
        self.assertEqual(found["url"], "b")
        self.assertIsNone(updates.nueva_version("1.1.1", self.RELEASES))

    def test_drafts_are_ignored_and_beta_tags_compare_by_number(self):
        self.assertIsNone(updates.nueva_version("1.1.0", [{"tag_name": "v1.1.0-beta.1"}]))
        self.assertIsNone(updates.nueva_version("1.1.0", [{"tag_name": "v9.0.0", "draft": True}]))

    def test_bad_tags_do_not_crash(self):
        self.assertIsNone(updates.nueva_version("1.1.0", [{"tag_name": "nightly"}, {}]))


if __name__ == "__main__":
    unittest.main()
