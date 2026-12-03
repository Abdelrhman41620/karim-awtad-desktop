/* useAskAutoHide — fullscreen-minimal composer visibility: hides ~2s after the
   mouse leaves the bottom zone, reveals within ~60px of the bottom or on any
   keypress, and never hides while the composer is busy.
   No jsdom here (react-test-renderer runs in node), so window/document are
   minimal stubs that record listeners and let the tests fire events. */
import { act, create } from "react-test-renderer";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useAskAutoHide } from "./useKarimUi";

const HEIGHT = 800;
let listeners, view, shown;
const realWindow = global.window, realDocument = global.document;

function stubDom() {
  listeners = {};
  const on = (map) => ({
    addEventListener: (t, f) => { (map[t] ||= []).push(f); },
    removeEventListener: (t, f) => { map[t] = (map[t] || []).filter((x) => x !== f); },
  });
  global.window = { innerHeight: HEIGHT, ...on(listeners) };
  global.document = on(listeners);
}
const fire = (type, ev = {}) => act(() => { (listeners[type] || []).forEach((f) => f(ev)); });

function mount(enabled = true, busy = false) {
  const Harness = () => { shown = useAskAutoHide(enabled, busy); return null; };
  act(() => { view = create(<Harness />); });
}

beforeEach(() => { vi.useFakeTimers(); stubDom(); });
afterEach(() => {
  act(() => { view.unmount(); });
  vi.useRealTimers();
  global.window = realWindow; global.document = realDocument;
});

it("starts hidden, reveals near the bottom, hides 2s after the mouse leaves", () => {
  mount(true, false);
  expect(shown).toBe(false);
  fire("mousemove", { clientY: HEIGHT - 30 });   // inside the ~60px approach zone
  expect(shown).toBe(true);
  fire("mousemove", { clientY: HEIGHT - 400 });  // away: countdown starts
  expect(shown).toBe(true);
  act(() => { vi.advanceTimersByTime(2100); });
  expect(shown).toBe(false);
});

it("reveal zone is ~60px: a move just above it does NOT reveal", () => {
  mount(true, false);
  fire("mousemove", { clientY: HEIGHT - 120 });
  expect(shown).toBe(false);
});

it("any keypress brings the composer back", () => {
  mount(true, false);
  expect(shown).toBe(false);
  fire("keydown");
  expect(shown).toBe(true);
});

it("never hides while the composer is busy (unsent text / recording / transcript)", () => {
  mount(true, true);
  expect(shown).toBe(true);                      // busy pins it open from the start
  fire("mousemove", { clientY: HEIGHT - 400 });
  act(() => { vi.advanceTimersByTime(5000); });
  expect(shown).toBe(true);
});

it("stays visible when auto-hide is disabled (askBar always / non-minimal)", () => {
  mount(false, false);
  expect(shown).toBe(true);
});
