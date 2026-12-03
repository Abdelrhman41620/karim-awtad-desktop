"""Arabic speech routing and the chat fast path (Karim v0.4)."""
import unittest

from tts.tts_engine import is_arabic


class ArabicTests(unittest.TestCase):
    def test_arabic_is_detected(self):
        self.assertTrue(is_arabic("أنا سامعك يا معلم"))
        self.assertTrue(is_arabic("أيوه Karim سامعك"))

    def test_english_and_empty_are_not_arabic(self):
        self.assertFalse(is_arabic("I'm listening"))
        self.assertFalse(is_arabic("123 ..."))


if __name__ == "__main__":
    unittest.main()
