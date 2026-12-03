import { act, create } from "react-test-renderer";
import { expect, it, vi } from "vitest";
import LocalModelOffer from "./LocalModelOffer";
import { reduceLocalModel } from "../hooks/useWebSocket";

const textOf = (node) => (typeof node === "string" ? node : (node?.children || []).map(textOf).join(""));

const offer = { stage: "offer", installed: false, ready: false, model: "qwen2.5:3b", model_label: "Qwen2.5 3B", supported: true };

it("asks in one line and downloads nothing until the button is pressed", async () => {
  const onCommand = vi.fn();
  let view;
  await act(async () => { view = create(<LocalModelOffer state={offer} onCommand={onCommand} />); });
  const text = textOf(view.toJSON());
  expect(text).toContain("Install the local model?");
  expect(onCommand).not.toHaveBeenCalled();
  const button = view.root.findAllByType("button").find((node) => textOf(node) === "Install");
  await act(async () => button.props.onClick());
  expect(onCommand).toHaveBeenCalledWith("install");
  await act(async () => view.unmount());
});

it("shows nothing once the model is already there", async () => {
  let view;
  await act(async () => { view = create(<LocalModelOffer state={{ ...offer, installed: true, ready: true }} onCommand={() => {}} />); });
  expect(view.toJSON()).toBeNull();
  await act(async () => view.unmount());
});

it("hides the offer for this launch when the user says not now", async () => {
  let view;
  await act(async () => { view = create(<LocalModelOffer state={offer} onCommand={() => {}} />); });
  const later = view.root.findAllByType("button").find((node) => textOf(node) === "Not now");
  await act(async () => later.props.onClick());
  expect(view.toJSON()).toBeNull();
  await act(async () => view.unmount());
});

it("shows progress while it installs and the reason when it fails", async () => {
  let view;
  await act(async () => {
    view = create(<LocalModelOffer state={{ ...offer, stage: "pulling", percent: 42 }} onCommand={() => {}} />);
  });
  expect(textOf(view.toJSON())).toContain("42");
  await act(async () => {
    view.update(<LocalModelOffer state={{ ...offer, stage: "error", error: "no network" }} onCommand={() => {}} />);
  });
  expect(textOf(view.toJSON())).toContain("no network");
  await act(async () => view.unmount());
});

it("keeps the last progress until a fresh install starts", () => {
  const started = reduceLocalModel(null, { stage: "start" });
  expect(started.percent).toBe(0);
  const pulled = reduceLocalModel(started, { stage: "pulling", percent: 60 });
  expect(pulled.percent).toBe(60);
  expect(pulled.stage).toBe("pulling");
});
