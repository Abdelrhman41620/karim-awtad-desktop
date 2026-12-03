import { act, create } from "react-test-renderer";
import { expect, it, vi } from "vitest";

// The recorder is mocked: these tests cover the composer's voice-clip FLOW —
// record → upload → transcript lands in the input for confirm/edit, never
// auto-sent; failures are shown, with a retry.
const recorder = { recording: false, level: 0.5, error: "", start: vi.fn(), stop: vi.fn(), cancel: vi.fn() };
vi.mock("../hooks/useVoiceRecorder", () => ({ useVoiceRecorder: () => recorder }));

import { AskBar } from "./HudApp";

const textOf = (node) => typeof node === "string" ? node : (node.children || []).map(textOf).join("");

function resetRecorder() {
  recorder.start = vi.fn(async () => true);
  recorder.stop = vi.fn(async () => new Blob(["x"], { type: "audio/webm" }));
  recorder.cancel = vi.fn();
}

it("records, uploads, and puts the transcript in the composer WITHOUT sending it", async () => {
  resetRecorder();
  const onSend = vi.fn();
  const send = vi.fn();
  let view;
  await act(async () => {
    view = create(<AskBar inputRef={{ current: null }} onSend={onSend} voice={{ result: null, send }} />);
  });
  const micBtn = () => view.root.findAllByType("button").find((b) => b.props["aria-label"] === "Record a voice clip");
  await act(async () => { micBtn().props.onClick(); });
  expect(recorder.start).toHaveBeenCalledOnce();
  expect(textOf(view.root)).toContain("Recording…");

  await act(async () => {
    view.root.findAllByType("button").find((b) => b.props["aria-label"] === "Done — transcribe it").props.onClick();
  });
  expect(send).toHaveBeenCalledOnce();
  expect(textOf(view.root)).toContain("Transcribing…");

  await act(async () => {
    view.update(<AskBar inputRef={{ current: null }} onSend={onSend} voice={{ result: { id: 1, text: "أهلا يا كريم" }, send }} />);
  });
  const input = view.root.findByType("input");
  expect(input.props.value).toBe("أهلا يا كريم");
  expect(onSend).not.toHaveBeenCalled();   // the user confirms first — never auto-send

  await act(async () => { view.root.findByType("form").props.onSubmit({ preventDefault: () => {} }); });
  expect(onSend).toHaveBeenCalledWith("أهلا يا كريم");
  await act(async () => view.unmount());
});

it("shows an empty transcript as 'did not catch that' with a retry, never inventing text", async () => {
  resetRecorder();
  const onSend = vi.fn();
  let view;
  await act(async () => {
    view = create(<AskBar inputRef={{ current: null }} onSend={onSend} voice={{ result: { id: 2, error: "empty" }, send: vi.fn() }} />);
  });
  expect(textOf(view.root)).toContain("Didn't catch that");
  expect(view.root.findByType("input").props.value).toBe("");
  expect(onSend).not.toHaveBeenCalled();
  const retry = view.root.findAllByType("button").find((b) => textOf(b) === "Re-record");
  expect(retry).toBeTruthy();
  await act(async () => view.unmount());
});

it("shows a mic-permission failure instead of recording", async () => {
  resetRecorder();
  recorder.start = vi.fn(async () => "permission");
  let view;
  await act(async () => {
    view = create(<AskBar inputRef={{ current: null }} onSend={vi.fn()} voice={{ result: null, send: vi.fn() }} />);
  });
  await act(async () => {
    view.root.findAllByType("button").find((b) => b.props["aria-label"] === "Record a voice clip").props.onClick();
  });
  expect(textOf(view.root)).toContain("microphone is blocked");
  await act(async () => view.unmount());
});
