import asyncio
import json
import os
import re
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

from tts.speech_text import speakable

_TAG_RE = re.compile(
    r"\[(CHART|SCHEDULE|FLOWCHART|TABLE|ACTION)\].*?\[/\1\]",
    re.DOTALL | re.IGNORECASE,
)

import jarvis_paths

# Backends that need a network connection (Piper + pyttsx3 are fully offline).
_ONLINE_BACKENDS = {"edge-tts", "elevenlabs", "chirp", "gemini"}

# Voice defaults — chosen for a refined British "JARVIS" timbre.
_EDGE_VOICE = "en-GB-RyanNeural"             # Azure neural British male (free)
_PIPER_VOICE = "en_GB-alan-medium"           # offline neural British male
# Offline Arabic neural voice (his choice, Dec 4): Jordanian kareem, LOW quality —
# ~25 MB instead of ~100 MB for medium, a real difference on his metered connection
# and weak PC. Online Arabic stays edge-tts Shakir; kareem is the offline voice.
_PIPER_VOICE_AR = "ar_JO-kareem-low"
_ELEVEN_VOICE = "JBFqnCBsd6RMkjVDRZzb"       # ElevenLabs "George" — mature British male
_ELEVEN_MODEL = "eleven_flash_v2_5"          # lowest-latency streaming model
_CHIRP_VOICE = "en-GB-Chirp3-HD-Charon"      # Google Cloud TTS Chirp 3 HD British male
_EDGE_VOICE_AR = "ar-EG-ShakirNeural"        # Azure neural Egyptian Arabic male (free)
_GEMINI_VOICE = "Puck"                       # Gemini TTS prebuilt voice (upbeat)
_GEMINI_MODEL = "gemini-3.8-flash-lite-tts"  # low-latency Gemini TTS; "gemini-3.8-flash-tts" is richer
_GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
_GEMINI_BACKOFF_S = 120.0                    # after a quota/auth error, skip Gemini this long


def _bundled_piper_dir():
    preload = os.environ.get("JARVIS_PRELOAD_ASSETS_DIR")
    candidates = []
    if preload:
        candidates.append(Path(preload) / "piper")
    candidates.append(jarvis_paths.bundle_root() / "preload-assets" / "piper")
    for path in candidates:
        if path.is_dir():
            return path
    return None


def piper_voice_present(name: str = _PIPER_VOICE) -> bool:
    """True if the default Piper voice is already on disk (bundled or downloaded)
    — so first-run provisioning can skip the ~60MB fetch. Never raises."""
    try:
        bundled = _bundled_piper_dir()
        if bundled is not None and any(bundled.glob(f"{name}.onnx*")):
            return True
        import storage
        vdir = storage.get_root() / "tts" / "piper"
        # Require the config sidecar too: a lone .onnx can be a leftover partial
        # download from before the atomic-staging fix.
        return (vdir / f"{name}.onnx").exists() and (vdir / f"{name}.onnx.json").exists()
    except Exception:  # noqa: BLE001
        return False


def ensure_piper_voice(name: str = _PIPER_VOICE) -> "tuple[bool, str]":
    """Download the default Piper voice if missing (first-run provisioning). Copies
    a bundled voice in when present, else fetches it. Returns (ok, error); does NOT
    load the model into memory (that's TTSEngine.preload's job). Never raises."""
    try:
        import storage
        vdir = storage.get_root() / "tts" / "piper"
        vdir.mkdir(parents=True, exist_ok=True)
        model = vdir / f"{name}.onnx"
        bundled = _bundled_piper_dir()
        if bundled is not None:
            for src in bundled.glob(f"{name}.onnx*"):
                dst = vdir / src.name
                if not dst.exists():
                    shutil.copy2(src, dst)
        if not model.exists():
            from piper.download_voices import download_voice
            # Stage into a temp dir and move in only on success: a crash or
            # interrupted download must not leave a partial .onnx behind —
            # piper_voice_present() would count it as done and never retry.
            with tempfile.TemporaryDirectory(dir=vdir) as staging:
                download_voice(name, Path(staging))
                for f in Path(staging).glob(f"{name}.onnx*"):
                    shutil.move(str(f), str(vdir / f.name))
        return (True, "") if model.exists() else (False, "voice file missing after download")
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")


