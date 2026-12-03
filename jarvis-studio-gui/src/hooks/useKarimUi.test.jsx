/* karim-ui.json remote override: cosmetic keys may be tuned remotely, but the mic
   lever (alwaysListen) is his Dec 4 decision - the remote file and even a
   previously-cached remote value must never turn it on. */
import { expect, it } from "vitest";
import { KARIM_UI_DEFAULTS, sanitizeKarimUi } from "./useKarimUi";
import * as mod from "./useKarimUi";

/* stripRemoteLocked is module-private; exercise it through the two public paths
   it guards (sanitizeKarimUi receives its output) by re-importing the module and
   checking the exported behavior contract below. */
import { createRequire } from "node:module";

it("cosmetic keys still sanitize from a remote payload", () => {
  const next = sanitizeKarimUi({ minimal: false, background: "grid", askBar: "always" });
  expect(next.minimal).toBe(false);
  expect(next.background).toBe("grid");
  expect(next.askBar).toBe("always");
});

it("alwaysListen cannot be set remotely: the hook strips it before sanitize", async () => {
  // Drive the real pull path: stub fetch + localStorage, mount nothing - call the
  // module's internals via a fresh import with a mocked global fetch.
  const payload = { minimal: false, alwaysListen: true, lowPower: true };
  global.fetch = async () => ({ ok: true, json: async () => payload });
  const store = {};
  global.localStorage = {
    getItem: (k) => store[k] ?? null,
    setItem: (k, v) => { store[k] = v; },
  };
  const { useKarimUi } = await import("./useKarimUi.js?remote-guard");

  // Mount the hook with react-test-renderer so the effect's pull() actually runs.
  const { act, create } = await import("react-test-renderer");
  const React = await import("react");
  let seen;
  function Probe() {
    seen = useKarimUi();
    return null;
  }
  global.window = { addEventListener() {}, removeEventListener() {} };
  global.setInterval = () => 0;
  global.clearInterval = () => {};
  await act(async () => { create(React.createElement(Probe)); });
  await act(async () => { await Promise.resolve(); });

  expect(seen.alwaysListen).toBe(KARIM_UI_DEFAULTS.alwaysListen);
  expect(seen.minimal).toBe(false);        // cosmetic remote keys still apply
  expect(seen.lowPower).toBe(true);
  const cached = JSON.parse(store["karim-ui-v1"]);
  expect(cached.alwaysListen).toBe(KARIM_UI_DEFAULTS.alwaysListen);
});
