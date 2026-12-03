import React, { lazy, Suspense } from "react";
import ReactDOM from "react-dom/client";

// Bundled HUD fonts (offline, served from 'self' so they satisfy the app CSP).
// Orbitron = display (--disp), Share Tech Mono = mono (--mono), Inter = body (--body).
import "@fontsource/orbitron/400.css";
import "@fontsource/orbitron/500.css";
import "@fontsource/orbitron/600.css";
import "@fontsource/orbitron/700.css";
import "@fontsource/orbitron/800.css";
import "@fontsource/orbitron/900.css";
import "@fontsource/inter/300.css";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "@fontsource/share-tech-mono/400.css";

const App = lazy(() => import("./App"));
const Overlay = lazy(() => import("./Overlay"));
const BrowserPanel = lazy(() => import("./components/BrowserPanel"));
const ControlOverlay = lazy(() => import("./components/ControlOverlay"));
import "./index.css";
import "./ui.css";

// Both windows load the same page. Detect which one we are by reading the
// Tauri-injected window label. Falls back to "main" in browser dev mode.
// In a plain browser you can force the floating overlay with ?overlay (handy for
// previewing/iterating on the pod without the Tauri runtime).
const params = new URLSearchParams(window.location.search);
const forceOverlay = params.has("overlay");
const forceBrowserPanel = params.has("browser-panel");
const forceControlOverlay = params.has("control-overlay");
const windowLabel = forceControlOverlay
  ? "control-overlay"
  : forceBrowserPanel
    ? "browser-panel"
    : forceOverlay
      ? "overlay"
      : (window.__TAURI_INTERNALS__?.metadata?.currentWindow?.label ?? "main");


// Hot patch: a tiny script from our own repo (patches/frontend_patch.js) so small fixes
// reach the app without a new installer. Cached for offline starts; never blocks or
// breaks the app (any failure is ignored). Disable with localStorage karim_hotpatch=0.
(function karimHotPatch() {
  try {
    if (localStorage.getItem("karim_hotpatch") === "0") return;
    const KEY = "karim_frontend_patch";
    const run = (code) => { try { if (code && code.trim()) new Function(code)(); } catch (e) { console.warn("[hotpatch]", e); } };
    const cached = localStorage.getItem(KEY);
    run(cached);
    // Bounded fetch: without a timeout a hanging request sits in WebView2 for a minute.
    const ac = new AbortController();
    const timer = setTimeout(() => ac.abort(), 4000);
    fetch("https://raw.githubusercontent.com/Abdelrhman41620/karim-awtad-desktop/main/patches/frontend_patch.js", { cache: "no-store", signal: ac.signal })
      .then((r) => (r.ok ? r.text() : ""))
      .then((code) => {
        if (code && code.length < 200000 && code !== cached) {
          localStorage.setItem(KEY, code);
          // A cached patch already ran this session: running the new one too would
          // double-apply stateful patches (listeners, intervals). It runs on the
          // next launch instead; only a first-ever patch runs immediately.
          if (!cached || !cached.trim()) run(code);
        }
      })
      .catch(() => {})
      .finally(() => clearTimeout(timer));
  } catch (e) { /* ignore */ }
})();

function Root() {
  if (windowLabel === "overlay") return <Overlay />;
  if (windowLabel === "browser-panel") return <BrowserPanel />;
  if (windowLabel === "control-overlay") return <ControlOverlay />;
  return <App />;
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <Suspense fallback={null}><Root /></Suspense>
  </React.StrictMode>,
);
