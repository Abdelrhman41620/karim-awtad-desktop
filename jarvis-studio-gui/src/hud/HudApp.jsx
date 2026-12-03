import HeaderTools from "./HeaderTools";
/* HudApp.jsx — the home screen: a header (menus + quick controls), JARVIS at the
   centre (time, the orb, what it's doing, its last reply and an ask box), and the
   live cards in a column on each side. Responsive: it lays out for the window
   rather than scaling a fixed picture. App owns every open/collapse state so
   JARVIS can drive the screen by voice; `screen` (Customize) holds the look (colours,
   font, corners, glow, card style, centrepiece, gauges, background) and the layout
   (density, which cards show, and where — drag a card's header to move it). */

import { useState, useEffect, useRef } from "react";
import { useVoiceRecorder } from "../hooks/useVoiceRecorder";
import "./hud.css";
import "./home.css";
import Orb from "./Orb";
import Reactor, { Waveform } from "./Reactor";
import "./ironman.css";
import "./responsive.css";
import { plainPreview as plain } from "../utils/markdown";
import { Icon } from "./icons";
import {
  DEFAULT_TELEMETRY, SystemWidget, PowerWidget, AgendaWidget, WeatherWidget, NetworkWidget, LogWidget,
  useCardDrop,
} from "./widgets";
import { SkillsOverlay, CapabilitiesOverlay, PowerOverlay, ChatOverlay, MemoryOverlay,
  AgentRow } from "./HudPanels";
import { agentPick } from "./agents";
import LocalModelOffer from "./LocalModelOffer";
import { SOURCE_LABEL } from "../utils/taskSource";
import { useWindowVisibility } from "../hooks/useWindowVisibility";
import { useI18n } from "../i18n";
import { useKarimUi, useEdgeReveal, useAskAutoHide } from "../hooks/useKarimUi";
import "./minimal.css";

/* Theme defaults (App recolours them from the user's screen settings). */
export const DIRECTIONS = [
  { id: "default", name: "Karim", accent: "#00e5ff", accent2: "#6fe9ff", rgb: [0, 229, 255] },
];

const STATUS_KEYS = ["idle", "listening", "thinking", "speaking", "working"];
const STARTER_KEYS = ["starter.1", "starter.2", "starter.3"];

function greeting(h, t) {
  return t(h < 5 ? "greet.evening" : h < 12 ? "greet.morning" : h < 17 ? "greet.afternoon" : "greet.evening");
}

/* Ticks on its own so the rest of the screen doesn't re-render every second. */
function HeroClock({ active }) {
  const { t, lang } = useI18n();
  const locale = lang === "ar" ? "ar-EG" : [];
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, [active]);
  const parts = new Intl.DateTimeFormat(locale, { hour: "numeric", minute: "2-digit" }).formatToParts(now);
  const time = parts.filter((p) => p.type !== "dayPeriod").map((p) => p.value).join("").trim();
  const period = parts.find((p) => p.type === "dayPeriod")?.value;
  return (
    <div className="hero-clock">
      <div className="hero-greet">{greeting(now.getHours(), t)}</div>
      <div className="hero-time">{time}{period && <span>{period}</span>}</div>
      <div className="hero-date">{now.toLocaleDateString(locale, { weekday: "long", month: "long", day: "numeric" })}</div>
    </div>
  );
}

