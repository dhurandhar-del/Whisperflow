"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Download, UserPlus } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { LANGUAGE_LABELS } from "@/lib/format";
import { LANGUAGES, type HelpContact, type Language, type TextSize, type VoiceSpeed } from "@/lib/types";
import { LANG_COOKIE, MOTION_COOKIE, TEXT_COOKIE, TEXT_SIZES, applyDisplay, setPrefCookie } from "@/lib/prefs";
import { useT } from "@/components/i18n-provider";
import { Card, CardTitle, LiveRegion, Notice, Segmented, Toggle, btn } from "@/components/ui";

type Prefs = {
  lang: Language;
  textSize: TextSize;
  reducedMotion: boolean;
  simplified: boolean;
  voiceSpeed: VoiceSpeed;
  reminders: boolean;
};

/** "+91 98765 00210" -> "+91 98xxx xx210": enough to recognise, not to copy. */
function maskPhone(p: string) {
  const d = p.replace(/\D/g, "");
  if (d.length < 6) return p;
  const local = d.slice(-10);
  return `+${d.slice(0, d.length - 10) || "91"} ${local.slice(0, 2)}xxx xx${local.slice(-3)}`;
}

/**
 * Settings from the design: language, text size, voice speed, reminders and
 * the help contact, then the rarer options. A patient's choices are saved to
 * their profile; family members and clinicians keep display choices in
 * cookies. Changes apply immediately.
 */
export function SettingsClient({ isPatient, initial, helpContacts }: {
  isPatient: boolean;
  initial: Prefs;
  /** The patient's saved help contacts, automatic one first. */
  helpContacts: HelpContact[];
}) {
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
            voice_speed: next.voiceSpeed,
            reminders_enabled: next.reminders,
          },
        });
      }
      setMsg({ kind: "success", text: t.settings.saved });
      router.refresh();
    } catch (e) {
      setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
    }
  }

  const row = "flex flex-wrap items-center justify-between gap-4 border-t-[1.5px] border-line py-5 first:border-t-0 first:pt-0";
  const label = "text-xl font-bold md:text-[1.222rem]";

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />
      <Card delay={1} className="!gap-0">
        <div className={row}>
          <span className={label}>{t.settings.language}</span>
          <Segmented
            label={t.settings.language}
            value={prefs.lang}
            onChange={(l) => save({ lang: l })}
            options={LANGUAGES.map((l) => ({ value: l, label: LANGUAGE_LABELS[l], lang: l }))}
          />
        </div>
        <div className={row}>
          <span className={label}>{t.settings.textSize}</span>
          <Segmented
            label={t.settings.textSize}
            value={prefs.textSize}
            onChange={(s) => save({ textSize: s })}
            options={TEXT_SIZES.map((s) => ({ value: s, label: t.v3.settings.sizes[s] }))}
          />
        </div>
        {isPatient ? (
          <>
            <div className={row}>
              <span className={label}>{t.v3.settings.voiceSpeed}</span>
              <Segmented
                label={t.v3.settings.voiceSpeed}
                value={prefs.voiceSpeed}
                onChange={(v) => save({ voiceSpeed: v })}
                options={[
                  { value: "slow" as VoiceSpeed, label: t.v3.settings.slow },
                  { value: "normal" as VoiceSpeed, label: t.v3.settings.normal },
                ]}
              />
            </div>
            <div className={row}>
              <span className={label}>{t.v3.settings.reminders}</span>
              <Toggle label={t.v3.settings.reminders} checked={prefs.reminders} onChange={(v) => save({ reminders: v })} />
            </div>
            <div className={`${row} !items-start`}>
              <span className={label}>{t.v3.settings.helpContact}</span>
              <div className="flex flex-col items-end gap-2 text-right">
                {helpContacts.length ? (
                  helpContacts.map((c) => (
                    <Link key={c.id} href="/help#contacts-title" className="inline-flex min-h-11 items-center text-xl text-ink hover:text-accent">
                      {c.name} · {maskPhone(c.phone)}
                    </Link>
                  ))
                ) : (
                  <span className="text-xl text-ink-muted">{t.v3.settings.noContact}</span>
                )}
                {helpContacts.length < 5 ? (
                  <Link href="/help#add-contact" className={`${btn.secondary} min-h-12 px-5 text-lg`}>
                    <UserPlus aria-hidden="true" className="size-5" />
                    {t.help.addContact}
                  </Link>
                ) : null}
              </div>
            </div>
          </>
        ) : null}
      </Card>
      {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}

      <Card delay={2}>
        <CardTitle>{t.v3.settings.more}</CardTitle>
        <div className="flex items-center justify-between gap-4">
          <span>
            <span className="block text-lg font-bold">{t.settings.reducedMotion}</span>
            <span className="block text-base text-ink-muted">{t.settings.reducedMotionHint}</span>
          </span>
          <Toggle label={t.settings.reducedMotion} checked={prefs.reducedMotion} onChange={(v) => save({ reducedMotion: v })} />
        </div>
        {isPatient ? (
          <>
            <div className="flex items-center justify-between gap-4">
              <span>
                <span className="block text-lg font-bold">{t.settings.simplified}</span>
                <span className="block text-base text-ink-muted">{t.settings.simplifiedHint}</span>
              </span>
              <Toggle label={t.settings.simplified} checked={prefs.simplified} onChange={(v) => save({ simplified: v })} />
            </div>
            <div className="flex flex-col items-start gap-1">
              <a href="/v2/me/export" download="medimantra-my-data.json" className={btn.secondary}>
                <Download aria-hidden="true" className="size-6" />
                {t.settings.export}
              </a>
              <p className="text-base text-ink-muted">{t.settings.exportHint}</p>
            </div>
          </>
        ) : null}
      </Card>
    </div>
  );
}
