/* useVoiceRecorder — composer voice input. Records IN THE APP (never the Web
   Speech API): getUserMedia with noise suppression, echo cancellation and auto
   gain, mono 16 kHz, then MediaRecorder → webm/opus. The user starts and stops
   the clip, so there is no silence endpointing to clip mid-thought pauses, and
   long clips are never truncated client-side.
   While recording, a live level (0..1) is exposed for the composer's meter and
   mirrored into the --mic-level CSS var so the orb's halo pulses with the
   user's voice. Errors are coded: "unsupported" | "permission" | "start". */

import { useCallback, useEffect, useRef, useState } from "react";

export function useVoiceRecorder() {
  const [recording, setRecording] = useState(false);
  const [level, setLevel] = useState(0);
  const [error, setError] = useState("");
  const recRef = useRef(null);
  const streamRef = useRef(null);
  const audioCtxRef = useRef(null);
  const rafRef = useRef(0);
  const chunksRef = useRef([]);

  const cleanup = useCallback(() => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = 0;
    audioCtxRef.current?.close().catch(() => {});
    audioCtxRef.current = null;
    streamRef.current?.getTracks().forEach((tr) => tr.stop());
    streamRef.current = null;
    recRef.current = null;
    setLevel(0);
    document.documentElement.style.setProperty("--mic-level", "0");
  }, []);

  useEffect(() => cleanup, [cleanup]);

  const start = useCallback(async () => {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError("unsupported");
      return "unsupported";
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 16000,
          noiseSuppression: true,
          echoCancellation: true,
          autoGainControl: true,
        },
      });
    } catch {
      setError("permission");   // denied, or no mic at all — shown in the composer
      return "permission";
    }
    const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
      ? "audio/webm;codecs=opus" : "";
    let rec;
    try {
      rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    } catch {
      stream.getTracks().forEach((tr) => tr.stop());
      setError("start");
      return "start";
    }
    streamRef.current = stream;
    recRef.current = rec;
    chunksRef.current = [];
    rec.ondataavailable = (e) => { if (e.data?.size) chunksRef.current.push(e.data); };
    rec.start(250);

    // Live level: an analyser on the same stream, written to the CSS var every
    // frame (cheap, no re-render) and to React state at ~12 Hz for the meter.
    try {
      const ctx = new AudioContext();
      audioCtxRef.current = ctx;
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const buf = new Float32Array(analyser.fftSize);
      let frame = 0;
      const tick = () => {
        analyser.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length);
        const lvl = Math.min(1, Math.max(0, (rms - 0.012) * 7));
        document.documentElement.style.setProperty("--mic-level", lvl.toFixed(3));
        if (frame++ % 5 === 0) setLevel(lvl);
        rafRef.current = requestAnimationFrame(tick);
      };
      tick();
    } catch { /* meter is best-effort; the recording itself is fine */ }

    setRecording(true);
    return true;
  }, []);

  /* Stops and resolves with the clip Blob (null when empty/already stopped). */
  const stop = useCallback(() => new Promise((resolve) => {
    const rec = recRef.current;
    if (!rec || rec.state === "inactive") {
      cleanup();
      setRecording(false);
      resolve(null);
      return;
    }
    rec.onstop = () => {
      const blob = new Blob(chunksRef.current, { type: rec.mimeType || "audio/webm" });
      cleanup();
      setRecording(false);
      resolve(blob.size ? blob : null);
    };
    rec.stop();
  }), [cleanup]);

  /* Throws the clip away without delivering it. */
  const cancel = useCallback(() => {
    const rec = recRef.current;
    if (rec && rec.state !== "inactive") {
      rec.onstop = () => cleanup();
      rec.stop();
    } else {
      cleanup();
    }
    setRecording(false);
  }, [cleanup]);

  return { recording, level, error, start, stop, cancel };
}
