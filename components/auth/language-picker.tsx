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
      <legend className="sr-only">{t.signin.language}</legend>
      <div className="flex flex-wrap gap-2.5">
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
            className={`min-h-12 rounded-full px-5 text-lg font-bold ${
              current === l ? "bg-accent-soft text-accent" : "bg-chip text-chip-ink hover:text-ink"
            }`}
          >
            {LANGUAGE_LABELS[l]}
          </button>
        ))}
      </div>
    </fieldset>
  );
}
