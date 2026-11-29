"use client";

import { useRouter } from "next/navigation";
import { useLanguage, useT } from "@/components/i18n-provider";
import { LANGUAGE_LABELS } from "@/lib/format";
import { LANGUAGES, type Language } from "@/lib/types";
import { LANG_COOKIE, applyDisplay, setPrefCookie } from "@/lib/prefs";

/** Language buttons for screens before a profile exists. Stored in a cookie. */
export function LanguagePicker({ onChange }: { onChange?: (lang: Language) => void }) {
  const t = useT();
  const current = useLanguage();
  const router = useRouter();
  return (
    <fieldset>
      <legend className="mb-2 text-lg font-semibold">{t.signin.language}</legend>
      <div className="grid grid-cols-3 gap-2">
        {LANGUAGES.map((l) => (
          <button
            key={l}
            type="button"
            lang={l}
            aria-pressed={current === l}
            onClick={() => {
              setPrefCookie(LANG_COOKIE, l);
              applyDisplay({ lang: l });
              onChange?.(l);
              router.refresh();
            }}
            className={`min-h-touch rounded-xl border-2 px-3 text-lg font-semibold ${
              current === l ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface text-ink"
            }`}
          >
            {LANGUAGE_LABELS[l]}
          </button>
        ))}
      </div>
    </fieldset>
  );
}
