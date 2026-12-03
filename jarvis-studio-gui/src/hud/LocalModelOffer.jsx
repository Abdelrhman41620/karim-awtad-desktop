import { useState } from "react";
import { useI18n } from "../i18n";
import "./local-model.css";

const DISMISS_KEY = "karim.localModel.dismissed";

/* The one-line offer to install the local model. Karim runs offline on it, so this
   is a question, never a download: nothing starts until the button is pressed.
   "Not now" hides it for this launch only, so it can still be accepted later, and a
   machine that already has the model never sees it at all (the backend doesn't ask). */
export default function LocalModelOffer({ state, onCommand }) {
  const { t } = useI18n();
  const [dismissed, setDismissed] = useState(() => {
    try { return globalThis.sessionStorage?.getItem(DISMISS_KEY) === "1"; } catch { return false; }
  });
  if (!state || !onCommand) return null;

  const stage = String(state.stage || "");
  const model = state.model_label || state.model || "";
  const hide = () => {
    try { globalThis.sessionStorage?.setItem(DISMISS_KEY, "1"); } catch { /* keep it in memory */ }
    setDismissed(true);
  };
  const close = (
    <button type="button" className="local-model-x" onClick={hide} aria-label={t("local.later")}>×</button>
  );

  if (stage === "done") {
    return (
      <div className="local-model local-model--ready" role="status">
        <span className="local-model-text">{t("local.done", { model })}</span>
        {close}
      </div>
    );
  }
  // Already installed: no offer, no bar.
  if (state.ready) return null;

  if (["start", "downloading", "installing", "starting", "pulling"].includes(stage)) {
    const percent = Number.isFinite(state.percent) && state.percent >= 0 ? state.percent : null;
    const key = stage === "downloading" ? "local.downloading"
      : stage === "pulling" ? "local.pulling"
        : stage === "installing" ? "local.installing" : "local.starting";
    return (
      <div className="local-model local-model--busy" role="status" aria-live="polite">
        <span className="local-model-spinner" aria-hidden="true" />
        <span className="local-model-text">{t(key, { percent: percent == null ? "" : percent, model })}</span>
        {percent != null && (
          <span className="local-model-bar" aria-hidden="true"><span style={{ width: `${percent}%` }} /></span>
        )}
      </div>
    );
  }

  if (stage === "error") {
    return (
      <div className="local-model local-model--error" role="status">
        <span className="local-model-text">{t("local.error", { error: state.error || "" })}</span>
        <button type="button" className="local-model-go" onClick={() => onCommand("install")}>
          {t("local.retry")}
        </button>
        {close}
      </div>
    );
  }

  // The offer itself.
  if (dismissed || state.supported === false) return null;
  return (
    <div className="local-model" role="status">
      <span className="local-model-text">{t("local.offer", { model })}</span>
      <button type="button" className="local-model-go" onClick={() => onCommand("install")}>
        {t("local.install")}
      </button>
      <button type="button" className="local-model-x" onClick={hide}>{t("local.later")}</button>
    </div>
  );
}
