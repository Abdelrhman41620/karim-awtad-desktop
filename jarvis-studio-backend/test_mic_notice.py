"""First-run mic consent notice (review #4): shown once, in Arabic, only when
always-on listening is actually on."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main


class MicNoticeTests(unittest.IsolatedAsyncioTestCase):
    async def _run(self, always_on=True, flag_exists=False):
        emitted = []
        with tempfile.TemporaryDirectory() as d:
            flag = Path(d) / "mic_notice_v1"
            if flag_exists:
                flag.write_text("shown")
            with mock.patch.object(main, "get_always_on", return_value=always_on), \
                 mock.patch.object(main, "emit", side_effect=lambda ev, data: emitted.append((ev, data))), \
                 mock.patch("jarvis_paths.app_data_dir", return_value=Path(d)):
                await main._maybe_show_mic_notice()
            return emitted, flag.exists()

    async def test_first_run_shows_the_notice_once_in_arabic(self):
        emitted, flagged = await self._run()
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0][0], "response")
        self.assertIn("المايك", emitted[0][1])
        self.assertIn("السيرفر", emitted[0][1])
        self.assertTrue(flagged)

    async def test_second_run_shows_nothing(self):
        emitted, _ = await self._run(flag_exists=True)
        self.assertEqual(emitted, [])

    async def test_no_notice_when_always_on_is_off(self):
        emitted, flagged = await self._run(always_on=False)
        self.assertEqual(emitted, [])
        self.assertFalse(flagged)

    async def test_a_failed_emit_still_marks_shown_so_it_never_nags(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(main, "get_always_on", return_value=True), \
                 mock.patch.object(main, "emit", side_effect=RuntimeError("ws down")), \
                 mock.patch("jarvis_paths.app_data_dir", return_value=Path(d)):
                await main._maybe_show_mic_notice()   # must not raise
            self.assertFalse((Path(d) / "mic_notice_v1").exists(),
                             "failed emit must not mark shown - he never saw it")


if __name__ == "__main__":
    unittest.main()
