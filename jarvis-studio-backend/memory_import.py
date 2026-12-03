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

import json
import re
import time

import memory_store

IMPORT_NAME = "karim-import.md"
CHATS_IMPORT_NAME = "karim-chats-import.md"
_IMPORTED_CHATS_FILE = "imported_chats.json"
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
    """Import the facts drop-in file if present, then rename it aside. Never raises."""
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


# ── Chat-history import (into the conversations archive, not the facts store) ──
#
# A full chat export is reference material, not durable facts: it lands in
# memory_store's conversations archive (the Recents list), which the digest loop
# already mines for facts gradually and within caps. The messages themselves are
# never injected whole into prompts. His real Karim chats stay on top: imported
# chats are appended to the OLDEST end of the archive and age out first.

_CHAT_RE = re.compile(r"^#\s+Chat:\s*(.+?)\s*$")
_CHAT_ID_RE = re.compile(r"^\(chat id\s+([0-9a-zA-Z]+),\s*\d+\s+turns?\)")
_SPEAKER_RE = re.compile(r"^\*\*(User|Gemini|المستخدم|جيميناي):\*\*\s*(.*)$")

# Credentials the sender's redaction can miss. Matched text is replaced with a
# placeholder BEFORE anything is stored — a chat export is memory, not a wallet.
_SECRET_PATTERNS = (
    re.compile(r"(add-authtoken\s+)(?!<)\S+"),                  # ngrok (real token, not a <placeholder>)
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),                        # Google API key
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),                        # OpenAI-style key
    re.compile(r"(?:ghp_|gho_|ghu_|ghs_|ghr_|github_pat_)[A-Za-z0-9_]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"),                 # Slack
    re.compile(r"AKIA[0-9A-Z]{16}"),                              # AWS
    re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"),  # JWT
    re.compile(r"[Bb]earer\s+[A-Za-z0-9_\-\.]{20,}"),
    # Long high-entropy tokens (mixed case + digits), e.g. authtokens without a
    # known prefix. Word-flags like -DisableScanning... have no digits: kept.
    re.compile(r"(?<![A-Za-z0-9_\-/])(?=[A-Za-z0-9_\-]*[0-9])(?=[A-Za-z0-9_\-]*[a-z])"
               r"(?=[A-Za-z0-9_\-]*[A-Z])[A-Za-z0-9_\-]{40,}(?![A-Za-z0-9_\-/])"),
)
_REDACTED = "[مفتاح محذوف]"


def redact_secrets(text: str) -> "tuple[str, int]":
    """Replace credential-looking strings. Returns (text, replacements)."""
    count = 0
    for pat in _SECRET_PATTERNS:
        def _sub(m, _pat=pat):
            nonlocal count
            count += 1
            # Keep the command word readable, hide only the token itself.
            return (m.group(1) + _REDACTED) if _pat.pattern.startswith("(add-authtoken") else _REDACTED
        text = pat.sub(_sub, text)
    return text, count


def parse_chats(text: str) -> "list[dict]":
    """Split a chat-history markdown into conversations:
    [{source_id, title, messages: [{role, content}]}], file order preserved."""
    chats: "list[dict]" = []
    current = None
    msg = None

    def _flush_msg():
        nonlocal msg
        if current is not None and msg is not None and msg["content"].strip():
            current["messages"].append({"role": msg["role"], "content": msg["content"].strip()})
        msg = None

    def _flush_chat():
        nonlocal current
        _flush_msg()
        if current is not None and current["messages"]:
            chats.append(current)
        current = None

    for raw in (text or "").splitlines():
        line = raw.rstrip()
        chat = _CHAT_RE.match(line)
        if chat:
            _flush_chat()
            current = {"source_id": "", "title": chat.group(1)[:80], "messages": []}
            continue
        if current is None:
            continue
        cid = _CHAT_ID_RE.match(line)
        if cid:
            current["source_id"] = cid.group(1)
            continue
        speaker = _SPEAKER_RE.match(line)
        if speaker:
            _flush_msg()
            role = "user" if speaker.group(1) in ("User", "المستخدم") else "assistant"
            msg = {"role": role, "content": speaker.group(2)}
            continue
        if line.startswith("### "):        # Turn markers: structure only
            continue
        if msg is not None:
            msg["content"] += "\n" + line
    _flush_chat()
    return chats


def _imported_chat_ids() -> set:
    data = memory_store.read_json(_IMPORTED_CHATS_FILE, [])
    return set(data) if isinstance(data, list) else set()


def import_chats(text: str) -> "tuple[int, int, int, int]":
    """Archive parsed chats into memory_store's conversations store, redacting
    secrets first. Returns (added, skipped_as_known, total, redactions).
    Repeat imports are safe: source_ids are remembered in imported_chats.json,
    so a chat is never archived twice — even after it ages out of the archive."""
    text, redactions = redact_secrets(text or "")
    chats = parse_chats(text)
    known = _imported_chat_ids()
    existing_titles = {c.get("title") for c in memory_store.list_conversations()}
    added = skipped = 0
    entries = []
    base_ts = time.time()
    for i, chat in enumerate(chats):
        sid = chat["source_id"] or f"title:{chat['title']}"
        if sid in known:
            skipped += 1
            continue
        # A chat with no source id that is already in Recents by title: also skip.
        if not chat["source_id"] and chat["title"] in existing_titles:
            skipped += 1
            continue
        entries.append({
            "id": f"c{int(base_ts * 1000) + i}",
            "title": chat["title"] or "Conversation",
            "ts": base_ts - (len(chats) - i) * 60,   # keep file order, all in the past
            "messages": chat["messages"],
            "source": "gemini-import",
            "source_id": sid,
        })
        known.add(sid)
    if entries:
        with memory_store._conv_lock:
            convs = memory_store._read_conversations()
            convs.extend(entries)                    # OLDEST end: his recents stay on top
            del convs[memory_store._MAX_CONVERSATIONS:]
            memory_store._write(memory_store._CONV_FILE, convs)
        memory_store.write_json(_IMPORTED_CHATS_FILE, sorted(known))
        added = len(entries)
    return added, skipped, len(chats), redactions


def check_and_import_chats() -> "tuple[int, int, int, int]":
    """Import the chat-history drop-in file if present, then rename it aside."""
    try:
        path = memory_store._mem_dir() / CHATS_IMPORT_NAME
        if not path.exists():
            return 0, 0, 0, 0
        text = path.read_text(encoding="utf-8", errors="replace")
        added, skipped, total, redactions = import_chats(text)
        try:
            path.rename(path.with_name(CHATS_IMPORT_NAME + DONE_SUFFIX))
        except Exception:  # noqa: BLE001
            pass
        print(f"[Memory] chats import: {added} archived, {skipped} already known "
              f"({total} parsed, {redactions} secret(s) redacted).", flush=True)
        return added, skipped, total, redactions
    except Exception as exc:  # noqa: BLE001
        print(f"[Memory] chats import failed: {exc}", flush=True)
        return 0, 0, 0, 0
