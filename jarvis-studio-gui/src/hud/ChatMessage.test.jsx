import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ChatMessage } from "./HudPanels";

const base = { role: "user", text: "افتح يوتيوب", id: 1, ts: Date.UTC(2026, 11, 3, 21, 30) };

describe("ChatMessage WhatsApp-style meta", () => {
  it("sent message: one tick, no reaction", () => {
    const html = renderToStaticMarkup(<ChatMessage m={{ ...base, state: "sent" }} />);
    expect(html).toContain("cmsg-ticks");
    expect(html).toContain("✓");
    expect(html).not.toContain("✓✓");
    expect(html).not.toContain("cmsg-react");
  });

  it("received: double blue tick + 👀 reaction", () => {
    const html = renderToStaticMarkup(<ChatMessage m={{ ...base, state: "received" }} />);
    expect(html).toContain("✓✓");
    expect(html).toContain("cmsg-ticks--done");
    expect(html).toContain("👀");
  });

  it("done: double blue tick + ✅ reaction", () => {
    const html = renderToStaticMarkup(<ChatMessage m={{ ...base, state: "done" }} />);
    expect(html).toContain("✓✓");
    expect(html).toContain("✅");
    expect(html).not.toContain("👀");
  });

  it("shows the message time when ts is present", () => {
    const html = renderToStaticMarkup(<ChatMessage m={{ ...base, state: "sent" }} />);
    expect(html).toContain("cmsg-meta");
  });

  it("old messages without ts or state render no meta row", () => {
    const html = renderToStaticMarkup(<ChatMessage m={{ role: "user", text: "hi", id: 2 }} />);
    expect(html).not.toContain("cmsg-meta");
    expect(html).not.toContain("cmsg-react");
  });

  it("Jarvis bubble: time but never ticks or reactions", () => {
    const html = renderToStaticMarkup(
      <ChatMessage m={{ role: "jarvis", text: "اتفضل", id: 3, ts: Date.UTC(2026, 11, 3, 21, 31) }} />);
    expect(html).toContain("cmsg-meta");
    expect(html).not.toContain("cmsg-ticks");
    expect(html).not.toContain("cmsg-react");
  });
});
