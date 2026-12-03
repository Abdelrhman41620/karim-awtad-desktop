import "./local-features.css";

export default function LocalFeatures({ onConnect, connected }) {
  return (
    <div className="local-features" role="status" dir="rtl">
      <span>
        {connected
          ? "كريم شغال في الوضع المحلي - مفتاح النموذج ناقص وبيتظبط لوحده، وهيرجع للوضع الكامل أول ما يجهز."
          : "المساعد لسه بيجهز - كريم بيحاول يشغله لوحده وهيرجع للوضع الكامل أول ما يشتغل، القراءة والخطوات شغالة دلوقتي."}
      </span>
      <button type="button" onClick={onConnect}>
        الإعدادات
      </button>
    </div>
  );
}
