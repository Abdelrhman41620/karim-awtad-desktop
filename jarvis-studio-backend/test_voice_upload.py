"""The composer voice-clip upload: the transcript goes BACK to the composer for
confirm/edit — nothing here ever sends a message by itself. Failures are coded
("upload" / "empty") so the UI can show them instead of inventing text."""

import asyncio
import base64

import main


def test_transcribe_upload_hands_text_back(monkeypatch):
    events = []

    async def fake_emit(kind, payload=None):
        events.append((kind, payload))

    async def fake_tx(data, filename="clip.webm"):
        assert data == b"hello"
        return "أهلا يا كريم"

    monkeypatch.setattr(main, "emit", fake_emit)
    monkeypatch.setattr(main, "transcribe_uploaded", fake_tx)
    clip = "data:audio/webm;base64," + base64.b64encode(b"hello").decode()
    asyncio.run(main.handle_transcribe_upload({"name": "clip.webm", "data": clip}))
    assert ("transcript", {"text": "أهلا يا كريم"}) in events


def test_transcribe_upload_empty_means_did_not_catch(monkeypatch):
    events = []

    async def fake_emit(kind, payload=None):
        events.append((kind, payload))

    async def fake_tx(data, filename="clip.webm"):
        return ""

    monkeypatch.setattr(main, "emit", fake_emit)
    monkeypatch.setattr(main, "transcribe_uploaded", fake_tx)
    clip = base64.b64encode(b"silence").decode()
    asyncio.run(main.handle_transcribe_upload({"data": clip}))
    assert ("transcript", {"error": "empty"}) in events


def test_transcribe_upload_bad_clip_reports_upload_error(monkeypatch):
    events = []

    async def fake_emit(kind, payload=None):
        events.append((kind, payload))

    monkeypatch.setattr(main, "emit", fake_emit)
    asyncio.run(main.handle_transcribe_upload({"data": "!!!not-base64!!!"}))
    assert ("transcript", {"error": "upload"}) in events
