import asyncio
import io
import os
import threading
import wave

import numpy as np
import pyaudio

# Set by the GUI's "stop" button (via main.handle_stop_speech) to abort an
# in-progress recording so the user can cut JARVIS off mid-listen. Checked every
# audio frame in _record_until_silence; cleared at the start of each recording.
_cancel_listen = threading.Event()

# Set by handle_finish_listen (overlay ✓ button / push-to-talk key release) to end
# the recording NOW and KEEP what was captured (unlike _cancel_listen, which drops
# it). Checked every audio frame; cleared at the start of each recording.
_finish_listen = threading.Event()

# Push-to-talk mode: while set, the recorder ignores silence-based stopping and the
# pre-speech timeout, so it records continuously until the key is released
# (_finish_listen) or the hard MAX_RECORD_SECS cap. Set per-turn by set_ptt().
_ptt_mode = threading.Event()


def request_cancel() -> None:
    """Ask the active microphone recording (if any) to stop immediately."""
    _cancel_listen.set()


# Push-to-talk turn state. A release (request_finish) can arrive BEFORE the
# recorder thread enters _record_until_silence (a tap shorter than the ~150ms
# startup): a stateless flag would be cleared there and the release lost, so the
# turn would run to the 30s cap. The session counter ties a release to its press.
_ptt_lock = threading.Lock()
_ptt_session = 0          # bumped on every push-to-talk press
_ptt_finish_session = -1  # session whose release already arrived


def request_finish() -> None:
    """End the active recording now but KEEP the captured audio for transcription."""
    global _ptt_finish_session
    with _ptt_lock:
        _ptt_finish_session = _ptt_session
    _finish_listen.set()


_level_listener = None          # callable(float rms) — mic loudness feed for the HUD orb


def set_level_listener(fn) -> None:
    """Attach a mic-loudness feed: called from the record thread with the raw
    int16 RMS of every captured frame while the mic is open. None detaches."""
    global _level_listener
    _level_listener = fn


def set_ptt(on: bool) -> None:
    """Enable/disable push-to-talk recording for the next turn."""
    global _ptt_session
    if on:
        with _ptt_lock:
            _ptt_session += 1
        _ptt_mode.set()
    else:
        _ptt_mode.clear()

# Speech recognition is Groq-only. Legacy local preferences cannot enable a
# local model or cause a fallback when the network/key is unavailable.
_stt_mode = "groq"


class TranscriptionError(RuntimeError):
    """An actionable transcription failure safe to show in the HUD/chat."""


def set_stt(mode: str) -> None:
    """Normalize legacy settings to Groq; local recognition is not supported."""
    global _stt_mode, _model
    _stt_mode, _model = "groq", None


def local_transcription_enabled() -> bool:
    return False

SAMPLE_RATE = 16_000
CHUNK_SIZE = 1280           # 80 ms frames — same as wake word detector
SILENCE_THRESHOLD = int(os.environ.get("JARVIS_SILENCE_RMS", "180"))
# Quiet microphones can put speech below a fixed RMS gate. Treat frames that are
# clearly above the calibrated room floor as speech even if they miss the hard
# threshold.
SOFT_SPEECH_MIN_RMS = int(os.environ.get("JARVIS_SOFT_SPEECH_RMS", "120"))
SOFT_SPEECH_RATIO = 0.65
# Once speech starts, keep the gate open down to this fraction of threshold so
# quiet syllables / trailing words aren't misread as end-of-turn.
SPEECH_HANGOVER_RATIO = float(os.environ.get("JARVIS_SPEECH_HANGOVER", "0.45"))
# 1.4 s: Egyptian Arabic pauses mid-sentence longer than English; at 1.1 s a
# thoughtful pause cut the recording in half (review recommendation: 1.3-1.5 s).
SILENCE_DURATION = float(os.environ.get("JARVIS_SILENCE_SECS", "1.4"))
PRE_SPEECH_TIMEOUT = 5.0   # seconds to wait for speech before aborting
MAX_RECORD_SECS = 30
# Ambient-noise calibration: sample the room for a moment, then treat anything
# under (noise floor × margin) as silence. This is what stops Jarvis from
# "staying on" after you finish — a fixed 500 RMS floor never trips in a room
# with any background hum, so it would record until the 30 s cap.
#   • MARGIN is kept modest so the threshold sits *between* ambient and speech.
#   • CEILING caps the adaptive threshold so a high-gain mic (or a calibration
#     window that accidentally catches the start of speech) can never push the
#     cutoff *above* normal speech — which would make every word read as silence
#     and capture nothing. Normal speech is well above 2500 RMS at typical gain.
NOISE_CALIBRATION_SECS = 0.35
NOISE_MARGIN = 1.5
SILENCE_CEILING = 2500

