"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Download } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { LANGUAGE_LABELS } from "@/lib/format";
import { LANGUAGES, type Language, type TextSize } from "@/lib/types";
import { LANG_COOKIE, MOTION_COOKIE, TEXT_COOKIE, TEXT_SIZES, applyDisplay, setPrefCookie } from "@/lib/prefs";
import { useT } from "@/components/i18n-provider";
import { SignOutButton } from "@/components/auth/sign-out-button";
import { Card, LiveRegion, Notice, btn } from "@/components/ui";

type Prefs = { lang: Language; textSize: TextSize; reducedMotion: boolean; simplified: boolean };

/**
 * Display settings. A patient's are saved to their profile; family members
 * and clinicians keep them in cookies. Changes apply immediately.
 */
export function SettingsClient({ isPatient, initial }: { isPatient: boolean; initial: Prefs }) {
  const t = useT();
  const router = useRouter();
  const [prefs, setPrefs] = useState(initial);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  async function save(patch: Partial<Prefs>) {
    const next = { ...prefs, ...patch };
    setPrefs(next);
    setMsg(null);
    applyDisplay({ lang: next.lang, textSize: next.textSize, reducedMotion: next.reducedMotion });
    setPrefCookie(LANG_COOKIE, next.lang);
    setPrefCookie(TEXT_COOKIE, next.textSize);
    setPrefCookie(MOTION_COOKIE, String(next.reducedMotion));
    try {
      if (isPatient) {
        await api("/v2/me/preferences", {
          method: "PATCH",
          json: {
            locale: next.lang,
            text_size: next.textSize,
            reduced_motion: next.reducedMotion,
            simplified: next.simplified,
          },
        });
      }
      setMsg({ kind: "success", text: t.settings.saved });
      router.refresh();
    } catch (e) {
      setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
    }
  }

  const choice = (active: boolean) =>
    `flex min-h-touch cursor-pointer items-center justify-center rounded-xl border-2 px-2 text-center text-lg font-semibold has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-accent ${
      active ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface"
    }`;

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />
      <Card className="flex flex-col gap-6">
        <fieldset>
          <legend className="mb-2 text-xl font-bold">{t.settings.language}</legend>
          <div className="grid grid-cols-3 gap-2">
            {LANGUAGES.map((l) => (
              <label key={l} lang={l} className={choice(prefs.lang === l)}>
                <input type="radio" name="lang" className="sr-only" checked={prefs.lang === l} onChange={() => save({ lang: l })} />
                {LANGUAGE_LABELS[l]}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="mb-2 text-xl font-bold">{t.settings.textSize}</legend>
          <div className="grid grid-cols-3 gap-2">
            {TEXT_SIZES.map((s) => (
              <label key={s} className={choice(prefs.textSize === s)}>
                <input type="radio" name="size" className="sr-only" checked={prefs.textSize === s} onChange={() => save({ textSize: s })} />
                {t.textSizes[s]}
              </label>
            ))}
          </div>
        </fieldset>
        <label className="flex min-h-touch cursor-pointer items-start gap-3">
          <input
            type="checkbox"
            checked={prefs.reducedMotion}
            onChange={(e) => save({ reducedMotion: e.target.checked })}
            className="mt-1 size-7 shrink-0 accent-(--color-accent)"
          />
          <span>
            <span className="block text-lg font-bold">{t.settings.reducedMotion}</span>
            <span className="block text-base text-ink-muted">{t.settings.reducedMotionHint}</span>
          </span>
        </label>
        {isPatient ? (
          <label className="flex min-h-touch cursor-pointer items-start gap-3">
            <input
              type="checkbox"
              checked={prefs.simplified}
              onChange={(e) => save({ simplified: e.target.checked })}
              className="mt-1 size-7 shrink-0 accent-(--color-accent)"
            />
            <span>
              <span className="block text-lg font-bold">{t.settings.simplified}</span>
              <span className="block text-base text-ink-muted">{t.settings.simplifiedHint}</span>
            </span>
          </label>
        ) : null}
      </Card>
      {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}
      {isPatient ? (
        <Card className="flex flex-col items-start gap-2">
          <a href="/v2/me/export" download="medimantra-my-data.json" className={btn.secondary}>
            <Download aria-hidden="true" className="size-6" />
            {t.settings.export}
          </a>
          <p className="text-base text-ink-muted">{t.settings.exportHint}</p>
        </Card>
      ) : null}
      <SignOutButton />
    </div>
  );
}
