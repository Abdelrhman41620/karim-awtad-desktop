"""Review 15b: a window-intent phrase inside a compound utterance must not drop
the rest of the words. The window command fires AND the remainder still goes
through the pipeline. Also: the location skill no longer sends his IP over
cleartext HTTP (second call site the batch-1 fix missed)."""
from unittest import mock

import main
from actions import skills


def test_compound_keeps_the_remainder():
    rest, win = main._split_window_intent("يا كريم افتح الواجهة وقولي الجو")
    assert win is True
    assert "افتح الواجهة" not in rest
    assert "وقولي الجو" in rest and "يا كريم" in rest


def test_window_only_leaves_nothing():
    rest, win = main._split_window_intent("يا كريم افتح الواجهة")
    assert win is True
    assert main._strip_wake_name(rest).strip() == ""


def test_no_window_intent_passes_through():
    rest, win = main._split_window_intent("قولي الجو النهارده")
    assert win is False and rest == "قولي الجو النهارده"


def test_english_window_intent():
    rest, win = main._split_window_intent("open the window and tell me the news")
    assert win is True and "tell me the news" in rest


def test_location_lookup_uses_https_only():
    """actions/skills.location must never send his IP over cleartext HTTP."""
    seen = []

    def fake_get(url):
        seen.append(url)
        return '{"city": "Shubra", "region": "Cairo", "country_name": "Egypt", "org": "TE Data"}'

    with mock.patch.object(skills, "_http_get", fake_get):
        ok, msg = skills.location()
    assert ok is True and "Shubra" in msg and "TE Data" in msg
    assert seen and all(u.startswith("https://") for u in seen)


def test_location_lookup_failure_is_honest():
    with mock.patch.object(skills, "_http_get", return_value='{"error": true}'):
        ok, msg = skills.location()
    assert ok is False and "couldn't determine" in msg
