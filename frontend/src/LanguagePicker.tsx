import { Languages } from "lucide-react";
import { LANGUAGES, setLang, t, useLang } from "./i18n";
import { cx } from "./ui";

/* Interface language. Kept in a cookie and in localStorage, per browser. */
export function LanguagePicker({ dark = false }: { dark?: boolean }) {
  const lang = useLang();
  return (
    <label className={cx("inline-flex items-center gap-1.5 text-[12.5px]", dark ? "text-slate-300" : "text-muted")} title={t("language")}>
      <Languages size={15} />
      <select aria-label={t("language")} value={lang} onChange={(e) => setLang(e.target.value)}
        className={cx("h-8 rounded-[4px] border px-1.5 text-[12.5px] outline-none max-w-[150px]",
          dark ? "bg-side border-white/15 text-white" : "bg-white border-line2 text-ink")}>
        {LANGUAGES.map((l) => (
          <option key={l.code} value={l.code}>{l.name}{l.code !== "en" ? ` · ${l.english}` : ""}{l.partial ? " (partial)" : ""}</option>
        ))}
      </select>
    </label>
  );
}
