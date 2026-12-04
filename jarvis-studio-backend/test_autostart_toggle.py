"""Autostart Run-key toggle (review 10c): the Settings switch persists and
applies; the startup reconcile respects the saved choice."""
import unittest
from unittest import mock

import main
from llm import groq_bridge


class AutostartSettingTests(unittest.TestCase):
    def setUp(self):
        self._saved = dict(groq_bridge._config)

    def tearDown(self):
        groq_bridge._config.clear()
        groq_bridge._config.update(self._saved)

    def test_default_is_on_to_match_existing_behavior(self):
        groq_bridge._config.pop("autostart", None)
        assert groq_bridge.get_autostart() is True

    def test_set_persists(self):
        with mock.patch.object(groq_bridge, "_save_config") as save:
            assert groq_bridge.set_autostart(False) is False
            save.assert_called_once()
        assert groq_bridge.get_autostart() is False

    def test_sysinfo_exposes_the_flag(self):
        groq_bridge._config["autostart"] = False
        assert groq_bridge.get_sysinfo()["autostart"] is False

    def test_apply_is_a_noop_off_windows(self):
        with mock.patch.object(main.sys, "platform", "linux"):
            assert main._apply_autostart(True) is False
            assert main._apply_autostart(False) is False

    def test_ensure_respects_saved_off(self):
        with mock.patch.object(main, "_apply_autostart") as apply_, \
             mock.patch.object(main, "get_autostart", return_value=False):
            main._ensure_autostart()
        apply_.assert_called_once_with(False)

    def test_env_var_still_wins(self):
        with mock.patch.dict("os.environ", {"KARIM_AUTOSTART": "0"}), \
             mock.patch.object(main, "_apply_autostart") as apply_:
            main._ensure_autostart()
        apply_.assert_not_called()


class AutostartConfigHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_set_config_applies_and_persists(self):
        with mock.patch.object(main, "_apply_autostart") as apply_, \
             mock.patch.object(groq_bridge, "_save_config"):
            await main.handle_set_config({"autostart": False})
        apply_.assert_called_once_with(False)
        assert groq_bridge._config["autostart"] is False
        groq_bridge._config.pop("autostart", None)
