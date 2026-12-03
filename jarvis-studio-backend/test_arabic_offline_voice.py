"""Offline Arabic voice routing (his Dec 4 decision): online Arabic stays
edge-tts Shakir; offline Arabic speaks the bundled ar_JO-kareem Piper voice
instead of going silent — and never an English offline voice."""

import asyncio
import unittest
from unittest import mock

from tts import tts_engine
from tts.tts_engine import TTSEngine, _PIPER_VOICE_AR


def _engine(backend: str = "piper") -> TTSEngine:
    with mock.patch.object(tts_engine, "_load_cfg", return_value={"tts": backend}):
        eng = TTSEngine()
    eng._play_file = mock.AsyncMock()
    return eng


class OfflineArabicRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_offline_arabic_speaks_kareem_when_present(self):
        eng = _engine("edge-tts")
        with mock.patch.object(tts_engine, "_has_internet", return_value=False), \
             mock.patch.object(tts_engine, "piper_voice_present", return_value=True), \
             mock.patch.object(eng, "_speak_piper", new=mock.AsyncMock()) as piper:
            await eng.speak("ازيك يا قائد")
        piper.assert_awaited_once()

    async def test_offline_arabic_without_kareem_stays_silent(self):
        eng = _engine("edge-tts")
        with mock.patch.object(tts_engine, "_has_internet", return_value=False), \
             mock.patch.object(tts_engine, "piper_voice_present", return_value=False), \
             mock.patch.object(eng, "_speak_piper", new=mock.AsyncMock()) as piper, \
             mock.patch.object(eng, "_speak_pyttsx3", new=mock.AsyncMock()) as pyttsx3:
            await eng.speak("ازيك يا قائد")
        piper.assert_not_awaited()
        pyttsx3.assert_not_awaited()

    async def test_online_arabic_still_prefers_shakir(self):
        eng = _engine("piper")
        with mock.patch.object(tts_engine, "_has_internet", return_value=True), \
             mock.patch.object(eng, "_speak_edge", new=mock.AsyncMock()) as edge, \
             mock.patch.object(eng, "_speak_piper", new=mock.AsyncMock()) as piper:
            await eng.speak("ازيك يا قائد")
        edge.assert_awaited_once()
        piper.assert_not_awaited()

    async def test_spent_cloud_arabic_falls_back_to_kareem(self):
        eng = _engine("edge-tts")
        with mock.patch.object(tts_engine, "_has_internet", return_value=True), \
             mock.patch.object(tts_engine, "piper_voice_present", return_value=True), \
             mock.patch.object(eng, "_speak_edge",
                               new=mock.AsyncMock(side_effect=OSError("boom"))), \
             mock.patch.object(eng, "_speak_piper", new=mock.AsyncMock()) as piper:
            await eng.speak("ازيك يا قائد")
        piper.assert_awaited_once()

    async def test_spent_cloud_arabic_never_uses_english_voice(self):
        eng = _engine("edge-tts")
        with mock.patch.object(tts_engine, "_has_internet", return_value=True), \
             mock.patch.object(tts_engine, "piper_voice_present", return_value=False), \
             mock.patch.object(eng, "_speak_edge",
                               new=mock.AsyncMock(side_effect=OSError("boom"))), \
             mock.patch.object(eng, "_speak_piper", new=mock.AsyncMock()) as piper, \
             mock.patch.object(eng, "_speak_pyttsx3", new=mock.AsyncMock()) as pyttsx3:
            await eng.speak("ازيك يا قائد")
        piper.assert_not_awaited()
        pyttsx3.assert_not_awaited()


class PiperVoiceSelectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_arabic_text_loads_the_arabic_voice(self):
        eng = _engine("piper")
        captured = []

        def fake_ensure(name=None):
            captured.append(name)
            voice = mock.Mock()
            def synth(text, w):
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(22050)
                w.writeframes(b"\x00" * 8)
            voice.synthesize_wav = synth
            return voice

        with mock.patch.object(tts_engine, "piper_voice_present", return_value=True), \
             mock.patch.object(eng, "_ensure_piper", side_effect=fake_ensure):
            await eng._speak_piper("ازيك يا قائد")
        self.assertEqual(captured, [_PIPER_VOICE_AR])

    async def test_english_text_keeps_the_configured_voice(self):
        eng = _engine("piper")
        captured = []

        def fake_ensure(name=None):
            captured.append(name)
            voice = mock.Mock()
            def synth(text, w):
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(22050)
                w.writeframes(b"\x00" * 8)
            voice.synthesize_wav = synth
            return voice

        with mock.patch.object(tts_engine, "piper_voice_present", return_value=True), \
             mock.patch.object(eng, "_ensure_piper", side_effect=fake_ensure):
            await eng._speak_piper("At your service.")
        self.assertEqual(captured, [None])


class PrefetchParityTests(unittest.TestCase):
    def test_build_prefetches_both_voices(self):
        import importlib.util
        from pathlib import Path
        script = Path(__file__).resolve().parent.parent / "scripts" / "prefetch_preload_assets.py"
        spec = importlib.util.spec_from_file_location("prefetch_preload_assets", script)
        prefetch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(prefetch)
        self.assertIn("en_GB-alan-medium", prefetch._PIPER_VOICES)
        self.assertIn(_PIPER_VOICE_AR, prefetch._PIPER_VOICES)


if __name__ == "__main__":
    unittest.main()
