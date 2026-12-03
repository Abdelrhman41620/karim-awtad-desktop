"""The saved Groq preference never schedules local transcription inference."""

import unittest
from unittest import mock
import main
from llm import groq_bridge as gb


class VoiceStartupTests(unittest.TestCase):
    def test_groq_preference_does_not_silently_become_local_without_a_key(self):
        with mock.patch.object(gb, "_config", {"stt": "groq"}), \
             mock.patch.object(gb, "_api_key", ""):
            self.assertEqual(gb.get_stt(), "groq")

    def _schedule(self, mode):
        scheduled = []
        local = mock.Mock(return_value="local-job")
        speech = mock.Mock(return_value="tts-job")
        set_mode = mock.Mock()
        with mock.patch.object(main, "get_stt", return_value=mode), \
             mock.patch.object(main, "set_transcriber_stt", set_mode), \
             mock.patch.object(main, "preload_whisper", local), \
             mock.patch.object(main, "_tts", mock.Mock(preload=speech)), \
             mock.patch.object(main, "_track_task", side_effect=lambda job, label: scheduled.append(label)):
            main._schedule_voice_preloads()
        return local, speech, set_mode, scheduled

    def test_groq_startup_preloads_voice_but_never_local_whisper(self):
        local, speech, mode, scheduled = self._schedule("groq")
        local.assert_not_called()
        speech.assert_called_once()
        mode.assert_called_once_with("groq")
        self.assertEqual(scheduled, ["tts preload"])

    def test_legacy_local_preference_cannot_schedule_local_whisper(self):
        local, _, mode, scheduled = self._schedule("local")
        local.assert_not_called()
        mode.assert_called_once_with("groq")
        self.assertEqual(scheduled, ["tts preload"])


class StartupClipLanguageTests(unittest.IsolatedAsyncioTestCase):
    """His Dec 4 choice: the Arabic startup clips play first, English as fallback."""

    async def _chosen_clip(self, available):
        asked = []

        def fake_startup_clip(name):
            asked.append(name)
            return available.get(name)

        with mock.patch.object(main, "_startup_clip", side_effect=fake_startup_clip), \
             mock.patch.object(main, "_tts", None):   # path resolution happens before playback
            await main._play_startup_clip("greeting_en.mp3")
        return asked

    async def test_arabic_clip_is_tried_first(self):
        asked = await self._chosen_clip({"greeting_ar.mp3": "/x/greeting_ar.mp3"})
        self.assertEqual(asked, ["greeting_ar.mp3"])

    async def test_english_clip_is_the_fallback(self):
        asked = await self._chosen_clip({"greeting_en.mp3": "/x/greeting_en.mp3"})
        self.assertEqual(asked, ["greeting_ar.mp3", "greeting_en.mp3"])

    async def test_both_arabic_clips_are_committed_and_nonempty(self):
        from pathlib import Path
        clips = Path(__file__).resolve().parent / "startup-audio"
        for name in ("greeting_ar.mp3", "connecting_ar.mp3"):
            with self.subTest(name=name):
                self.assertGreater((clips / name).stat().st_size, 10_000)


if __name__ == "__main__":
    unittest.main()