def is_arabic(text: str) -> bool:
    """True when the text is mostly Arabic. The offline English voices (Piper, the OS
    voice) spell Arabic out letter by letter, so Arabic must never reach them."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return False
    return sum(1 for ch in letters if _ARABIC_RE.match(ch)) * 2 >= len(letters)


def _strip_tags(text: str) -> str:
    text = speakable(re.sub(_TAG_RE, "", text))
    return re.sub(r"\s+", " ", text).strip()


# Cache the connectivity probe briefly. speak() runs once PER SENTENCE, so a
# multi-sentence reply previously paid this blocking socket connect every
# sentence; within a single reply the answer never changes. A short TTL keeps it
# responsive to the network actually dropping mid-session.
_NET_TTL_S = 20.0
_net_ok: "bool | None" = None
_net_ts: float = 0.0


def _has_internet() -> bool:
    global _net_ok, _net_ts
    now = time.monotonic()
    if _net_ok is not None and (now - _net_ts) < _NET_TTL_S:
        return _net_ok
    # Several probes IN PARALLEL (some networks block one address/port, e.g.
    # 8.8.8.8:53): the first success wins, worst case ~1.5 s.
    import concurrent.futures as _cf
    def _probe(hp):
        socket.create_connection(hp, timeout=1.5).close()
        return True
    _net_ok = False
    ex = _cf.ThreadPoolExecutor(max_workers=4)
    try:
        futs = [ex.submit(_probe, hp) for hp in (("1.1.1.1", 443), ("8.8.8.8", 53), ("8.8.8.8", 443), ("1.1.1.1", 53))]
        for f in _cf.as_completed(futs, timeout=2.0):
            try:
                if f.result():
                    _net_ok = True
                    break
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    _net_ts = now
    return _net_ok


# One shared async HTTP client for the cloud TTS backends (Chirp / ElevenLabs).
# speak() is called once per sentence, so opening a fresh AsyncClient each time
# meant a new DNS + TLS handshake to the TTS endpoint for EVERY sentence. Reusing
# one keep-alive connection removes that per-sentence handshake. Created lazily on
# the running loop; closed via aclose_tts_http() on shutdown.
_http_client = None  # type: ignore[var-annotated]


def _http() -> "object":
    global _http_client
    import httpx
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=30)
    return _http_client


async def aclose_tts_http() -> None:
    """Close the shared TTS HTTP client (call on backend shutdown)."""
    global _http_client
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
    _http_client = None


def _gemini_key() -> str:
    try:
        import app_secrets
        return (app_secrets.get("gemini_api_key") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _find_audio_b64(node) -> "str | None":
    """First base64 audio payload in a Gemini response (steps[].content[].data)."""
    if isinstance(node, dict):
        data = node.get("data")
        if isinstance(data, str) and len(data) > 64:
            return data
        for value in node.values():
            found = _find_audio_b64(value)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find_audio_b64(value)
            if found:
                return found
    return None


def _gemini_audio_bytes(payload: dict) -> bytes:
    """Decode a Gemini TTS reply to playable WAV bytes. The reply is a RIFF WAV
    already; if it is headerless 24 kHz mono 16-bit PCM, wrap it."""
    import base64
    import io
    import wave

    b64 = _find_audio_b64(payload)
    if not b64:
        return b""
    raw = base64.b64decode(b64)
    if raw[:4] == b"RIFF":
        return raw
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(raw)
    return buf.getvalue()


def _load_cfg() -> dict:
    return jarvis_paths.read_config()


class TTSEngine:
    """Text-to-speech with pluggable backends.

    Backends (set via the 'tts' preference in config.json, switchable at runtime):
        gemini      — Gemini TTS, voice Puck (natural; needs a Gemini API key + net)
        elevenlabs  — premium cloud voice (best quality; needs an API key + net)
        chirp       — Google Cloud TTS Chirp 3 HD (premium British; on GCP credits via ADC)
        piper       — offline neural voice (free, unlimited, private) ← daily driver
        edge-tts    — free Azure neural voice (British male; needs net)
        pyttsx3     — fully offline OS voice (robotic; last-resort fallback)
        off         — speech disabled (text still shows)

    speak() tries the selected backend and degrades gracefully: a cloud backend
    that fails or is offline falls back to Piper (if available) then pyttsx3, so
    JARVIS always says *something*. Strips [CHART]/[ACTION]/etc. blocks first.
    """

    def __init__(self) -> None:
        cfg = _load_cfg()
        pref = cfg.get("tts", "piper")
        self._enabled = pref != "off"
        self._backend = pref if pref != "off" else "off"
        self._stopped = False
        self._speaking = False      # True while audio is actually playing out loud
        # Circuit breaker: set once ElevenLabs returns a quota/credits/auth error,
        # so later sentences skip it entirely instead of re-hitting a doomed 401
        # (with its network round-trip + a log line) on EVERY sentence.
        self._eleven_blocked = False
        self._gemini_blocked_until = 0.0
        # Voice/model overrides (optional, from config.json).
        self._piper_name = cfg.get("piper_voice") or _PIPER_VOICE
        self._eleven_voice = cfg.get("elevenlabs_voice") or _ELEVEN_VOICE
        self._eleven_model = cfg.get("elevenlabs_model") or _ELEVEN_MODEL
        self._chirp_voice = cfg.get("chirp_voice") or _CHIRP_VOICE
        self._gemini_voice = cfg.get("gemini_voice") or _GEMINI_VOICE
        self._gemini_model = cfg.get("gemini_tts_model") or _GEMINI_MODEL
        self._piper_voice = None        # lazily-loaded PiperVoice (cached)
        # Guards the one-time Piper model load so a preload() racing the first
        # speak() (e.g. the startup greeting) can't load the ONNX model twice.
        self._piper_lock = threading.Lock()

        # pyttsx3 (SAPI5 COM) is initialized LAZILY on first use, not here: the
        # init costs seconds on the startup event loop, and it is only the
        # last-resort offline voice. It lives on one dedicated worker thread so
        # the COM object is created and used on the same thread (cross-thread
        # COM calls hang or crash).
        self._pyttsx3 = None
        self._pyttsx3_failed = False
        self._pyttsx3_exec = None

        self._init_mixer()
        print(f"[TTS] Backend: {self._backend}", flush=True)

    # ── setup helpers ─────────────────────────────────────────────────────────
    def _init_mixer(self) -> None:
        """pygame mixer plays the audio for edge-tts / Piper / ElevenLabs."""
        try:
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init()
        except Exception as exc:  # noqa: BLE001
            print(f"[TTS] pygame init failed: {exc}", flush=True)

    def set_backend(self, pref: str) -> None:
        """Switch TTS backend at runtime."""
        self._enabled = pref != "off"
        self._backend = pref if pref != "off" else "off"
        # Pick up any voice override the user changed alongside the backend.
        cfg = _load_cfg()
        self._piper_name = cfg.get("piper_voice") or _PIPER_VOICE
        self._eleven_voice = cfg.get("elevenlabs_voice") or _ELEVEN_VOICE
        self._chirp_voice = cfg.get("chirp_voice") or _CHIRP_VOICE
        self._gemini_voice = cfg.get("gemini_voice") or _GEMINI_VOICE
        self._gemini_model = cfg.get("gemini_tts_model") or _GEMINI_MODEL
        if self._piper_name != getattr(self, "_loaded_piper_name", None):
            self._piper_voice = None     # force reload if the voice changed
        if self._backend in ("edge-tts", "elevenlabs", "piper", "chirp", "gemini"):
            self._init_mixer()
        print(f"[TTS] Backend switched to: {pref}", flush=True)

    def stop(self) -> None:
        """Interrupt any active playback immediately."""
        self._stopped = True
        try:
            import pygame
            if pygame.mixer.get_init():
                pygame.mixer.music.stop()
        except Exception:  # noqa: BLE001
            pass
        if self._pyttsx3 is not None:
            try:
                self._pyttsx3.stop()
            except Exception:  # noqa: BLE001
                pass

    # ── main entry point ──────────────────────────────────────────────────────
    async def speak(self, text: str) -> None:
        self._stopped = False
        if not getattr(self, "_enabled", True):
            return
        clean = _strip_tags(text)
        if not clean:
            return

        backend = self._backend
        arabic = is_arabic(clean)
        if arabic and backend in ("piper", "pyttsx3", "chirp"):
            backend = "gemini" if _gemini_key() else "edge-tts"
        # Online backends need a connection; if offline, skip straight to Piper.
        # Probe off the event loop — the socket connect blocks up to 3s.
        if backend in _ONLINE_BACKENDS:
            loop = asyncio.get_running_loop()
            if not await loop.run_in_executor(None, _has_internet):
                print(f"[TTS] offline — {backend} unavailable, using Piper.", flush=True)
                if arabic:
                    if piper_voice_present(_PIPER_VOICE_AR):
                        print("[TTS] offline Arabic: kareem (Jordanian Piper voice).", flush=True)
                        backend = "piper"
                    else:
                        print("[TTS] Arabic needs an online voice; skipping speech.", flush=True)
                        return
                else:
                    backend = "piper"
        # Tripped circuit breaker: don't even try ElevenLabs again this session —
        # go straight to the offline neural voice (which the fallback chain below
        # would land on anyway, just without the wasted 401 round-trip per line).
        if backend == "elevenlabs" and self._eleven_blocked:
            backend = "edge-tts" if arabic else "piper"
        # Same for Gemini after a quota/auth error, or when no Gemini key is saved yet.
        if backend == "gemini" and (time.monotonic() < self._gemini_blocked_until
                                    or not _gemini_key()):
            backend = "edge-tts" if arabic else "piper"

        try:
            if backend == "elevenlabs":
                await self._speak_eleven(clean)
                return
            if backend == "chirp":
                await self._speak_chirp(clean)
                return
            if backend == "gemini":
                await self._speak_gemini(clean)
                return
            if backend == "piper":
                await self._speak_piper(clean)
                return
            if backend == "edge-tts":
                await self._speak_edge(clean)
                return
        except Exception as exc:  # noqa: BLE001
            print(f"[TTS] {backend} failed ({exc}); falling back.", flush=True)
            # Arabic: the other free cloud voice, never an English offline voice.
            if arabic:
                if backend != "edge-tts":
                    try:
                        await self._speak_edge(clean)
                        return
                    except Exception as exc2:  # noqa: BLE001
                        print(f"[TTS] edge-tts Arabic fallback failed ({exc2}).", flush=True)
                # Every cloud path spent: the offline Jordanian voice beats silence.
                if piper_voice_present(_PIPER_VOICE_AR):
                    try:
                        await self._speak_piper(clean)
                        return
                    except Exception as exc3:  # noqa: BLE001
                        print(f"[TTS] kareem Arabic fallback failed ({exc3}).", flush=True)
                return
            # Cloud/edge failure → try the offline neural voice before the robot.
            if backend != "piper":
                try:
                    await self._speak_piper(clean)
                    return
                except Exception as exc2:  # noqa: BLE001
                    print(f"[TTS] Piper fallback failed ({exc2}).", flush=True)

        if not self._pyttsx3_failed:
            await self._speak_pyttsx3(clean)
        else:
            print("[TTS] No TTS backend available — skipping speech.", flush=True)

    @property
    def speaking(self) -> bool:
        """True while audio is playing out loud - the recorder's echo guard reads this
        so Karim never transcribes and answers his own voice (review #13)."""
        return self._speaking

    # ── shared playback ───────────────────────────────────────────────────────
    async def _play_file(self, path: str) -> None:
        """Play an audio file (mp3/wav) via pygame, then delete it."""
        import pygame
        self._speaking = True
        try:
            loop = asyncio.get_running_loop()

            def _play() -> None:
                if self._stopped:
                    return
                if not pygame.mixer.get_init():
                    pygame.mixer.init()
                pygame.mixer.music.load(path)
                pygame.mixer.music.play()
                while pygame.mixer.music.get_busy():
                    pygame.time.wait(50)
                pygame.mixer.music.unload()      # release the lock before deleting

            await loop.run_in_executor(None, _play)
        finally:
            self._speaking = False
            if path and os.path.exists(path):
                try:
                    os.unlink(path)
                except Exception:  # noqa: BLE001
                    pass

    # ── ElevenLabs (premium cloud) ────────────────────────────────────────────
    async def _speak_eleven(self, text: str) -> None:
        import app_secrets
        key = app_secrets.get("elevenlabs_api_key")
        if not key:
            raise RuntimeError("no ElevenLabs API key configured")
        url = (f"https://api.elevenlabs.io/v1/text-to-speech/{self._eleven_voice}"
               f"/stream?output_format=mp3_44100_128")
        payload = {
            "text": text,
            "model_id": self._eleven_model,
            "voice_settings": {"stability": 0.4, "similarity_boost": 0.75, "style": 0.0},
        }
        audio = bytearray()
        async with _http().stream("POST", url, json=payload,
                                  headers={"xi-api-key": key,
                                           "Content-Type": "application/json"}) as resp:
            if resp.status_code != 200:
                body = (await resp.aread())[:200]
                # A quota/credits/auth failure won't clear within the session —
                # trip the breaker so we stop retrying ElevenLabs on every line.
                low = bytes(body).lower()
                if (resp.status_code in (401, 403, 429)
                        or b"quota" in low or b"credit" in low):
                    if not self._eleven_blocked:
                        print("[TTS] ElevenLabs unavailable (quota/auth) — switching "
                              "to the offline voice for the rest of the session.",
                              flush=True)
                    self._eleven_blocked = True
                raise RuntimeError(f"ElevenLabs HTTP {resp.status_code}: {body!r}")
            async for chunk in resp.aiter_bytes():
                if self._stopped:
                    return
                audio.extend(chunk)
        if self._stopped or not audio:
            return
        fd, path = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        with open(path, "wb") as f:
            f.write(bytes(audio))
        await self._play_file(path)

    # ── Google Cloud TTS — Chirp 3 HD (premium, on GCP credits via ADC) ────────
    async def _speak_chirp(self, text: str) -> None:
        import base64
        from llm import vertex_auth
        if not vertex_auth.enabled():
            raise RuntimeError("Chirp TTS needs Vertex/ADC (gcloud auth application-default login)")
        token = await vertex_auth.get_access_token_async()
        project = vertex_auth.project()
        voice = self._chirp_voice
        # "en-GB-Chirp3-HD-Charon" → languageCode "en-GB".
        lang = "-".join(voice.split("-")[:2])
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        if project:
            headers["x-goog-user-project"] = project     # route quota/billing to the project
        body = {
            "input": {"text": text},
            "voice": {"languageCode": lang, "name": voice},
            "audioConfig": {"audioEncoding": "MP3"},
        }
        resp = await _http().post(
            "https://texttospeech.googleapis.com/v1/text:synthesize",
            headers=headers, json=body)
        if resp.status_code != 200:
            raise RuntimeError(f"Cloud TTS HTTP {resp.status_code}: {resp.text[:200]}")
        audio_b64 = resp.json().get("audioContent")
        if not audio_b64:
            raise RuntimeError("Cloud TTS returned no audio")
        audio = base64.b64decode(audio_b64)
        if self._stopped or not audio:
            return
        fd, path = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        with open(path, "wb") as f:
            f.write(audio)
        await self._play_file(path)

    # ── Gemini TTS (natural cloud voice) ──────────────────────────────────────
    async def _speak_gemini(self, text: str) -> None:
        key = _gemini_key()
        if not key:
            raise RuntimeError("no Gemini API key configured")
        if is_arabic(text):
            # Gemini TTS follows a leading style cue: a friendly Egyptian speaker.
            text = "قُلها بلهجة مصرية ودودة وطبيعية وسريعة: " + text
        body = {
            "model": self._gemini_model,
            "input": [{"type": "user_input", "content": [{"type": "text", "text": text}]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": self._gemini_voice}]},
        }
        resp = await _http().post(
            _GEMINI_URL, json=body,
            headers={"x-goog-api-key": key, "Content-Type": "application/json"})
        if resp.status_code != 200:
            if resp.status_code in (400, 401, 403, 429):
                # Bad key, no access or quota spent: stop retrying for a while so each
                # sentence doesn't pay a doomed round-trip before Piper speaks.
                self._gemini_blocked_until = time.monotonic() + _GEMINI_BACKOFF_S
            raise RuntimeError(f"Gemini TTS HTTP {resp.status_code}: {resp.text[:200]}")
        audio = _gemini_audio_bytes(resp.json())
        if not audio:
            raise RuntimeError("Gemini TTS returned no audio")
        if self._stopped:
            return
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        with open(path, "wb") as f:
            f.write(audio)
        await self._play_file(path)

    # ── Piper (offline neural) ────────────────────────────────────────────────
    def _ensure_piper(self, name: "str | None" = None):
        """Load (downloading on first use) the Piper voice. Blocking — call in an
        executor. Cached across calls; the lock makes a preload()/first-speak race
        load the model exactly once. One voice in memory at a time (weak PC):
        passing a different `name` (the Arabic voice) reloads."""
        name = name or self._piper_name
        if self._piper_voice is not None and getattr(self, "_loaded_piper_name", None) == name:
            return self._piper_voice
        with self._piper_lock:
            if self._piper_voice is not None and getattr(self, "_loaded_piper_name", None) == name:
                return self._piper_voice    # another thread won the race
            import storage
            from piper import PiperVoice
            from piper.download_voices import download_voice
            vdir = storage.get_root() / "tts" / "piper"
            vdir.mkdir(parents=True, exist_ok=True)
            model = vdir / f"{name}.onnx"
            bundled = _bundled_piper_dir()
            if bundled is not None:
                for src in bundled.glob(f"{name}.onnx*"):
                    dst = vdir / src.name
                    if not dst.exists():
                        try:
                            shutil.copy2(src, dst)
                        except Exception as exc:  # noqa: BLE001
                            print(f"[TTS] Couldn't copy bundled Piper asset {src.name}: {exc}", flush=True)
            if not model.exists():
                print(f"[TTS] Downloading Piper voice '{name}' (one-time)…", flush=True)
                # Same atomic staging as ensure_piper_voice: no partial .onnx on crash.
                with tempfile.TemporaryDirectory(dir=vdir) as staging:
                    download_voice(name, Path(staging))
                    for f in Path(staging).glob(f"{name}.onnx*"):
                        shutil.move(str(f), str(vdir / f.name))
            voice = PiperVoice.load(str(model))
            self._loaded_piper_name = name
            self._piper_voice = voice            # publish only once fully loaded
        return self._piper_voice

    async def preload(self) -> None:
        """Warm up the selected backend so the FIRST spoken reply has no cold start.

        Piper (the default) loads a neural ONNX model + onnxruntime session on first
        use — ~1-2s — which previously stalled the startup greeting / first wake-word
        reply. Loading it here (off the event loop, at boot) makes that first reply
        speak immediately. A no-op for backends that don't need a local model."""
        if self._backend != "piper":
            return
        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self._ensure_piper)
            print("[TTS] Piper voice preloaded.", flush=True)
        except Exception as exc:  # noqa: BLE001 — fall back to lazy load on first speak
            print(f"[TTS] Piper preload failed (will load on first use): {exc}", flush=True)

    async def _speak_piper(self, text: str) -> None:
        import wave
        loop = asyncio.get_running_loop()

        def _synth() -> str:
            # Arabic text takes the Jordanian voice when it is on disk; an English
            # voice would spell Arabic out letter by letter.
            voice = self._ensure_piper(
                _PIPER_VOICE_AR if is_arabic(text) and piper_voice_present(_PIPER_VOICE_AR)
                else None)
            fd, path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            with wave.open(path, "wb") as w:
                voice.synthesize_wav(text, w)
            return path

        path = await loop.run_in_executor(None, _synth)
        if self._stopped:
            if os.path.exists(path):
                os.unlink(path)
            return
        await self._play_file(path)

    # ── edge-tts (free cloud, British male) ───────────────────────────────────
    async def _speak_edge(self, text: str) -> None:
        import edge_tts
        communicate = edge_tts.Communicate(
            text, voice=_EDGE_VOICE_AR if is_arabic(text) else _EDGE_VOICE,
            rate="+8%" if is_arabic(text) else "+0%")
        audio = bytearray()

        async def _collect() -> None:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])

        # edge-tts has no internal timeout: a stalled stream would hang TTS
        # forever. Bound it so the fallback chain can take over.
        await asyncio.wait_for(_collect(), timeout=20.0)
        if self._stopped or not audio:
            return
        fd, path = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        with open(path, "wb") as f:
            f.write(bytes(audio))
        await self._play_file(path)

    # ── pyttsx3 (offline OS voice, last resort) ───────────────────────────────
    async def _speak_pyttsx3(self, text: str) -> None:
        if self._pyttsx3_failed:
            return
        import concurrent.futures as _cf
        loop = asyncio.get_running_loop()
        if self._pyttsx3_exec is None:
            self._pyttsx3_exec = _cf.ThreadPoolExecutor(max_workers=1)
        if self._pyttsx3 is None:
            def _init():
                import pyttsx3
                return pyttsx3.init()
            try:
                self._pyttsx3 = await loop.run_in_executor(self._pyttsx3_exec, _init)
            except Exception as exc:  # noqa: BLE001
                print(f"[TTS] pyttsx3 unavailable: {exc}", flush=True)
                self._pyttsx3_failed = True
                return

        def _run() -> None:
            self._pyttsx3.say(text)
            self._pyttsx3.runAndWait()

        await loop.run_in_executor(self._pyttsx3_exec, _run)
