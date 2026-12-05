import { Globe } from "lucide-react";
import { useI18n } from "../i18n/I18nContext";
import { LANGUAGES, type LanguageCode } from "../i18n/translations";

export function LanguageSwitcher() {
  const { lang, setLang } = useI18n();

  return (
    <div className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-100 px-2 py-1 text-slate-700">
      <Globe className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
      <select
        aria-label="Language selector"
        value={lang}
        onChange={(e) => setLang(e.target.value as LanguageCode)}
        className="min-h-[36px] cursor-pointer bg-transparent pr-1 text-xs font-semibold text-slate-800 focus:outline-none"
      >
        {LANGUAGES.map((l) => (
          <option key={l.code} value={l.code} className="bg-white text-slate-900">
            {l.nativeLabel} · {l.name}
          </option>
        ))}
      </select>
    </div>
  );
}
