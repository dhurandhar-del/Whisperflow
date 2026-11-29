"use client";

import { useState, useSyncExternalStore } from "react";
import { UserRound, Users } from "lucide-react";
import { api, ApiError, hardNavigate } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { LANGUAGE_LABELS } from "@/lib/format";
import { LANGUAGES, type Language, type TextSize } from "@/lib/types";
import { LANG_COOKIE, TEXT_COOKIE, TEXT_SIZES, applyDisplay, setPrefCookie } from "@/lib/prefs";
import { useLanguage, useT } from "@/components/i18n-provider";
import { SignOutButton } from "@/components/auth/sign-out-button";
import { Card, Notice, Spinner, btn, field } from "@/components/ui";

const ZONES = [
  "Asia/Kolkata",
  "Asia/Dubai",
  "Asia/Singapore",
  "Europe/London",
  "America/New_York",
  "America/Chicago",
  "America/Los_Angeles",
  "Australia/Sydney",
];

const noop = () => () => {};
const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

export function OnboardingForm({ defaultName, email }: { defaultName: string; email: string }) {
  const t = useT();
  const lang = useLanguage();
  const [name, setName] = useState(defaultName);
  const [locale, setLocale] = useState<Language>(lang);
  const [textSize, setTextSize] = useState<TextSize>("large");
  const detected = useSyncExternalStore(noop, browserZone, () => "Asia/Kolkata");
  const [zone, setZone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [family, setFamily] = useState(false);
  const zones = ZONES.includes(detected) ? ZONES : [detected, ...ZONES];
  const timeZone = zone ?? "Asia/Kolkata";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/v2/me/patient-profile", {
        json: { display_name: name.trim(), locale, text_size: textSize, time_zone: timeZone },
      });
      setPrefCookie(LANG_COOKIE, locale);
      setPrefCookie(TEXT_COOKIE, textSize);
      hardNavigate("/");
    } catch (err) {
      setBusy(false);
      setError(errorText(t, err instanceof ApiError ? err.code : null));
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <h2 className="mb-4 flex items-center gap-2 text-2xl font-bold">
          <UserRound aria-hidden="true" className="size-7 text-accent" />
          {t.onboarding.patientTitle}
        </h2>
        <form onSubmit={submit} className="flex flex-col gap-5">
          <div>
            <label htmlFor="display_name" className={field.label}>
              {t.onboarding.name}
            </label>
            <input
              id="display_name"
              required
              maxLength={80}
              value={name}
              onChange={(e) => setName(e.target.value)}
              className={field.input}
              autoComplete="given-name"
            />
          </div>
          <fieldset>
            <legend className={field.label}>{t.onboarding.language}</legend>
            <div className="grid grid-cols-3 gap-2">
              {LANGUAGES.map((l) => (
                <label
                  key={l}
                  lang={l}
                  className={`flex min-h-touch cursor-pointer items-center justify-center rounded-xl border-2 px-2 text-lg font-semibold has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-accent ${
                    locale === l ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface"
                  }`}
                >
                  <input
                    type="radio"
                    name="locale"
                    value={l}
                    checked={locale === l}
                    onChange={() => {
                      setLocale(l);
                      setPrefCookie(LANG_COOKIE, l);
                      applyDisplay({ lang: l });
                    }}
                    className="sr-only"
                  />
                  {LANGUAGE_LABELS[l]}
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend className={field.label}>{t.onboarding.textSize}</legend>
            <div className="grid grid-cols-3 gap-2">
              {TEXT_SIZES.map((s) => (
                <label
                  key={s}
                  className={`flex min-h-touch cursor-pointer items-center justify-center rounded-xl border-2 px-2 text-center font-semibold has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-accent ${
                    textSize === s ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface"
                  } ${s === "normal" ? "text-base" : s === "large" ? "text-lg" : "text-xl"}`}
                >
                  <input
                    type="radio"
                    name="text_size"
                    value={s}
                    checked={textSize === s}
                    onChange={() => {
                      setTextSize(s);
                      applyDisplay({ textSize: s });
                    }}
                    className="sr-only"
                  />
                  {t.textSizes[s]}
                </label>
              ))}
            </div>
          </fieldset>
          <div>
            <label htmlFor="tz" className={field.label}>
              {t.onboarding.timeZone}
            </label>
            <select id="tz" value={timeZone} onChange={(e) => setZone(e.target.value)} className={field.input}>
              {zones.map((z) => (
                <option key={z} value={z}>
                  {z.replace(/_/g, " ")}
                </option>
              ))}
            </select>
          </div>
          {error ? <Notice kind="error">{error}</Notice> : null}
          <button type="submit" disabled={busy} aria-busy={busy} className={btn.primary}>
            {busy ? <Spinner label={t.common.saving} /> : t.onboarding.submit}
          </button>
        </form>
      </Card>

      <p className="text-center text-lg font-semibold text-ink-muted">{t.onboarding.or}</p>

      <Card>
        <h2 className="mb-3 flex items-center gap-2 text-2xl font-bold">
          <Users aria-hidden="true" className="size-7 text-accent" />
          {t.onboarding.familyTitle}
        </h2>
        {family ? (
          <p role="status" className="text-lg">
            {t.onboarding.familyBody(email)}
          </p>
        ) : (
          <button type="button" className={btn.secondary} onClick={() => setFamily(true)} aria-expanded={family}>
            {t.onboarding.familyButton}
          </button>
        )}
      </Card>
      <SignOutButton />
    </div>
  );
}