# Compatibility with old callers; no model is ever imported or allocated.
_model = None


def model_present() -> bool:
    return False


def _calibrate_threshold(calib_rms: list[float]) -> tuple[float, float]:
    """Derive (noise_floor, silence_threshold) from the opening calibration window.

    Users often start speaking immediately after the wake word, so the calib window
    can contain speech. Only quiet frames inform the floor; if every frame looks
    like speech, fall back to the fixed minimum rather than a speech-inflated cutoff.
    """
    ambient_cap = float(SILENCE_THRESHOLD) * 1.8
    ambient = [r for r in calib_rms if r <= ambient_cap]
    if ambient:
        noise_floor = float(np.percentile(ambient, 25))
    else:
        noise_floor = float(SILENCE_THRESHOLD) / NOISE_MARGIN
    threshold = max(float(SILENCE_THRESHOLD), noise_floor * NOISE_MARGIN)
    return noise_floor, min(threshold, float(SILENCE_CEILING))


def _frame_is_speech(rms: float, threshold: float, noise_floor: float,
                     speech_detected: bool) -> bool:
    """True when this mic frame should count as the user still talking."""
    soft_speech = (
        rms >= SOFT_SPEECH_MIN_RMS
        and rms >= threshold * SOFT_SPEECH_RATIO
        and rms >= max(noise_floor * 1.25, SOFT_SPEECH_MIN_RMS)
    )
    if rms >= threshold or soft_speech:
        return True
    return speech_detected and rms >= threshold * SPEECH_HANGOVER_RATIO


def _get_model():
    raise TranscriptionError("Local Whisper is disabled. Speech recognition uses Groq online only.")


