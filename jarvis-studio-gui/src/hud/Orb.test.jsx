/* His home-screen spec: the orb shakes when clicked, and the composer sits at
   the bottom of the home screen by default (askBar "always"). */
import { act, create } from "react-test-renderer";
import { expect, it, vi } from "vitest";
import Orb from "./Orb";
import { KARIM_UI_DEFAULTS } from "../hooks/useKarimUi";

it("shakes on pointer down, then settles", async () => {
  vi.useFakeTimers();
  let view;
  await act(async () => {
    view = create(<Orb status="idle" label="Talk" onClick={() => {}} />);
  });
  const orb = view.root.findByProps({ type: "button" });
  expect(orb.props.className).not.toContain("orb--shake");
  await act(async () => { orb.props.onPointerDown(); });
  expect(view.root.findByProps({ type: "button" }).props.className).toContain("orb--shake");
  await act(async () => { vi.advanceTimersByTime(500); });
  expect(view.root.findByProps({ type: "button" }).props.className).not.toContain("orb--shake");
  vi.useRealTimers();
});

it("still fires the click handler (talk/stop) alongside the shake", async () => {
  const onClick = vi.fn();
  let view;
  await act(async () => {
    view = create(<Orb status="listening" label="Stop" onClick={onClick} />);
  });
  await act(async () => { view.root.findByProps({ type: "button" }).props.onClick(); });
  expect(onClick).toHaveBeenCalledTimes(1);
});

it("the composer is visible at the bottom by default (his home-purity spec)", () => {
  expect(KARIM_UI_DEFAULTS.askBar).toBe("always");
  expect(KARIM_UI_DEFAULTS.minimal).toBe(true);
  expect(KARIM_UI_DEFAULTS.showClock).toBe(false);
  expect(KARIM_UI_DEFAULTS.showStarters).toBe(false);
});
