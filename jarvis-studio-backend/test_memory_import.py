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


if __name__ == "__main__":
    unittest.main()