/* The ask box: a message goes straight to JARVIS and the reply appears above it. */
export function AskBar({ inputRef, onSend, onListen, onUpload, voice, status, placeholder, onBusyChange }) {
  const { t } = useI18n();
  const [text, setText] = useState("");
  // idle | recording | transcribing — the composer voice-clip flow
  const [phase, setPhase] = useState("idle");
  const [voiceErr, setVoiceErr] = useState("");     // coded: permission|upload|empty|unsupported|start
  const [fromVoice, setFromVoice] = useState(false);
  const rec = useVoiceRecorder();
  const fileRef = useRef(null);
  const seenVoice = useRef(null);

  // Busy = unsent text, recording/transcribing, a transcript awaiting confirm,
  // or a voice error banner: the auto-hiding composer must stay up for all of these.
  useEffect(() => {
    onBusyChange?.(text.trim() !== "" || phase !== "idle" || fromVoice || voiceErr !== "");
  }, [text, phase, fromVoice, voiceErr, onBusyChange]);

  // The backend's transcript lands IN THE COMPOSER for confirm/edit — it is
  // never sent on its own. Errors are shown, never replaced with a guess.
  useEffect(() => {
    const r = voice?.result;
    if (!r || r.id === seenVoice.current) return;
    seenVoice.current = r.id;
    setPhase("idle");
    if (r.text) {
      setText(r.text);
      setFromVoice(true);
      inputRef?.current?.focus();
    } else {
      setVoiceErr(r.error || "empty");
    }
  }, [voice?.result, inputRef]);

  const submit = (e) => {
    e.preventDefault();
    const txt = text.trim();
    if (!txt) return;
    onSend(txt);
    setText("");
    setFromVoice(false);
    setVoiceErr("");
  };
  const pickFile = (e) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (f && onUpload) onUpload(f, text.trim());
    setText("");
    setFromVoice(false);
  };

  const startVoice = async () => {
    setVoiceErr("");
    setText("");
    setFromVoice(false);
    const ok = await rec.start();
    if (ok === true) setPhase("recording");
    else setVoiceErr(ok || "start");
  };
  const stopVoice = async () => {
    setPhase("transcribing");
    const blob = await rec.stop();
    if (blob) voice?.send(blob);
    else { setPhase("idle"); setVoiceErr("empty"); }
  };
  const cancelVoice = () => { rec.cancel(); setPhase("idle"); };
  const retryVoice = () => { setText(""); setFromVoice(false); startVoice(); };

  if (phase === "recording") {
    return (
      <div className="ask ask--recording" role="group" aria-label={t("voice.recording")}>
        <span className="ask-rec-dot" aria-hidden="true" />
        <span className="ask-rec-meter" aria-hidden="true">
          <span style={{ transform: `scaleX(${Math.max(0.02, rec.level)})` }} />
        </span>
        <span className="ask-rec-label">{t("voice.recording")}</span>
        <button type="button" className="ask-btn" onClick={cancelVoice}
                aria-label={t("voice.cancel")} title={t("voice.cancel")}>
          <Icon name="close" size={16} />
        </button>
        <button type="button" className="ask-btn ask-btn--send" onClick={stopVoice}
                aria-label={t("voice.stop")} title={t("voice.stop")}>
          <Icon name="check" size={17} />
        </button>
      </div>
    );
  }
  if (phase === "transcribing") {
    return (
      <div className="ask ask--recording ask--busy" role="status">
        <span className="ask-rec-spin" aria-hidden="true" />
        <span className="ask-rec-label">{t("voice.transcribing")}</span>
      </div>
    );
  }
  return (
    <>
      <form className="ask" onSubmit={submit}>
        <input ref={inputRef} value={text} onChange={(e) => { setText(e.target.value); setFromVoice(false); }}
               placeholder={placeholder || t("ask.placeholder")} aria-label={t("ask.label")} />
        {!text && <kbd className="ask-kbd" title={t("ask.slashTitle")}>/</kbd>}
        {fromVoice && text.trim() && (
          <button type="button" className="ask-btn" onClick={retryVoice}
                  aria-label={t("voice.retry")} title={t("voice.retry")}>
            <Icon name="restart" size={16} />
          </button>
        )}
        <button type="button" className={`ask-btn${status === "listening" ? " is-on" : ""}`}
                onClick={startVoice} aria-label={t("voice.record")} title={t("voice.recordTitle")}>
          <Icon name="mic" size={17} />
        </button>
        {onUpload && (
          <>
            <input ref={fileRef} type="file" accept="image/*,.pdf,.txt,.md,.csv,.json,.log"
                   onChange={pickFile} style={{ display: "none" }} />
            <button type="button" className="ask-btn" onClick={() => fileRef.current?.click()}
                    aria-label={t("ask.attach")} title={t("ask.attach")}>
              <Icon name="attach" size={17} />
            </button>
          </>
        )}
        <button type="submit" className="ask-btn ask-btn--send" disabled={!text.trim()} aria-label={t("ask.send")} title={t("ask.send")}>
          <Icon name="send" size={17} />
        </button>
      </form>
      {voiceErr && (
        <div className="ask-voice-err" role="alert">
          {t(`voice.${voiceErr}`, null, t("voice.empty"))}
          <button type="button" onClick={retryVoice}>{t("voice.retry")}</button>
        </div>
      )}
    </>
  );
}

