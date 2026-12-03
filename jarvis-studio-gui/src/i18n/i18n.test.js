import { describe, it, expect, beforeEach } from "vitest";
import { translate, setLang, getLang } from "./index";
import { en, ar } from "./locales";

describe("i18n", () => {
  beforeEach(() => setLang("en"));

  it("defaults to English and switches to Arabic and back", () => {
    expect(getLang()).toBe("en");
    setLang("ar");
    expect(getLang()).toBe("ar");
    setLang("en");
    expect(getLang()).toBe("en");
  });

  it("fills {vars} and falls back to English for a key Arabic lacks", () => {
    expect(translate("en", "ask.agent", { name: "Browser" })).toBe("Ask the Browser agent…");
    expect(translate("ar", "ask.agent", { name: "Browser" })).toContain("Browser");
    expect(translate("ar", "no.such.key", null, "plain")).toBe("plain");
  });

  it("mic-hot indicator strings exist in both languages and name Karim", () => {
    // Review #4: the visible mic indicator must never be a missing key.
    expect(translate("en", "mic.hot")).toContain("Karim");
    expect(translate("ar", "mic.hot")).toContain("كريم");
    expect(translate("ar", "mic.armed")).toContain("الميكروفون");
    expect(translate("en", "mic.armed")).not.toBe("mic.armed");
  });

  it("every Arabic key exists in English except the section texts, and none are empty", () => {
    for (const k of Object.keys(ar)) {
      expect(ar[k].length).toBeGreaterThan(0);
      if (!k.startsWith("settings.") || k.startsWith("settings.group") || ["search", "searchLabel", "none", "close"].includes(k.split(".")[1])) {
        expect(Object.prototype.hasOwnProperty.call(en, k)).toBe(true);
      }
    }
  });
});
