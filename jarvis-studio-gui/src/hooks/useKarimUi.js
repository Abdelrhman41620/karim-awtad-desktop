/* useKarimUi — Karim's live look. The defaults below ship in the app; a small JSON file
   (karim-ui.json at the repo root, served from raw.githubusercontent.com) overrides
   them, and the app re-reads it every minute and whenever the window gains focus. So a
   tweak (hide something, change the layout, turn fullscreen off) is one edit to that
   file: no new version, no reinstall. A last good copy is kept in localStorage so the
   app still looks right offline. Unknown keys are ignored; bad values fall back. */

import { useEffect, useState } from "react";

export const KARIM_UI_URL =
  "https://raw.githubusercontent.com/Abdelrhman41620/karim-awtad-desktop/main/karim-ui.json";
const CACHE_KEY = "karim-ui-v1";
const POLL_MS = 60_000;

export const KARIM_UI_DEFAULTS = {
  minimal: true,          // only the orb and its text; everything else reveals at the edges
  edgeReveal: true,       // false = the hidden parts stay hidden until toggled elsewhere
  fullscreen: true,
  background: "none",     // none | grid | aurora (anything else = none)
  showClock: false,
  showStarters: false,
  showHeader: true,       // used when minimal is false, or revealed at the top edge
  showSidePanels: true,   // used when minimal is false, or revealed at the side edges
  askBar: "auto",         // auto (reveals at the bottom edge) | always | hidden
  alwaysListen: true,     // listen continuously; wake by saying "هاي كريم" / "يا كريم"
  cornerOrb: true,        // working in other apps: Karim appears as a small orb bottom-right
  lowPower: false,        // weak PC: a calm static scene — no aurora, lean or drift animations
  minimizeAfterStartup: true,  // after the start-up chat, step aside to the corner orb
};

const BG = ["none", "grid", "aurora"];
const ASK = ["auto", "always", "hidden"];

export function sanitizeKarimUi(raw) {
  const out = { ...KARIM_UI_DEFAULTS };
  if (!raw || typeof raw !== "object") return out;
  for (const k of Object.keys(KARIM_UI_DEFAULTS)) {
    if (!(k in raw)) continue;
    const v = raw[k], d = KARIM_UI_DEFAULTS[k];
    if (typeof d === "boolean" && typeof v === "boolean") out[k] = v;
    else if (k === "background" && BG.includes(v)) out[k] = v;
    else if (k === "askBar" && ASK.includes(v)) out[k] = v;
  }
  return out;
}

function cached() {
  try { return sanitizeKarimUi(JSON.parse(localStorage.getItem(CACHE_KEY))); }
  catch { return { ...KARIM_UI_DEFAULTS }; }
}

export function useKarimUi() {
  const [ui, setUi] = useState(cached);
  useEffect(() => {
    let dead = false;
    const pull = async () => {
      try {
        const r = await fetch(`${KARIM_UI_URL}?t=${Date.now()}`, { cache: "no-store" });
        if (!r.ok) return;
        const next = sanitizeKarimUi(await r.json());
        if (dead) return;
        localStorage.setItem(CACHE_KEY, JSON.stringify(next));
        setUi((cur) => (JSON.stringify(cur) === JSON.stringify(next) ? cur : next));
      } catch { /* offline: keep what we have */ }
    };
    pull();
    const id = setInterval(pull, POLL_MS);
    window.addEventListener("focus", pull);
    return () => { dead = true; clearInterval(id); window.removeEventListener("focus", pull); };
  }, []);
  return ui;
}

/* Which edges the mouse is at (with a little stickiness so a panel doesn't vanish
   under the cursor). */
export function useEdgeReveal(enabled) {
  const [edge, setEdge] = useState({ top: false, bottom: false, side: false });
  useEffect(() => {
    if (!enabled) { setEdge({ top: false, bottom: false, side: false }); return undefined; }
    const onMove = (e) => {
      const w = window.innerWidth, h = window.innerHeight;
      setEdge((cur) => {
        const top = e.clientY <= (cur.top ? 90 : 6);
        const bottom = e.clientY >= h - (cur.bottom ? 110 : 6);
        const side = e.clientX <= (cur.side ? 320 : 6) || e.clientX >= w - (cur.side ? 320 : 6);
        return top === cur.top && bottom === cur.bottom && side === cur.side ? cur : { top, bottom, side };
      });
    };
    const onLeave = () => setEdge({ top: false, bottom: false, side: false });
    window.addEventListener("mousemove", onMove);
    document.addEventListener("mouseleave", onLeave);
    return () => { window.removeEventListener("mousemove", onMove); document.removeEventListener("mouseleave", onLeave); };
  }, [enabled]);
  return edge;
}