def _record_until_silence() -> np.ndarray:
    """Open the default microphone and record until sustained silence (or timeout).

    Returns a float32 numpy array normalized to [-1, 1], or an empty array if
    no speech was detected within PRE_SPEECH_TIMEOUT seconds.
    Audio is processed entirely in RAM — never written to disk.
    """
    with _ptt_lock:
        early_release = (_ptt_mode.is_set() and _finish_listen.is_set()
                         and _ptt_finish_session == _ptt_session)
    if early_release:
        # The PTT key was pressed AND released before this recorder even started
        # (<150ms tap): honor the release instead of clearing it below and
        # recording to the 30s cap. Nothing was said in that window.
        _finish_listen.clear()
        _ptt_mode.clear()
        print("[Whisper] Push-to-talk released before capture started; skipping.", flush=True)
        return np.array([], dtype=np.int16)
    pa = pyaudio.PyAudio()
    # Open the stream INSIDE a guard so a failed device-open (no mic / device
    # busy) can't leak the PyAudio instance — otherwise pa.terminate() in the
    # finally below is never reached and a PortAudio handle is leaked per attempt.
    try:
        stream = pa.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=SAMPLE_RATE,
            input=True,
            frames_per_buffer=CHUNK_SIZE,
        )
    except Exception:
        pa.terminate()
        raise

    frames: list[np.ndarray] = []
    silent_chunks = 0
    speech_detected = False
    chunks_per_sec = SAMPLE_RATE / CHUNK_SIZE
    silence_limit = int(SILENCE_DURATION * chunks_per_sec)
    pre_speech_limit = int(PRE_SPEECH_TIMEOUT * chunks_per_sec)
    max_chunks = int(MAX_RECORD_SECS * chunks_per_sec)
    calib_chunks = max(2, int(NOISE_CALIBRATION_SECS * chunks_per_sec))
    rebaseline_limit = int(6.0 * chunks_per_sec)
    rms_log: list[float] = []
    loud_streak = 0          # consecutive speech frames without a single quiet one
    rebased = False          # steady-noise re-baseline happens once per recording

    def _rms(chunk: np.ndarray) -> float:
        return float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))

    # ── Calibrate the ambient noise floor from the first moments of audio, then
    #    set a threshold above it. Median is used so a stray word at the very
    #    start doesn't inflate the floor and break silence detection. ──────────
    threshold = float(SILENCE_THRESHOLD)
    noise_floor = 0.0
    calib_rms: list[float] = []
    max_rms = 0.0           # loudest frame seen — for diagnosing capture vs threshold
    cancelled = False

    _cancel_listen.clear()  # fresh recording — forget any earlier stop request
    _finish_listen.clear()  # fresh recording — forget any earlier finish request
    ptt = _ptt_mode.is_set()
    try:
        for i in range(max_chunks):
            if _cancel_listen.is_set():     # GUI "stop" pressed → drop this turn
                cancelled = True
                frames = []
                break
            if _finish_listen.is_set():     # ✓ / push-to-talk release → commit now
                break
            data = stream.read(CHUNK_SIZE, exception_on_overflow=False)
            chunk = np.frombuffer(data, dtype=np.int16)
            frames.append(chunk)

            rms = _rms(chunk)
            max_rms = max(max_rms, rms)
            rms_log.append(rms)

            cb = _level_listener          # orb halo pulse: report every frame,
            if cb is not None:            # the listener throttles + normalises
                try:
                    cb(rms)
                except Exception:  # noqa: BLE001 — a HUD hiccup never stops recording
                    pass

            if i < calib_chunks:
                calib_rms.append(rms)
                if i == calib_chunks - 1:
                    noise_floor, threshold = _calibrate_threshold(calib_rms)
                continue  # don't judge silence while still calibrating

            if _frame_is_speech(rms, threshold, noise_floor, speech_detected):
                speech_detected = True
                silent_chunks = 0
                loud_streak += 1
                # Steady loud noise (fan/AC) can hold speech_detected open until
                # MAX_RECORD_SECS: it started during calibration, so the floor was
                # never measured and the threshold fell back to SILENCE_THRESHOLD.
                # Real speech has micro-pauses; seconds of unbroken loud frames mean
                # the "speech" is noise. Re-baseline once from the streak itself so
                # the fan falls under the threshold (and its hangover band) and the
                # recording can end on silence.
                if not rebased and loud_streak >= rebaseline_limit:
                    floor2 = float(np.percentile(rms_log[-loud_streak:], 25))
                    threshold2 = min(float(SILENCE_CEILING),
                                     max(threshold, floor2 * NOISE_MARGIN / SPEECH_HANGOVER_RATIO))
                    if threshold2 > threshold:
                        print(f"[Whisper] steady-noise re-baseline: threshold "
                              f"{threshold:.0f} -> {threshold2:.0f}", flush=True)
                        noise_floor = max(noise_floor, floor2)
                        threshold = threshold2
                    rebased = True
            else:
                loud_streak = 0
                if ptt:
                    # Push-to-talk: record continuously until the key is released;
                    # never auto-stop on silence or the pre-speech timeout.
                    pass
                elif speech_detected:
                    silent_chunks += 1
                    if silent_chunks >= silence_limit:
                        break
                elif i >= pre_speech_limit:
                    # No speech detected within the timeout — abort
                    frames = []
                    break
    finally:
        _ptt_mode.clear()    # push-to-talk is per-turn; the next trigger re-sets it
        stream.stop_stream()
        stream.close()
        pa.terminate()

    if cancelled:
        print("[Whisper] Listening cancelled by user.", flush=True)
        return np.array([], dtype=np.int16)
    print(f"[Whisper] mic diag — loudest frame RMS={max_rms:.0f}, "
          f"silence threshold={threshold:.0f}, speech_detected={speech_detected}", flush=True)
    if not frames:
        return np.array([], dtype=np.int16)
    return np.concatenate(frames).astype(np.int16)


