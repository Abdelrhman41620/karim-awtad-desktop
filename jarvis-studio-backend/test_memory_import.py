"""Parser for dropped-in memory exports (memory_import)."""

import unittest

import memory_import


SAMPLE = """# ملف ذاكرة جيميناي — عبدالرحمن محمد
مقدمة لا تعتبر حقيقة.

## 1) الملف الشخصي
- الاسم: عبدالرحمن محمد. ساكن في القاهرة.
- بيكتب بالعامية المصرية.

## 2) القواعد والتعليمات اللي هو كتبها لجيميناي (حرفياً)
1. "افضل الردود القصيره والمفيده."
2. "Challenge every assumption."

## 10) حاجات اتلاحظت أثناء التصدير
- حسابه وصل لسقف الاستخدام وقت التصدير.

## 3) العائلة
- ماما: عيد ميلادها 14 فبراير.
"""


class ParseMarkdownTests(unittest.TestCase):
    def test_bullets_and_numbered_become_facts(self):
        facts = memory_import.parse_markdown(SAMPLE)
        self.assertIn("الاسم: عبدالرحمن محمد. ساكن في القاهرة.", facts)
        self.assertIn("ماما: عيد ميلادها 14 فبراير.", facts)
        self.assertEqual(len(facts), 5)

    def test_rules_section_gets_preference_prefix_and_unquoted(self):
        facts = memory_import.parse_markdown(SAMPLE)
        self.assertIn("قاعدة منه لمساعده الشخصي: افضل الردود القصيره والمفيده.", facts)
        self.assertIn("قاعدة منه لمساعده الشخصي: Challenge every assumption.", facts)

    def test_export_session_section_is_skipped(self):
        facts = memory_import.parse_markdown(SAMPLE)
        self.assertFalse(any("سقف الاستخدام" in f for f in facts))

    def test_preamble_before_first_heading_is_skipped(self):
        facts = memory_import.parse_markdown(SAMPLE)
        self.assertFalse(any("مقدمة" in f for f in facts))

    def test_overlong_items_split_under_cap(self):
        long_item = "- " + ("كلمة " * 120).strip()
        facts = memory_import.parse_markdown("## 1) قسم\n" + long_item)
        self.assertGreater(len(facts), 1)
        self.assertTrue(all(len(f) <= memory_import._MAX_FACT_LEN for f in facts))
        # no mid-word loss: joined parts rebuild the original words
        self.assertEqual(" ".join(facts).replace("  ", " ").count("كلمة"), 120)

    def test_empty_and_heading_only(self):
        self.assertEqual(memory_import.parse_markdown(""), [])
        self.assertEqual(memory_import.parse_markdown("## 1) قسم\nلا نقاط هنا"), [])


class ImportTextTests(unittest.TestCase):
    def test_import_counts_and_dedupes(self):
        # Redirect the fact store at a throwaway dir via a stub mem dir.
        import tempfile
        from pathlib import Path
        import memory_store

        tmp = Path(tempfile.mkdtemp())
        orig = memory_store._mem_dir
        memory_store._mem_dir = lambda: tmp
        try:
            added, dupes, total = memory_import.import_text(SAMPLE)
            self.assertEqual((added, dupes, total), (5, 0, 5))
            # Second import of the same file: everything is a duplicate.
            added2, dupes2, _ = memory_import.import_text(SAMPLE)
            self.assertEqual((added2, dupes2), (0, 5))
            stored = memory_store.all_facts()
            self.assertEqual(len(stored), 5)
        finally:
            memory_store._mem_dir = orig


CHATS_SAMPLE = """# Abdelrahman's Gemini chat history (reference material only)

# Chat: Mathematics
(chat id e662691e02c64c26, 2 turns)

### Turn 1
**User:** شرحلي قاعدة القسمة؟

**Gemini:** أكيد. القسمة بتتفرد كده:
سطر تاني من الرد.

### Turn 2
**User:** تمام شكرا

**Gemini:** العفو يا صاحبي.

# Chat: Hacking
(chat id aaaa1111bbbb2222, 1 turns)

### Turn 1
**User:** ظبطلي ngrok

**Gemini:** شغل: ngrok config add-authtoken 3Av3jHAays2CciC9c4J6Mwn7iQh_3jgvE8ddweDzwr5RKeDwZ
وكمان هنا مفتاح جوجل: AIzaSyD4iE2xVSpkL4R8K1yN9mQ7wT3uH5zX0vBc
والأمر ده سليم: Set-MpPreference -SignatureDisableUpdateOnStartupWithoutEngine
"""


