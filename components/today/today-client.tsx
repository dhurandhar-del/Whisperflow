"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { Check, ClipboardPlus, Clock, MinusCircle, RefreshCw, Undo2 } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { fmtClock, fmtDate, fmtTimeIn } from "@/lib/format";
import type { Occurrence, Today } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { Card, CardTitle, Chip, LiveRegion, Notice, Spinner, btn } from "@/components/ui";

type Kind = "taken" | "skipped" | "undo";

/**
 * Today's doses with Take / Skip / Undo. A change is shown as saved only
 * after the API answers with the committed occurrence. The idempotency key
 * is derived from the occurrence, action and revision, so retrying the same
 * tap can never record twice.
 */
export function TodayClient({ initialToday }: { initialToday: Today }) {
  const t = useT();
  const lang = useLanguage();
  const [today, setToday] = useState(initialToday);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [lastSaved, setLastSaved] = useState<string | null>(null);
  const tz = today.patient.time_zone;

  const reload = useCallback(async () => {
    setToday(await api<Today>("/v2/today"));
  }, []);

  async function act(o: Occurrence, kind: Kind) {
    setBusy(o.id + kind);
    setMessage(null);
    const time = fmtClock(o.local_time, lang);
    try {
      const res = await api<{ occurrence: Occurrence }>(`/v2/doses/${o.id}/events`, {
        json: { kind, expected_revision: o.revision },
        key: `dose-${o.id}-${kind}-${o.revision}`,
      });
      setToday((cur) => ({ ...cur, items: cur.items.map((i) => (i.id === o.id ? res.occurrence : i)) }));
      setLastSaved(o.id);
      setMessage({
        kind: "success",
        text:
          kind === "taken"
            ? t.today.savedTaken(o.medicine_name, time)
            : kind === "skipped"
              ? t.today.savedSkipped(o.medicine_name, time)
              : t.today.undone(o.medicine_name, time),
      });
      reload().catch(() => null);
    } catch (e) {
      if (isUncertain(e)) {
        setMessage({ kind: "error", text: e instanceof ApiError && e.code === "network" ? t.errors.network : t.errors.unknownOutcome });
      } else {
        const code = e instanceof ApiError ? e.code : null;
        setMessage({ kind: "error", text: errorText(t, code) });
        if (code === "stale_revision" || code === "already_recorded" || code === "nothing_to_undo") {
          reload().catch(() => null);
        }
      }
    } finally {
      setBusy(null);
    }
  }

  const c = today.items.reduce(
    (acc, i) => ({ ...acc, [i.status]: acc[i.status] + 1 }),
    { recorded: 0, skipped: 0, upcoming: 0, due: 0, overdue: 0 },
  );

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={message?.kind === "success" ? message.text : null} />
      <header className="mm-in flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-3xl leading-tight font-semibold md:text-4xl font-display" aria-hidden="true">{t.today.title}</p>
          <p className="mt-1 text-lg text-ink-muted">{fmtDate(today.local_date, lang, "day")}</p>
        </div>
        <button type="button" onClick={() => reload().catch(() => null)} className={btn.quiet}>
          <RefreshCw aria-hidden="true" className="size-5" />
          {t.common.updatedAt(fmtTimeIn(today.refreshed_at, lang, tz))}
        </button>
      </header>

      {today.items.length ? (
        <section aria-label={t.today.counts} className="flex flex-wrap gap-3">
          {c.recorded ? <Chip tone="leaf" icon={Check}>{t.v3.today.taken(c.recorded)}</Chip> : null}
          {c.due ? <Chip tone="coral">{t.v3.today.dueNow(c.due)}</Chip> : null}
          {c.overdue ? <Chip tone="amber">{t.v3.today.noEntry(c.overdue)}</Chip> : null}
          {c.skipped ? <Chip>{t.v3.today.skipped(c.skipped)}</Chip> : null}
          {c.upcoming ? <Chip>{t.v3.today.later(c.upcoming)}</Chip> : null}
        </section>
      ) : null}

      {message ? <Notice kind={message.kind} className="saved-in">{message.text}</Notice> : null}

      {today.items.length === 0 ? (
        <Card className="items-center text-center">
          <p className="text-2xl font-bold">{t.today.emptyTitle}</p>
          <p className="text-lg text-ink-muted">{t.today.emptyBody}</p>
          <Link href="/today/setup" className={btn.primary}>
            <ClipboardPlus aria-hidden="true" className="size-6" />
            {t.today.setup}
          </Link>
        </Card>
      ) : (
        <Card delay={2}>
          <CardTitle>{t.v3.today.medicines}</CardTitle>
          <ul>
            {today.items.map((o) => {
              const time = fmtClock(o.local_time, lang);
              const pending = o.state === "pending";
              return (
                <li
                  key={o.id}
                  className={`flex flex-wrap items-center justify-between gap-4 border-t-[1.5px] border-line py-5 ${lastSaved === o.id ? "saved-in" : ""}`}
                >
                  <div className="flex min-w-0 items-center gap-5">
                    <span className="min-w-[5.5rem] text-xl font-bold text-accent md:min-w-[110px]">{time}</span>
                    <div className="min-w-0">
                      <p className="text-[1.222rem] leading-tight font-bold break-words">{o.medicine_name}</p>
                      {o.dose_text || o.instructions ? (
                        <p className="text-lg text-ink-muted">{[o.dose_text, o.instructions.toLowerCase()].filter(Boolean).join(", ")}</p>
                      ) : null}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {o.state === "taken" ? (
                      <Chip tone="leaf" icon={Check}>{o.state_at ? t.v3.today.takenAt(fmtTimeIn(o.state_at, lang, tz)) : t.status.recorded}</Chip>
                    ) : o.state === "skipped" ? (
                      <Chip icon={MinusCircle}>{t.v3.today.skippedChip}</Chip>
                    ) : null}
                    {pending && o.can_confirm ? (
                      <>
                        <button
                          type="button"
                          disabled={busy !== null}
                          aria-label={t.today.takeLabel(o.medicine_name, time)}
                          onClick={() => act(o, "taken")}
                          className={`${btn.primary} min-h-14 px-6 text-lg`}
                        >
                          {busy === o.id + "taken" ? <Spinner label={t.common.saving} /> : (<><Check aria-hidden="true" className="size-6" strokeWidth={3} />{t.v3.home.tookIt}</>)}
                        </button>
                        <button
                          type="button"
                          disabled={busy !== null}
                          aria-label={t.today.skipLabel(o.medicine_name, time)}
                          onClick={() => act(o, "skipped")}
                          className={`${btn.secondary} min-h-14 px-5 text-lg`}
                        >
                          {busy === o.id + "skipped" ? <Spinner label={t.common.saving} /> : t.today.skip}
                        </button>
                      </>
                    ) : pending ? (
                      o.status === "overdue" ? (
                        <Chip tone="amber">{t.v3.today.noEntryChip}</Chip>
                      ) : (
                        <Chip icon={Clock}>{t.v3.today.laterChip}</Chip>
                      )
                    ) : null}
                    {!pending ? (
                      <button
                        type="button"
                        disabled={busy !== null}
                        aria-label={t.today.undoLabel(o.medicine_name, time)}
                        onClick={() => act(o, "undo")}
                        className="inline-flex min-h-12 items-center gap-1.5 rounded-full px-3 text-base font-bold text-accent hover:bg-accent-soft"
                      >
                        {busy === o.id + "undo" ? <Spinner label={t.common.saving} /> : (<><Undo2 aria-hidden="true" className="size-5" />{t.today.undo}</>)}
                      </button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>
      )}

      <Link href="/today/setup" className={`${btn.quiet} self-start`}>
        <ClipboardPlus aria-hidden="true" className="size-6" />
        {t.v3.today.addRx}
      </Link>
    </div>
  );
}
