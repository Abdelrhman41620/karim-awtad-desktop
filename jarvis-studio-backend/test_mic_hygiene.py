"""Mic hygiene (review #13): the echo guard reads real playback state, and the
idle backoff grows but never delays a wake by more than a second."""

import sys
import types
import unittest
from unittest import mock

import main
from tts import tts_engine
from tts.tts_engine import TTSEngine


def _fake_pygame(busy_loops: int = 2):
    """A minimal pygame stand-in: playback reports busy a few times, then done."""
    pygame = types.ModuleType("pygame")
    mixer = mock.Mock(name="pygame.mixer")
    music = mock.Mock()
    state = {"left": busy_loops}
    music.get_busy.side_effect = lambda: state.__setitem__("left", state["left"] - 1) or state["left"] >= 0
    mixer.get_init.return_value = True
    mixer.music = music
    time_mod = mock.Mock()
    time_mod.wait = lambda ms: None
    pygame.mixer = mixer
    pygame.time = time_mod
    return pygame


class SpeakingFlagTests(unittest.IsolatedAsyncioTestCase):
    def _engine(self) -> TTSEngine:
        with mock.patch.object(tts_engine, "_load_cfg", return_value={"tts": "piper"}):
            return TTSEngine()

    async def test_speaking_is_true_during_playback_and_false_after(self):
        eng = self._engine()
        seen = []
        pygame = _fake_pygame()
        original_wait = pygame.time.wait
        pygame.time.wait = lambda ms: seen.append(eng.speaking) or original_wait(ms)
        self.assertFalse(eng.speaking)
        with mock.patch.dict(sys.modules, {"pygame": pygame}):
            await eng._play_file(__file__)   # content irrelevant; the mixer is fake
        self.assertTrue(seen, "playback never polled")
        self.assertTrue(all(seen), "speaking must be True for the whole playback")
        self.assertFalse(eng.speaking)

    async def test_speaking_resets_even_when_playback_raises(self):
        eng = self._engine()
        pygame = _fake_pygame()
        pygame.mixer.music.load.side_effect = RuntimeError("bad file")
        with mock.patch.dict(sys.modules, {"pygame": pygame}):
            try:
                await eng._play_file("/nonexistent.mp3")
            except Exception:
                pass
        self.assertFalse(eng.speaking)


class EchoGuardTests(unittest.TestCase):
    def test_guard_off_when_no_tts(self):
        with mock.patch.object(main, "_tts", None):
            self.assertFalse(main._echo_guard_active())

    def test_guard_follows_real_playback_state(self):
        with mock.patch.object(main, "_tts", mock.Mock(speaking=True)):
            self.assertTrue(main._echo_guard_active())
        with mock.patch.object(main, "_tts", mock.Mock(speaking=False)):
            self.assertFalse(main._echo_guard_active())


class IdleBackoffTests(unittest.TestCase):
    def test_backoff_grows_and_caps(self):
        self.assertEqual(main._idle_backoff_s(0), 0.0)
        self.assertEqual(main._idle_backoff_s(1), 0.25)
        self.assertEqual(main._idle_backoff_s(2), 0.5)
        self.assertEqual(main._idle_backoff_s(100), 1.0)

    def test_backoff_never_delays_a_wake_beyond_a_second(self):
        for cycles in (0, 1, 3, 4, 5, 40, 4000):
            self.assertLessEqual(main._idle_backoff_s(cycles), 1.0)


if __name__ == "__main__":
    unittest.main()
