"""The local model offer: fast status reads, and an installer that only runs on a yes."""

import unittest
from unittest import mock

import local_model


class TagMatchingTests(unittest.TestCase):
    def test_the_same_tag_matches(self):
        self.assertTrue(local_model._matches("qwen2.5:3b"))

    def test_a_longer_tag_suffix_still_matches(self):
        self.assertTrue(local_model._matches("qwen2.5:3b-instruct-q4_K_M"))

    def test_a_bigger_model_does_not_match(self):
        self.assertFalse(local_model._matches("qwen2.5:7b"))

    def test_another_family_does_not_match(self):
        self.assertFalse(local_model._matches("llama3.2:3b"))

    def test_an_empty_name_never_matches(self):
        self.assertFalse(local_model._matches(""))


class StatusTests(unittest.TestCase):
    def test_no_ollama_means_not_installed_and_not_ready(self):
        with mock.patch.object(local_model, "ollama_exe", return_value=""), \
             mock.patch.object(local_model, "_api", return_value=None):
            st = local_model.status()
        self.assertFalse(st["installed"])
        self.assertFalse(st["ready"])
        self.assertEqual(st["model"], local_model.MODEL)

    def test_a_pulled_model_reads_ready(self):
        tags = {"models": [{"name": "qwen2.5:3b-instruct-q4_K_M"}]}
        with mock.patch.object(local_model, "ollama_exe", return_value="C:/ollama.exe"), \
             mock.patch.object(local_model, "_api", return_value=tags):
            st = local_model.status()
        self.assertTrue(st["installed"])
        self.assertTrue(st["running"])
        self.assertTrue(st["model_present"])
        self.assertTrue(st["ready"])

    def test_ollama_without_the_model_is_not_ready(self):
        with mock.patch.object(local_model, "ollama_exe", return_value="C:/ollama.exe"), \
             mock.patch.object(local_model, "_api", return_value={"models": [{"name": "llama3.2:3b"}]}):
            st = local_model.status()
        self.assertTrue(st["installed"])
        self.assertFalse(st["model_present"])
        self.assertFalse(st["ready"])


class InstallTests(unittest.TestCase):
    def test_nothing_is_installed_off_windows(self):
        seen = []
        with mock.patch.object(local_model.os, "name", "posix"):
            ok, err = local_model._install_blocking(lambda *a, **k: seen.append(a))
        self.assertFalse(ok)
        self.assertIn("Windows", err)
        self.assertEqual(seen, [])

    def test_the_downloader_asks_for_the_official_installer(self):
        self.assertEqual(local_model.SETUP_URL, "https://ollama.com/download/OllamaSetup.exe")


if __name__ == "__main__":
    unittest.main()
