/* Orb.jsx — Karim's presence on the home screen: soft colour fields swirling in a
   sphere, in the theme's accent. Its motion says what Karim is doing (slow when
   idle, ripples while listening, an orbiting arc while thinking or working, a pulse
   while speaking). Pure CSS animation (home.css), so it costs no JS per frame.
   Interactive: leans toward the cursor (one transform write per frame at most) and
   answers clicks with a shake, a ring burst + sparks that are removed after the
   animation. */

import { useEffect, useRef, useState } from "react";

const SPARKS = 8;
const BURST_MS = 750;
const SHAKE_MS = 450;

export default function Orb({ status = "idle", label, onClick }) {
  const ref = useRef(null);
  const [bursts, setBursts] = useState([]);
  // His home-screen spec: the orb shakes when clicked.
  const [shake, setShake] = useState(false);

  // Lean toward the cursor: a gentle pull that grows as the pointer approaches,
  // capped at 9% of the orb's size, eased by the CSS transition on transform.
  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    let raf = 0;
    const onMove = (e) => {
      if (raf) return;
      const { clientX, clientY } = e;
      raf = requestAnimationFrame(() => {
        raf = 0;
        const r = el.getBoundingClientRect();
        const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
        const dx = clientX - cx, dy = clientY - cy;
        const dist = Math.hypot(dx, dy) || 1;
        const pull = Math.min(dist / 240, 1) * r.width * 0.09;
        el.style.setProperty("--lean-x", `${((dx / dist) * pull).toFixed(1)}px`);
        el.style.setProperty("--lean-y", `${((dy / dist) * pull).toFixed(1)}px`);
      });
    };
    const onLeave = () => {
      el.style.setProperty("--lean-x", "0px");
      el.style.setProperty("--lean-y", "0px");
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    document.documentElement.addEventListener("pointerleave", onLeave);
    return () => {
      window.removeEventListener("pointermove", onMove);
      document.documentElement.removeEventListener("pointerleave", onLeave);
      if (raf) cancelAnimationFrame(raf);
    };
  }, []);

  const burst = () => {
    const id = Date.now() + Math.random();
    setBursts((b) => [...b, id]);
    setTimeout(() => setBursts((b) => b.filter((x) => x !== id)), BURST_MS);
    setShake(true);
    setTimeout(() => setShake(false), SHAKE_MS);
  };

  return (
    <button type="button" ref={ref} className={`orb orb--${status}${shake ? " orb--shake" : ""}`}
            onPointerDown={burst} onClick={onClick}
            aria-label={label} title={label}>
      <span className="orb-floor" aria-hidden />
      <span className="orb-halo" aria-hidden />
      <span className="orb-ripple" aria-hidden />
      <span className="orb-ripple orb-ripple--2" aria-hidden />
      <span className="orb-arc" aria-hidden />
      <span className="orb-ball" aria-hidden>
        <span className="orb-swirl">
          <span className="orb-blob orb-blob--a" />
          <span className="orb-blob orb-blob--b" />
          <span className="orb-blob orb-blob--c" />
        </span>
        <span className="orb-shine" />
      </span>
      {bursts.map((id) => (
        <span key={id} className="orb-burst" aria-hidden>
          <span className="orb-burst-ring" />
          {Array.from({ length: SPARKS }).map((_, i) => (
            <span key={i} className="orb-spark" style={{ "--ang": `${(360 / SPARKS) * i}deg` }} />
          ))}
        </span>
      ))}
    </button>
  );
}