class RedactSecretsTests(unittest.TestCase):
    def test_ngrok_token_redacted_but_command_kept(self):
        out, n = memory_import.redact_secrets("ngrok config add-authtoken 3Av3jHAays2CciC9c4J6Mwn7iQh_3jgvE8ddweDzwr5RKeDwZشغل")
        self.assertEqual(n, 1)
        self.assertIn("add-authtoken ", out)
        self.assertNotIn("3Av3jHAays2CciC9c4J6Mwn7iQh", out)

    def test_placeholder_not_touched(self):
        out, n = memory_import.redact_secrets("ngrok config add-authtoken <التوكن_بتاعك>")
        self.assertEqual(n, 0)
        self.assertIn("<التوكن_بتاعك>", out)

    def test_google_key_redacted(self):
        out, n = memory_import.redact_secrets("key: AIzaSyD4iE2xVSpkL4R8K1yN9mQ7wT3uH5zX0vBc ok")
        self.assertEqual(n, 1)
        self.assertNotIn("AIzaSy", out)

    def test_defender_flags_kept(self):
        out, n = memory_import.redact_secrets("Set-MpPreference -SignatureDisableUpdateOnStartupWithoutEngine")
        self.assertEqual(n, 0)
        self.assertIn("-SignatureDisableUpdateOnStartupWithoutEngine", out)


class ParseChatsTests(unittest.TestCase):
    def test_chats_turns_and_roles(self):
        chats = memory_import.parse_chats(CHATS_SAMPLE)
        self.assertEqual(len(chats), 2)
        math = chats[0]
        self.assertEqual(math["source_id"], "e662691e02c64c26")
        self.assertEqual(math["title"], "Mathematics")
        self.assertEqual([m["role"] for m in math["messages"]],
                         ["user", "assistant", "user", "assistant"])
        # multiline reply kept together
        self.assertIn("سطر تاني من الرد.", math["messages"][1]["content"])


class ImportChatsTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        import memory_store
        self._tmp = Path(tempfile.mkdtemp())
        self._orig_dir = memory_store._mem_dir
        memory_store._mem_dir = lambda: self._tmp
        memory_store._facts_cache = None
        # fresh empty conversations store in the temp dir
        memory_store._write(memory_store._CONV_FILE, [])

    def tearDown(self):
        import memory_store
        memory_store._mem_dir = self._orig_dir
        memory_store._facts_cache = None

    def test_archive_and_repeat_import_dedupes(self):
        import memory_store
        added, skipped, total, redacted = memory_import.import_chats(CHATS_SAMPLE)
        self.assertEqual((added, skipped, total), (2, 0, 2))
        self.assertGreaterEqual(redacted, 2)   # ngrok token + google key
        convs = memory_store.list_conversations()
        self.assertEqual(len(convs), 2)
        titles = {c["title"] for c in convs}
        self.assertEqual(titles, {"Mathematics", "Hacking"})
        # stored messages carry no secrets
        for c in memory_store._read_conversations():
            for m in c["messages"]:
                self.assertNotIn("3Av3jHAays2CciC9c4J6Mwn7iQh", m["content"])
                self.assertNotIn("AIzaSy", m["content"])
        # repeat import: everything skipped, archive unchanged
        added2, skipped2, _, _ = memory_import.import_chats(CHATS_SAMPLE)
        self.assertEqual((added2, skipped2), (0, 2))
        self.assertEqual(len(memory_store.list_conversations()), 2)

    def test_existing_recents_stay_on_top(self):
        import memory_store
        memory_store.archive_conversation(
            [{"role": "user", "content": "كريم افتح يوتيوب"}], "Karim chat")
        memory_import.import_chats(CHATS_SAMPLE)
        convs = memory_store.list_conversations()   # newest first
        self.assertEqual(convs[0]["title"], "Karim chat")


if __name__ == "__main__":
    unittest.main()
