# Hot patch (applied at backend start, from our own repo). Startup-speed fixes for v0.4.2:
# 1) internet probe tries several hosts (8.8.8.8:53 alone is blocked on some networks),
# 2) the startup sequence no longer waits forever for "internet" and retries speech 3x not 8x,
# 3) timing lines in backend.log ([Startup] ...) show where the time goes.
import re
import socket as _socket

_WAKE_NAME_RE = re.compile(r"(كر[يىئ]+م|كاري?م|كَرِيم|كريـم|كرم(?![ةا])|ك[ا]?ريم|ka+r[ie]+m|kar+eem|careem|jarvis|جارفيس)", re.IGNORECASE)


def _karim_has_internet() -> bool:
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53), ("8.8.8.8", 443), ("1.1.1.1", 53)):
        try:
            _socket.create_connection((host, port), timeout=1.5).close()
            return True
        except OSError:
            continue
    return False


try:
    from tts import tts_engine as _te
    _te._has_internet = _karim_has_internet
except Exception as _exc:  # noqa: BLE001
    print(f"[HotPatch] internet probe not patched: {_exc}", flush=True)

async def _startup_sequence(loop) -> None:
    """On launch: play the recorded English greeting at once (no internet needed),
    listen, and keep what was said. Offline → say so, wait for the connection, open
    the full-screen interface, then hand the saved request to the online model."""
    import jarvis_paths
    from tts.tts_engine import _has_internet
    from transcription import whisper_transcriber as wt
    if os.environ.get("KARIM_STARTUP", "1") == "0":
        return
    _t0 = time.monotonic()
    print("[Startup] sequence begins", flush=True)
    pending = jarvis_paths.app_data_dir() / "pending_request.wav"
    wav = pending.read_bytes() if pending.exists() else b""
    try:
        if not wav:
            await _play_startup_clip("greeting_en.mp3")
            await emit("status", "listening")
            audio = await loop.run_in_executor(None, wt._record_until_silence)
            if getattr(audio, "size", 0) == 0:
                return
            import numpy as np
            wav = wt._to_wav_bytes((np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16))
            pending.write_bytes(wav)            # kept until the model has it
        print(f"[Startup] heard the user after {time.monotonic() - _t0:.1f}s", flush=True)
        await emit("status", "thinking")
        online = await loop.run_in_executor(None, _has_internet)
        went_offline = not online
        if not online:
            await _play_startup_clip("connecting_en.mp3")
            await emit("status", "thinking")
            for _wait in range(8):              # never hold the app hostage: try the speech proxy anyway
                if online:
                    break
                await asyncio.sleep(3)
                online = await loop.run_in_executor(None, _has_internet)
        if went_offline:
            await emit("window_cmd", {"action": "fullscreen"})
            await asyncio.sleep(1.0)
        text = ""
        for _attempt in range(3):               # the link can be up before DNS/STT work
            try:
                text = await wt._groq_transcribe(wav)
                break
            except TranscriptionError as exc:
                print(f"[Startup] transcription retry: {exc}", flush=True)
                await asyncio.sleep(2)
        with contextlib.suppress(Exception):
            pending.unlink()
        if text:
            print(f"[Startup] Heard: {text}", flush=True)
            await _run_pipeline(text, emit_transcription=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[Startup] sequence failed: {exc}", flush=True)
    finally:
        print(f"[Startup] sequence finished after {time.monotonic() - _t0:.1f}s", flush=True)
        await emit("status", "idle")
        await emit("window_cmd", {"action": "startup_done"})
