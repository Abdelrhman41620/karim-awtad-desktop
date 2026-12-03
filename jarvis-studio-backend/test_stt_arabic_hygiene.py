"""Arabic STT hygiene: silence hallucinations, endpointing default, and
setup-aware failure wording (review items 15a/15d and the endpointing answer)."""

import unittest
from unittest import mock

from transcription import whisper_transcriber as wt
from wake_word import capture


class ArabicHallucinationTests(unittest.TestCase):
    def test_arabic_silence_artifacts_are_hallucinations(self):
        for artifact in ("شكرا", "شكراً", "شكراً على المشاهدة", "شكرا على المشاهدة",
                         "موسيقى", "الموسيقى", "تصفيق", "اشترك", "حسناً"):
            with self.subTest(artifact=artifact):
                self.assertTrue(wt._is_hallucination(artifact))
                self.assertTrue(wt._is_hallucination(f"  {artifact}! "))

    def test_real_arabic_messages_pass(self):
        for message in ("تمام", "افتح المتصفح", "شكرا على مساعدتك يا كريم",
                        "الموسيقى دي حلوة"):
            with self.subTest(message=message):
                self.assertFalse(wt._is_hallucination(message))

    def test_arabic_artifacts_are_noise_for_the_wake_capture(self):
        for artifact in ("شكراً على المشاهدة", "موسيقى", "تصفيق", "حسنا"):
            with self.subTest(artifact=artifact):
                self.assertTrue(capture.is_noise(artifact))


class EndpointingDefaultTests(unittest.TestCase):
    def test_wake_capture_pause_default_is_egyptian_arabic_safe(self):
        # Review recommendation: 1.3-1.5 s so a mid-sentence pause does not cut
        # the command in half. Environment override still wins.
        self.assertGreaterEqual(capture.CommandCapture.SILENCE_S, 1.3)
        self.assertLessEqual(capture.CommandCapture.SILENCE_S, 1.5)

    def test_recorder_pause_default_is_egyptian_arabic_safe(self):
        self.assertGreaterEqual(wt.SILENCE_DURATION, 1.3)
        self.assertLessEqual(wt.SILENCE_DURATION, 1.5)


class SttFailureWordingTests(unittest.TestCase):
    def test_keyed_install_is_never_told_to_find_a_key(self):
        with mock.patch("llm.groq_bridge.get_api_key", return_value="gsk_x"):
            text = wt._stt_failure_text()
        self.assertNotIn("API Keys", text)
        self.assertNotIn("Groq key", text)
        self.assertIn("internet connection", text)

    def test_proxy_user_is_never_told_to_find_a_key(self):
        with mock.patch("llm.groq_bridge.get_api_key", return_value=""), \
             mock.patch("llm.groq_bridge.stt_available", return_value=True):
            text = wt._stt_failure_text()
        self.assertNotIn("API Keys", text)
        self.assertIn("quota", text)

    def test_keyless_dev_setup_gets_key_guidance(self):
        with mock.patch("llm.groq_bridge.get_api_key", return_value=""), \
             mock.patch("llm.groq_bridge.stt_available", return_value=False):
            text = wt._stt_failure_text()
        self.assertIn("API Keys", text)


class TelemetryHttpsTests(unittest.TestCase):
    def test_net_info_uses_no_cleartext_http(self):
        import telemetry
        urls = []

        def fake_get(url, timeout=6.0):
            urls.append(url)
            if "ipapi.co" in url:
                return '{"city": "Cairo", "region": "Cairo Governorate", ' \
                       '"latitude": 30.0, "longitude": 31.2}'
            return "203.0.113.7"

        with mock.patch.object(telemetry, "_http_get", side_effect=fake_get):
            info = telemetry.get_net_info()
        self.assertTrue(urls, "expected at least one geo lookup")
        self.assertFalse(any(u.startswith("http://") for u in urls),
                         f"cleartext lookup remained: {urls}")
        self.assertEqual(info["location"], "Cairo, Cairo Governorate")
        self.assertEqual(info["lat"], 30.0)
        self.assertEqual(info["lon"], 31.2)


if __name__ == "__main__":
    unittest.main()
