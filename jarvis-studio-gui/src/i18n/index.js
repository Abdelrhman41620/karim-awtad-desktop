/* Tiny i18n layer: one language store (saved on this PC), a hook that re-renders
   on change, and t(key, vars) with English as the fallback. Arabic flips the
   home screen to right-to-left. */

import { useSyncExternalStore, useCallback } from "react";
import { LOCALES } from "./locales";

const KEY = "karim.lang";
const listeners = new Set();

function readSaved() {
  try {
    return globalThis.localStorage?.getItem(KEY) === "ar" ? "ar" : "en";
  } catch {
    return "en";
  }
}

let lang = readSaved();

export const getLang = () => lang;

export function setLang(next) {
  lang = next === "ar" ? "ar" : "en";
  try { globalThis.localStorage?.setItem(KEY, lang); } catch { /* private mode: keep it in memory */ }
  listeners.forEach((fn) => fn());
}

const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };

export function translate(language, key, vars, fallback) {
  const table = LOCALES[language] || LOCALES.en;
  let text = table[key] ?? LOCALES.en[key] ?? fallback ?? key;
  if (vars) text = text.replace(/\{(\w+)\}/g, (m, name) => (name in vars ? String(vars[name]) : m));
  return text;
}

export function useI18n() {
  const language = useSyncExternalStore(subscribe, getLang, () => "en");
  const t = useCallback((key, vars, fallback) => translate(language, key, vars, fallback), [language]);
  return { t, lang: language, dir: language === "ar" ? "rtl" : "ltr", setLang };
}
