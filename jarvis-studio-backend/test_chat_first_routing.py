"""Chat-first routing (his Dec 4 decision + review #6): ordinary Egyptian talk
must stay talk - bounded Arabic alternatives so عليه/غيره/الدور/النتيجة/رامي no
longer fling a chat turn into action mode. Real commands still route as actions."""

import unittest

from llm import groq_bridge as gb


class FalseFriendsStayChatTests(unittest.TestCase):
    """The exact misroutes the review caught: substrings inside ordinary words."""

    def test_false_friends_are_not_actiony(self):
        for text in ("عليه الصلاة والسلام",       # علي inside عليه
                     "ده غيره كبير",               # غير inside غيره
                     "هو غيري في الشغل",           # غير inside غيري
                     "الدور التاني فاضي",          # دور inside الدور
                     "النتيجة ظهرت",               # النت inside النتيجة
                     "رامي صاحبي",                 # رام inside رامي
                     "النور طافي"):                # وطي/نور lookalikes stay talk
            with self.subTest(text=text):
                self.assertFalse(gb._ACTIONY_RE.search(text), text)
                self.assertNotEqual(gb._temperature_for(text), gb._ACTION_TEMPERATURE)

    def test_false_friends_are_chat_turns(self):
        for text in ("عليه الصلاة", "غيره كبير", "رامي صاحبي"):
            with self.subTest(text=text):
                self.assertTrue(gb._is_chat_turn(text), text)


class RealCommandsStillActionTests(unittest.TestCase):
    def test_arabic_imperatives_route_to_action(self):
        for text in ("افتح المتصفح", "اغلق التاب", "احذف الملف", "وقف الموسيقى",
                     "نزل الصوت", "علي الصوت", "سجل الشاشة", "ذكرني بكرة",
                     "ابعت رسالة", "دور على الملف", "حمل الملف ده"):
            with self.subTest(text=text):
                self.assertTrue(gb._ACTIONY_RE.search(text), text)
                self.assertEqual(gb._temperature_for(text), gb._ACTION_TEMPERATURE)
                self.assertFalse(gb._is_chat_turn(text), text)

    def test_english_imperatives_unchanged(self):
        for text in ("open the browser", "set a timer for 5 minutes",
                     "remind me tomorrow", "turn the volume up"):
            with self.subTest(text=text):
                self.assertTrue(gb._ACTIONY_RE.search(text), text)


class AmbiguousMeansConversationTests(unittest.TestCase):
    def test_ambiguous_short_talk_gets_the_chat_path(self):
        for text in ("عامل ايه يا كريم", "شكرا يا كريم", "الجو حلو قوي",
                     "قولي حاجة حلوة"):
            with self.subTest(text=text):
                self.assertTrue(gb._is_chat_turn(text), text)
                self.assertEqual(gb._temperature_for(text), gb._CHAT_TEMPERATURE)


if __name__ == "__main__":
    unittest.main()