const NAV = [
  { id: "chat", label: "nav.chat", icon: "chat" },
  { id: "memory", label: "nav.memory", icon: "memory" },
  { id: "skills", label: "nav.skills", icon: "skills" },
  { id: "caps", label: "nav.caps", icon: "caps" },
];

export function JarvisHUD({
  config,
  screen,                       // home-screen look & layout (see the header comment)
  onArrange,                    // a card was dragged: the new {left, right} order
  onOpenHandsFree,
  toolbar,                      // the quick controls (App owns their state)
  // live data
  status = "idle",
  activeTask,                   // the running autopilot task {goal, source, …}, if any
  agentMode = false,            // agent mode (agents.py): the Agents switch and the agent row
  activeAgent = "auto",         // the agent picked on the row ("auto" = the coordinator)
  onToggleAgents,
  onPickAgent,
  telemetry,
  weather,
  netInfo,
  schedule,
  messages = [],
  commands = [],
  recordings = {},
  isConnected = false,
  allowedDirs = [],
  // collapsible card state (controlled by App so JARVIS can toggle them)
  panels = {}, onTogglePanel,
  // overlays (App owns these so JARVIS can drive them too)
  chatOpen, setChatOpen,
  skillsOpen, setSkillsOpen,
  onOpenCamera,
  capsOpen, setCapsOpen,
  powerOpen, setPowerOpen,
  memoryOpen, setMemoryOpen,
  // handlers
  onSend,
  onAsk,                        // send a message and show the chat (Capabilities "Try")
  onNotify,                     // brief confirmation toast
  onStop,
  onListen,
  onReset,
  onUpload,
  voice,                       // { result, send } — composer voice-clip flow
  taskModelTiers = [],
  taskTier = "auto",            // the saved model level (chat picker ↔ Settings)
  onTaskTier,
  runAction,
  localModel,                  // the local-model offer (backend `local_model` events)
  onLocalModel,                // (command) => ask the backend to check/install it
  onSaveDirs,
  // conversation history ("Recents")
  conversations = [],
  onNewChat,
  onOpenConversation,
  onDeleteConversation,
  onRefreshConversations,
  onClearConversations,
  // memory view
  memory, onRemember, onForget, onSaveRoutine, onRunRoutine, routineResult,
}) {
  const { t, lang, dir, setLang } = useI18n();
  const kui = useKarimUi();
  const edge = useEdgeReveal(kui.minimal && kui.edgeReveal);
  const [askFocus, setAskFocus] = useState(false);
  // Composer busy = unsent text, recording, transcript awaiting confirm, voice error.
  const [composerBusy, setComposerBusy] = useState(false);
  // Fullscreen minimal: the bar hides after ~2s away from the bottom zone and
  // slides back on approach (~60px) or any keypress; never while busy.
  const askAuto = useAskAutoHide(kui.minimal && kui.edgeReveal && kui.askBar === "auto", composerBusy);
  const askReveal = kui.minimal && kui.edgeReveal && kui.askBar === "auto" ? askAuto : edge.bottom;
  const c = config;
  const d = telemetry || DEFAULT_TELEMETRY;
  const askRef = useRef(null);
  const p = (k, def = true) => (panels[k] === undefined ? def : panels[k]);
  const tog = (k) => (v) => onTogglePanel && onTogglePanel(k, v);
  const closeMemory = () => setMemoryOpen(false);

  // Screen config: the look, then the layout (visibility + per-side order + density).
  const sc = screen || {};
  const vis = sc.panels || {};
  const order = sc.order || { left: ["system", "power", "agenda"], right: ["weather", "network", "terminal"] };
  const background = kui.background;
  const visible = useWindowVisibility();
  const density = sc.density || "normal";
  const hudCards = sc.cards === "hud";
  const reactor = sc.core === "reactor";
  const Core = reactor ? Reactor : Orb;
  const rings = sc.gauges === "rings";
  const lookStyle = {
    "--ac": c.accent, "--ac2": c.accent2,
    "--h-r": `${sc.corners ?? 14}px`,
    "--glow": (sc.glow ?? 40) / 100,
    // the backend only keeps a base64 image data: URL, so it can't break out of url("")
    ...(background === "image" && sc.image ? { "--bg-img": `url("${sc.image}")` } : {}),
  };
  const shown = (key) => vis[key] !== false;
  const [drop, dropZone] = useCardDrop(order, (o) => onArrange && onArrange(o));

  // Typing anywhere puts the cursor in the ask box (and reveals it in minimal mode);
  // "/" does the same without typing the slash. Off while something overlays the home.
  const overlayOpen = chatOpen || skillsOpen || capsOpen || powerOpen || memoryOpen;
  useEffect(() => {
    const onKey = (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || overlayOpen) return;
      const printable = e.key.length === 1 && e.key !== " ";
      if (e.key !== "/" && !printable) return;
      const t = e.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      if (document.querySelector(".settings-overlay, .cmdk-overlay, .perm-overlay")) return;
      if (e.key === "/") e.preventDefault();
      // No preventDefault for real characters: focusing during keydown redirects
      // the keypress, so the first letter lands in the box.
      askRef.current?.focus({ preventScroll: true });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [overlayOpen]);

  const CARDS = {
    system: <SystemWidget key="system" d={d} live={!!telemetry} open={p("system")} onToggle={tog("system")} rings={rings} />,
    power: <PowerWidget key="power" d={d} open={p("power")} onToggle={tog("power")} rings={rings} />,
    agenda: <AgendaWidget key="agenda" items={schedule} open={p("agenda")} onToggle={tog("agenda")} runAction={runAction} />,
    weather: <WeatherWidget key="weather" weather={weather} open={p("weather")} onToggle={tog("weather")} />,
    network: <NetworkWidget key="network" d={d} live={!!telemetry} netInfo={netInfo} open={p("network")} onToggle={tog("network")} />,
    terminal: <LogWidget key="terminal" commands={commands} open={p("terminal", false)} onToggle={tog("terminal")} />,
  };
  const column = (side) => {
    const cards = (order[side] || []).filter(shown).filter((k) => CARDS[k]);
    const line = <div key="drop" className="card-drop" aria-hidden="true" />;
    const wrap=(k)=><div key={k} data-gesture-card={k} style={{display:"contents"}}>{CARDS[k]}</div>;
    const out = cards.flatMap((k) => (drop?.side === side && drop.before === k ? [line, wrap(k)] : [wrap(k)]));
    return drop?.side === side && !cards.includes(drop.before) ? [...out, line] : out;
  };

  // A task from the phone runs without a turn of its own here, so the status can be
  // idle while it works: the running task still says what JARVIS is doing.
  const shownStatus = status === "idle" && activeTask ? "working" : status;
  const statusKey = STATUS_KEYS.includes(shownStatus) ? shownStatus : "idle";
  const title = t(`status.${statusKey}.title`);
  const hint = t(`status.${statusKey}.hint`, { core: t(reactor ? "reactor" : "orb") });
  const busy = shownStatus !== "idle";
  const taskLine = activeTask
    ? `${SOURCE_LABEL[activeTask.source] ? `${SOURCE_LABEL[activeTask.source]}: ` : ""}${activeTask.goal}`
    : "";
  const lastReplyAt = messages.map((m) => m.role === "jarvis").lastIndexOf(true);
  const lastReply = lastReplyAt >= 0 ? messages[lastReplyAt] : null;
  const lastAsk = [...messages.slice(0, lastReplyAt >= 0 ? lastReplyAt : messages.length)].reverse()
    .find((m) => m.role === "user");
  const replyText = lastReply ? plain(lastReply.text) : "";
  const replyExtras = lastReply?.actions?.length || 0;
  const openNav = {
    chat: [chatOpen, () => setChatOpen(true)],
    memory: [memoryOpen, () => setMemoryOpen(true)],
    skills: [skillsOpen, () => setSkillsOpen(true)],
    caps: [capsOpen, () => setCapsOpen(true)],
  };

  return (
    <div data-status={shownStatus} className={`hud home${kui.minimal ? " home--minimal" : ""}${kui.lowPower ? " home--low-power" : ""}${visible ? "" : " home--suspended"}${edge.top || !kui.minimal ? " show-top" : ""}${edge.side || !kui.minimal ? " show-side" : ""}${askReveal || askFocus || kui.askBar === "always" || !kui.minimal ? " show-ask" : ""}${!kui.showHeader ? " no-header" : ""}${!kui.showSidePanels ? " no-side" : ""}${kui.askBar === "hidden" ? " ask-hidden" : ""} home--bg-${background} home--${density} home--font-${sc.font || "clean"} home--cards-${sc.cards || "clean"}`}
         style={lookStyle} dir={dir} lang={lang}>
      <div className="home-bg" aria-hidden="true" />
      {hudCards && <div className="im-frame" aria-hidden="true" />}

      <header className="home-top">
        <button type="button" className="home-hands-free" onClick={onOpenHandsFree}>{t("hud.handsFree")}</button>
        <div className="home-brand">
          <span className="home-logo" aria-hidden />
          <span className="home-name">Karim</span>
          <span className={`home-conn${isConnected ? " is-on" : ""}`}>{isConnected ? t("hud.online") : t("hud.offline")}</span>
          <button type="button" className={`home-conn home-conn--btn${agentMode ? " is-on" : ""}`}
                  onClick={onToggleAgents} aria-pressed={agentMode}
                  title={agentMode ? t("hud.agentsOn") : t("hud.agentsOff")}>{t("hud.agents")}</button>
          <button type="button" className="home-conn home-conn--btn" onClick={() => setLang(lang === "ar" ? "en" : "ar")}
                  title={t("lang.toggleTitle")} aria-label={t("lang.toggleTitle")}>{t("lang.toggle")}</button>
        </div>
        <nav className="home-nav" aria-label={t("hud.menus")}>
          {NAV.map((n) => (
            <button key={n.id} data-gesture-safe="true" className={`home-nav-btn${openNav[n.id][0] ? " is-on" : ""}`}
                    onClick={openNav[n.id][1]} title={t(n.label)}>
              <Icon name={n.icon} size={16} /><span>{t(n.label)}</span>
            </button>
          ))}
        </nav>
        <HeaderTools>{toolbar}</HeaderTools>
      </header>

      <main className="home-main">
        <aside className="home-col home-col--left" aria-label="Left cards" {...dropZone("left")}>{column("left")}</aside>

        <section className="home-hero" aria-label="Karim">
          {(kui.showClock || !kui.minimal) && <HeroClock active={visible} />}
          <Core active={visible} status={shownStatus} rgb={c.rgb} onClick={busy ? onStop : onListen}
                label={busy ? t("orb.stop") : t("orb.talk")} />
          <div className="hero-status" role="status">
            {hudCards && <Waveform status={shownStatus} />}
            <div className={`hero-title hero-title--${shownStatus}`}><span className="hero-dot" />{title}</div>
            <div className="hero-hint">{shownStatus === "working" && taskLine ? taskLine : hint}</div>
          </div>

          {lastReply && (
            <button type="button" className="hero-reply" onClick={() => setChatOpen(true)} title={t("reply.open")}>
              {lastAsk && <span className="hero-reply-q">{plain(lastAsk.text)}</span>}
              <span className="hero-reply-a">
                {replyText || (lastReply.streaming ? "…" : replyExtras ? t("reply.done") : "…")}
              </span>
              <span className="hero-reply-more">
                {replyExtras > 0 && t(replyExtras === 1 ? "reply.results.one" : "reply.results.many", { n: replyExtras })}{t("reply.openLink")}
                <Icon name="arrowRight" size={13} />
              </span>
            </button>
          )}

          {agentMode && <AgentRow active={activeAgent} onPick={onPickAgent} />}
          <div className="ask-wrap" onFocus={() => setAskFocus(true)} onBlur={() => setAskFocus(false)}>
          <AskBar inputRef={askRef} onSend={(t) => onSend(t)} onListen={onListen} onUpload={onUpload} voice={voice} status={status} onBusyChange={setComposerBusy}
                  placeholder={agentMode && activeAgent !== "auto"
                    ? t("ask.agent", { name: agentPick(activeAgent).name }) : t("ask.placeholder")} />
          </div>

          <LocalModelOffer state={localModel} onCommand={onLocalModel} />

          {messages.length === 0 && kui.showStarters && (
            <div className="hero-starters">
              {STARTER_KEYS.map((k) => (
                <button key={k} className="hero-starter" onClick={() => onSend(t(k))}>{t(k)}</button>
              ))}
            </div>
          )}
          {hudCards && <div className="im-tag" aria-hidden="true">Just A Rather Very Intelligent System</div>}
        </section>

        <aside className="home-col home-col--right" aria-label="Right cards" {...dropZone("right")}>{column("right")}</aside>
      </main>

      {/* ── overlays ── */}
      <SkillsOverlay
        open={skillsOpen} onClose={() => setSkillsOpen(false)}
        recordings={recordings} runAction={runAction}
        allowedDirs={allowedDirs} onSaveDirs={onSaveDirs}
        onOpenHandsFree={onOpenHandsFree} onOpenCamera={onOpenCamera}
        onShowResult={() => { setSkillsOpen(false); setChatOpen(true); }}
      />
      <CapabilitiesOverlay open={capsOpen} onClose={() => setCapsOpen(false)} onAsk={onAsk} />
      <PowerOverlay open={powerOpen} onClose={() => setPowerOpen(false)} runAction={runAction} />
      <MemoryOverlay
        open={memoryOpen} onClose={closeMemory} memory={memory}
        onRemember={onRemember} onForget={onForget}
        onSaveRoutine={onSaveRoutine} onRunRoutine={onRunRoutine} routineResult={routineResult}
        onOpenChat={() => { closeMemory(); setChatOpen(true); }}
        onOpenConversation={(id) => { onOpenConversation(id); closeMemory(); setChatOpen(true); }}
      />
      <ChatOverlay
        open={chatOpen} onClose={() => setChatOpen(false)}
        status={status} messages={messages} onSend={onSend} onStop={onStop} onReset={onReset}
        onUpload={onUpload} taskModelTiers={taskModelTiers} runAction={runAction} onNotify={onNotify}
        taskTier={taskTier} onTaskTier={onTaskTier}
        agentMode={agentMode} activeAgent={activeAgent} onPickAgent={onPickAgent}
        conversations={conversations} onNewChat={onNewChat}
        onOpenConversation={onOpenConversation} onDeleteConversation={onDeleteConversation}
        onRefreshConversations={onRefreshConversations} onClearConversations={onClearConversations}
      />
    </div>
  );
}
