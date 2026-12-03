"""One-shot import of a dropped-in memory export into the local fact store.

The user exports what another assistant (e.g. Gemini) knows about him, drops the
markdown file at ``<storage-root>/memory/karim-import.md``, and Karim merges it
into ``memory_store`` facts on startup (or when the HUD sends ``memory.import``).
The file is then renamed to ``karim-import.done.md`` so it imports exactly once.

Everything runs locally and offline: the file is parsed, never uploaded, never
executed. Its lines are stored as FACTS (prompt context about the user) — the
importer creates no reminders, schedules or other side effects, whatever the
file says. Section headings only steer phrasing (his saved assistant rules are
prefixed as preferences). Export-session metadata sections are skipped.

Deliberately deterministic (no LLM): the same file always imports the same way.
"""

from __future__ import annotations

import re

import memory_store

IMPORT_NAME = "karim-import.md"
DONE_SUFFIX = ".done.md"

# Sections that describe the export session itself, not the user (e.g. "حاجات
# اتلاحظت أثناء التصدير" — model name, quota state). Noise as durable facts.
_SKIP_SECTION_RE = re.compile(r"أثناء التصدير|export notes|export metadata", re.IGNORECASE)

# His saved "rules for the assistant" import phrased as preferences, so Karim
# treats them as how he likes to be talked to — not as tool commands.
_RULES_SECTION_RE = re.compile(r"القواعد والتعليمات|rules|instructions", re.IGNORECASE)
_RULE_PREFIX = "قاعدة منه لمساعده الشخصي: "

_HEADING_RE = re.compile(r"^#{1,3}\s+(?:\d+\)\s*)?(.+?)\s*$")
_BULLET_RE = re.compile(r"^[-*]\s+(.+?)\s*$")
_NUMBERED_RE = re.compile(r"^\d+\.\s+(.+?)\s*$")

_MAX_FACT_LEN = 300  # mirrors memory_store._MAX_FACT_LEN


def _split_long(item: str, cap: int = _MAX_FACT_LEN) -> "list[str]":
    """Split an over-cap item at sentence boundaries (Arabic/Latin)."""
    parts = []
    while len(item) > cap:
        cut = max(item.rfind("، ", 0, cap - 5),
                  item.rfind(". ", 0, cap - 5),
                  item.rfind("؛ ", 0, cap - 5),
                  item.rfind(" ", 0, cap - 5))
        if cut < 80:
            cut = cap - 5
        parts.append(item[:cut].strip(" ،.؛"))
        item = item[cut:].strip()
    if item:
        parts.append(item)
    return parts


def parse_markdown(text: str) -> "list[str]":
    """Turn a memory-export markdown into fact strings (order preserved)."""
    facts: "list[str]" = []
    section = ""
    skip = False
    rules = False
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        heading = _HEADING_RE.match(line)
        if heading:
            section = heading.group(1).strip()
            skip = bool(_SKIP_SECTION_RE.search(section))
            rules = bool(_RULES_SECTION_RE.search(section))
            continue
        if not section or skip:
            continue
        m = _BULLET_RE.match(line) or _NUMBERED_RE.match(line)
        if not m:
            continue
        item = m.group(1).strip().strip('"').strip()
        if len(item) < 4:
            continue
        # The prefix counts against the cap, so rule parts split a little earlier.
        prefix = _RULE_PREFIX if rules else ""
        for part in _split_long(item, _MAX_FACT_LEN - len(prefix)):
            facts.append(prefix + part)
    return facts


def import_text(text: str, at: "float | None" = None) -> "tuple[int, int, int]":
    """Import parsed facts into memory_store. Returns (added, dupes, total)."""
    added = dupes = 0
    facts = parse_markdown(text)
    for fact in facts:
        try:
            ok, msg = memory_store.add_fact(fact, at=at)
            if ok and "already" in msg:
                dupes += 1
            elif ok:
                added += 1
        except Exception:  # noqa: BLE001 — one bad line must not lose the rest
            continue
    return added, dupes, len(facts)


def check_and_import() -> "tuple[int, int, int]":
    """Import the drop-in file if present, then rename it aside. Never raises."""
    try:
        path = memory_store._mem_dir() / IMPORT_NAME
        if not path.exists():
            return 0, 0, 0
        text = path.read_text(encoding="utf-8", errors="replace")
        added, dupes, total = import_text(text)
        try:
            path.rename(path.with_name(IMPORT_NAME + DONE_SUFFIX))
        except Exception:  # noqa: BLE001 — facts are in; renaming is cosmetic
            pass
        print(f"[Memory] import: {added} new fact(s), {dupes} already known "
              f"({total} parsed).", flush=True)
        return added, dupes, total
    except Exception as exc:  # noqa: BLE001 — memory is an enhancement, never a crash
        print(f"[Memory] import failed: {exc}", flush=True)
        return 0, 0, 0