def _to_wav_bytes(audio_i16: np.ndarray) -> bytes:
    """Wrap raw int16 PCM as an in-memory WAV (for the Groq STT upload)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)            # 16-bit
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio_i16.tobytes())
    return buf.getvalue()


def _do_transcribe(audio_i16: np.ndarray, prompt: str = "") -> str:
    raise TranscriptionError("Local Whisper is disabled. Speech recognition uses Groq online only.")


async def preload() -> None:
    """Groq has no local model to preload."""


def _stt_failure_text() -> str:
    """What the user can actually do about a transcription failure. The installed app
    carries its key inside (or hears through our proxy), so its owner has no Groq key
    to check — for them a failure is the connection or a spent shared quota, and the
    message must not send them hunting a key in Settings they never had. A keyed dev
    setup gets the key-aware wording instead."""
    from llm.groq_bridge import get_api_key, stt_available
    if get_api_key():
        return ("Karim could not transcribe the audio. Check the internet connection, "
                "then try again in a moment.")
    if stt_available():
        return ("Karim could not transcribe the audio. Check the internet connection "
                "and try again; if it keeps happening, the shared transcription quota "
                "is spent and will free up on its own.")
    return ("Groq Whisper needs a Groq API key. Add it in Settings → API Keys. "
            "Local transcription is disabled.")


async def _groq_transcribe(audio: bytes, *, prompt: str = "",
                           filename: str = "speech.wav") -> str:
    from llm.groq_bridge import get_api_key, transcribe_audio, stt_available

    if not get_api_key() and not stt_available():
        raise TranscriptionError(
            "Groq Whisper needs a Groq API key. Add it in Settings → API Keys. "
            "Local transcription is disabled."
        )
    try:
        text = await transcribe_audio(audio, prompt=prompt, filename=filename)
    except Exception as exc:
        raise TranscriptionError(_stt_failure_text()) from exc
    if text is None:
        raise TranscriptionError(_stt_failure_text())
    return text.strip()


async def transcribe() -> str:
    """Record from the microphone and return transcribed text.

    Blocks the executor (not the event loop) while recording and transcribing.
    Returns an empty string if no speech was detected.
    """
    loop = asyncio.get_running_loop()
    audio = await loop.run_in_executor(None, _record_until_silence)
    secs = audio.size / SAMPLE_RATE
    if secs == 0:
        print("[Whisper] No audio captured (mic returned silence or speech timed out).",
              flush=True)
        return ""
    else:
        print(f"[Whisper] Captured {secs:.1f}s of audio; transcribing…", flush=True)

    return await _groq_transcribe(_to_wav_bytes(audio))


async def transcribe_voice_note(data: bytes) -> str:
    """Send a voice note directly to Groq without local decoding/inference."""
    if not data:
        return ""
    return await _groq_transcribe(data, prompt="كريم، Karim.", filename="voice.ogg")


# GUI composer voice clips (getUserMedia → MediaRecorder): bigger than a wake
# clip, and the user controls start/stop, so no endpointing applies at all —
# long clips are never truncated here. Groq's own ceiling is 25 MB; keep
# headroom so a multi-minute note always fits.
_UPLOAD_MAX_BYTES = 20 * 1024 * 1024

# Whisper invents these on speech-free audio (fan noise, chatter): a short
# generic word it was primed with or picked up from training. The composer's
# rule is NEVER an invented sentence, so an exact match on one of these is
# reported as "empty" (the UI says "didn't catch that") — a real one-word
# message like "تمام" still passes.
_HALLUCINATIONS = {
    "okay", "ok", "thank you", "thanks", "thanks for watching", "you",
    "bye", "so", "the", "yeah", "yes", "no", "hmm", "uh",
    # the prompt hint echoed back verbatim — the classic noise hallucination
    "karim", "كريم", "يا كريم", "هاي كريم", "يا قائد", "hey karim",
    # Arabic silence artifacts: subtitle-style phrases Whisper invents on noise.
    "شكرا", "شكراً", "شكرا لكم", "شكراً لكم", "شكرا على المشاهدة",
    "شكراً على المشاهدة", "شكرا للمشاهدة", "شكراً للمشاهدة",
    "موسيقى", "الموسيقى", "تصفيق", "اشترك", "لا تنسى الاشتراك", "ترجمة",
    "حسنا", "حسناً",
}


def _is_hallucination(text: str) -> bool:
    norm = (text or "").strip().lower().strip("!.،.。? ")
    return norm in _HALLUCINATIONS


async def transcribe_uploaded(data: bytes, filename: str = "clip.webm") -> str:
    """A clip recorded in the chat composer, straight to Groq (no local decode).
    The hint stays minimal — a long prompt is what Whisper echoes back as a
    fake transcript on noise."""
    if not data or len(data) > _UPLOAD_MAX_BYTES:
        return ""
    text = await _groq_transcribe(data, prompt="كريم، يا قائد. Karim.", filename=filename)
    if _is_hallucination(text):
        return ""
    return text or ""


async def transcribe_clip(audio: np.ndarray) -> str:
    """Transcribe a clip the wake detector recorded (the 3 s before "Hey Jarvis" plus
    the command). The hint is the name alone, never "Hey Jarvis": Whisper can echo
    its prompt, and an echoed greeting would pass the wake check by itself."""
    if audio.size == 0:
        return ""
    print(f"[Whisper] Wake clip of {audio.size / SAMPLE_RATE:.1f}s; transcribing…", flush=True)
    return await _groq_transcribe(_to_wav_bytes(audio), prompt="كريم، Karim.")
