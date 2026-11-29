"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { Check, ClipboardPlus, MinusCircle, RefreshCw, Undo2 } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { addDays, fmtClock, fmtDate, fmtTimeIn } from "@/lib/format";
import type { DoseHistory, Occurrence, Today } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { DoseStatusBadge, STATUS_ICONS } from "@/components/dose-status";
import { HistoryChart } from "@/components/history-chart";
import { LiveRegion, Notice, Spinner, btn } from "@/components/ui";

type Kind = "taken" | "skipped" | "undo";

/**
 * Today's doses with Take / Skip / Undo. A change is shown as saved only
 * after the API answers with the committed occurrence. The idempotency key
 * is derived from the occurrence, action and revision, so retrying the same
 * tap can never record twice.
 */
export function TodayClient({
  initialToday,
  initialHistory,
  simplified,
}: {
  initialToday: Today;
  initialHistory: DoseHistory;
  simplified: boolean;
}) {
  const t = useT();
  const lang = useLanguage();
  const [today, setToday] = useState(initialToday);
  const [history, setHistory] = useState(initialHistory);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [lastSaved, setLastSaved] = useState<string | null>(null);
  const tz = today.patient.time_zone;

  const reload = useCallback(async () => {
    const td = await api<Today>("/v2/today");
    const h = await api<DoseHistory>(`/v2/doses?from=${addDays(td.local_date, -6)}&to=${td.local_date}`);
    setToday(td);
    setHistory(h);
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
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-lg text-ink-muted">{fmtDate(today.local_date, lang)}</p>
          <p className="text-3xl font-bold tracking-tight" aria-hidden="true">
            {t.today.title}
          </p>
        </div>
        <button type="button" onClick={() => reload().catch(() => null)} className={btn.quiet}>
          <RefreshCw aria-hidden="true" className="size-5" />
          {t.common.updatedAt(fmtTimeIn(today.refreshed_at, lang, tz))}
        </button>
      </header>

      {message ? (
        <Notice kind={message.kind} className="saved-in">
          {message.text}
        </Notice>
      ) : null}

      {today.items.length === 0 ? (
        <section className="flex flex-col items-center gap-4 rounded-3xl border-2 border-dashed border-line px-6 py-10 text-center">
          <p className="text-2xl font-bold">{t.today.emptyTitle}</p>
          <p className="text-lg text-ink-muted">{t.today.emptyBody}</p>
          <Link href="/today/setup" className={btn.primary}>
            <ClipboardPlus aria-hidden="true" className="size-6" />
            {t.today.setup}
          </Link>
        </section>
      ) : (
        <>
          {simplified ? null : (
            <section aria-label={t.today.counts} className="flex flex-wrap gap-2">
              {(["recorded", "due", "overdue", "upcoming", "skipped"] as const)
                .filter((s) => c[s] > 0)
                .map((s) => {
                  const Icon = STATUS_ICONS[s];
                  return (
                    <span key={s} className="inline-flex items-center gap-2 rounded-full bg-surface-muted px-4 py-2 text-lg">
                      <Icon aria-hidden="true" className="size-5" />
                      {t.status[s]}: <strong className="tabular-nums">{c[s]}</strong>
                    </span>
                  );
                })}
            </section>
          )}
          <ul className="flex flex-col gap-4">
            {today.items.map((o) => {
              const time = fmtClock(o.local_time, lang);
              const pending = o.state === "pending";
              return (
                <li
                  key={o.id}
                  className={`rounded-2xl border-2 px-5 py-5 ${
                    o.status === "due" ? "border-accent bg-accent-soft" : o.status === "overdue" ? "border-warning bg-surface-muted" : "border-line bg-surface-muted"
                  } ${lastSaved === o.id ? "saved-in" : ""}`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-lg font-semibold text-ink-muted">{time}</p>
                      <p className="text-2xl font-bold break-words">{o.medicine_name}</p>
                      {o.dose_text || o.instructions ? (
                        <p className="mt-1 text-lg text-ink-muted">
                          {[o.dose_text, o.instructions].filter(Boolean).join(" · ")}
                        </p>
                      ) : null}
                    </div>
                    <DoseStatusBadge status={o.status} t={t} />
                  </div>
                  {pending && o.can_confirm ? (
                    <div className="mt-4 flex gap-3">
                      <button
                        type="button"
                        disabled={busy !== null}
                        aria-label={t.today.takeLabel(o.medicine_name, time)}
                        onClick={() => act(o, "taken")}
                        className="flex min-h-touch min-w-0 flex-[2] items-center justify-center gap-2 rounded-xl bg-success px-4 py-3 text-xl font-bold text-surface hover:brightness-110 disabled:opacity-60"
                      >
                        {busy === o.id + "taken" ? (
                          <Spinner label={t.common.saving} />
                        ) : (
                          <>
                            <Check aria-hidden="true" className="size-7" strokeWidth={3} />
                            {t.today.take}
                          </>
                        )}
                      </button>
                      <button
                        type="button"
                        disabled={busy !== null}
                        aria-label={t.today.skipLabel(o.medicine_name, time)}
                        onClick={() => act(o, "skipped")}
                        className={`${btn.secondary} min-w-0 flex-1 px-3`}
                      >
                        {busy === o.id + "skipped" ? (
                          <Spinner label={t.common.saving} />
                        ) : (
                          <>
                            <MinusCircle aria-hidden="true" className="size-6" />
                            {t.today.skip}
                          </>
                        )}
                      </button>
                    </div>
                  ) : null}
                  {!pending ? (
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                      {o.state_at ? (
                        <p className="text-base text-ink-muted">{t.today.recordedAt(fmtTimeIn(o.state_at, lang, tz))}</p>
                      ) : (
                        <span />
                      )}
                      <button
                        type="button"
                        disabled={busy !== null}
                        aria-label={t.today.undoLabel(o.medicine_name, time)}
                        onClick={() => act(o, "undo")}
                        className={btn.secondary}
                      >
                        {busy === o.id + "undo" ? (
                          <Spinner label={t.common.saving} />
                        ) : (
                          <>
                            <Undo2 aria-hidden="true" className="size-5" />
                            {t.today.undo}
                          </>
                        )}
                      </button>
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </>
      )}

      <Link href="/today/setup" className={`${btn.secondary} self-start`}>
        <ClipboardPlus aria-hidden="true" className="size-6" />
        {t.today.setup}
      </Link>

      <section aria-labelledby="history-title" className="rounded-2xl border-2 border-line px-5 py-5">
        <h2 id="history-title" className="mb-1 text-2xl font-bold">
          {t.today.historyTitle}
        </h2>
        <p className="mb-4 text-base text-ink-muted">{t.today.selfReported}</p>
        <HistoryChart days={history.days} simplified={simplified} />
      </section>
    </div>
  );
}
