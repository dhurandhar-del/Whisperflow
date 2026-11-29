"use client";

import { useState } from "react";
import Link from "next/link";
import { Check, MessageSquareText, X } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { dateIn, fmtDate, fmtDateTime, fmtTimeIn } from "@/lib/format";
import type { CalendarSlot } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { Card, CardTitle, Chip, LiveRegion, Notice, Spinner, btn, field } from "@/components/ui";

type Calendar = { time_zone: string; slots: CalendarSlot[]; requests: CalendarSlot[] };

/**
 * The doctor's calendar. Requests waiting come first, each with the
 * patient's note and Approve / Decline (with an optional message). Below,
 * one day at a time: every slot, free, requested or booked.
 */
export function ClinicianCalendar({ initial }: { initial: Calendar }) {
  const t = useT();
  const lang = useLanguage();
  const k = t.v3.calendar;
  const [cal, setCal] = useState(initial);
  const [busy, setBusy] = useState<string | null>(null);
  const [declining, setDeclining] = useState<{ id: string; note: string } | null>(null);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const tz = cal.time_zone;

  const byDay = new Map<string, CalendarSlot[]>();
  for (const s of cal.slots) {
    const d = dateIn(s.starts_at, tz);
    byDay.set(d, [...(byDay.get(d) ?? []), s]);
  }
  const days = [...byDay.keys()];
  const [picked, setPicked] = useState<string | null>(null);
  const day = picked && byDay.has(picked) ? picked : days[0] ?? null;

  async function decide(r: CalendarSlot, approve: boolean, note?: string) {
    if (!r.appointment_id) return;
    setBusy(r.appointment_id);
    setMsg(null);
    try {
      await api(`/v2/clinician/visits/${r.appointment_id}/decision`, { json: { approve, note: note?.trim() || null } });
      setMsg({ kind: "success", text: approve ? k.approved(r.patient_name ?? "") : k.declined(r.patient_name ?? "") });
      setDeclining(null);
    } catch (e) {
      setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
    } finally {
      setCal(await api<Calendar>("/v2/clinician/calendar").catch(() => cal));
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />
      {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}

      <Card delay={1}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle id="requests-title">{k.requests}</CardTitle>
          {cal.requests.length ? <Chip tone="amber">{cal.requests.length}</Chip> : null}
        </div>
        {cal.requests.length === 0 ? (
          <p className="text-lg text-ink-muted">{k.requestsEmpty}</p>
        ) : (
          <ul aria-labelledby="requests-title">
            {cal.requests.map((r) => (
              <li key={r.slot_id} id={`req-${r.appointment_id}`} className="flex flex-col gap-3 border-t-[1.5px] border-line py-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="text-[1.222rem] font-bold">{t.v3.clinician.age(r.patient_name ?? "", r.patient_age)}</p>
                    <p className="text-lg text-accent">
                      {k.wants(`${fmtDateTime(r.starts_at, lang, tz)} – ${fmtTimeIn(r.ends_at, lang, tz)}`)}
                    </p>
                  </div>
                  <Chip tone="amber">{t.doctor.visitStatus.requested}</Chip>
                </div>
                <div className="rounded-2xl bg-accent-soft px-4 py-3">
                  <p className="flex items-center gap-2 text-base font-bold text-accent">
                    <MessageSquareText aria-hidden="true" className="size-5" />
                    {k.note}
                  </p>
                  <p className={`mt-1 text-lg ${r.patient_note ? "" : "text-ink-muted"}`}>{r.patient_note ?? k.noNote}</p>
                </div>
                {declining?.id === r.appointment_id ? (
                  <div className="flex flex-col gap-2">
                    <label htmlFor={`decline-${r.appointment_id}`} className="text-lg font-bold">{k.declineNote}</label>
                    <textarea
                      id={`decline-${r.appointment_id}`}
                      rows={2}
                      maxLength={300}
                      value={declining.note}
                      placeholder={k.declinePlaceholder}
                      onChange={(e) => setDeclining({ id: declining.id, note: e.target.value })}
                      className={`${field.input} py-3`}
                    />
                    <div className="flex flex-wrap gap-3">
                      <button type="button" disabled={busy !== null} onClick={() => decide(r, false, declining.note)} className={btn.danger}>
                        {busy === r.appointment_id ? <Spinner label={t.common.saving} /> : (<><X aria-hidden="true" className="size-5" />{k.decline}</>)}
                      </button>
                      <button type="button" onClick={() => setDeclining(null)} className={btn.quiet}>{t.common.cancel}</button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-3">
                    <button type="button" disabled={busy !== null} onClick={() => decide(r, true)} className={btn.primary}>
                      {busy === r.appointment_id ? <Spinner label={t.common.saving} /> : (<><Check aria-hidden="true" className="size-6" />{k.approve}</>)}
                    </button>
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() => setDeclining({ id: r.appointment_id!, note: "" })}
                      className={btn.secondary}
                    >
                      <X aria-hidden="true" className="size-5" />
                      {k.decline}
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card delay={2}>
        <CardTitle>{k.title}</CardTitle>
        <div role="group" aria-label={k.title} className="flex gap-2 overflow-x-auto pb-1">
          {days.map((d) => {
            const n = (byDay.get(d) ?? []).filter((s) => s.status === "requested").length;
            return (
              <button
                key={d}
                type="button"
                aria-pressed={d === day}
                onClick={() => setPicked(d)}
                className={`relative min-h-12 shrink-0 rounded-2xl border-[1.5px] px-4 text-base font-bold ${
                  d === day ? "border-accent bg-accent text-white" : "border-line bg-surface text-ink"
                }`}
              >
                {fmtDate(d, lang, "dayShort")}
                {n ? (
                  <span className="ml-2 inline-flex size-6 items-center justify-center rounded-full bg-warning-soft text-sm text-warning">{n}</span>
                ) : null}
              </button>
            );
          })}
        </div>
        {!day ? (
          <p className="text-lg text-ink-muted">{k.dayEmpty}</p>
        ) : (
          <ul>
            {(byDay.get(day) ?? []).map((s) => (
              <li key={s.slot_id} className="flex flex-wrap items-center justify-between gap-3 border-t-[1.5px] border-line py-3.5">
                <div className="flex items-center gap-5">
                  <span className="min-w-[8.5rem] text-lg font-bold text-accent">
                    {fmtTimeIn(s.starts_at, lang, tz)} – {fmtTimeIn(s.ends_at, lang, tz)}
                  </span>
                  {s.status ? (
                    <span>
                      <span className="block text-lg font-bold">{t.v3.clinician.age(s.patient_name ?? "", s.patient_age)}</span>
                      {s.status === "confirmed" ? (
                        <span className="block text-base text-ink-muted">{t.v3.clinician.records(s.records_shared)}</span>
                      ) : null}
                    </span>
                  ) : (
                    <span className="text-lg text-ink-muted">{k.free}</span>
                  )}
                </div>
                {s.status === "requested" ? (
                  <a href={`#req-${s.appointment_id}`} className={`${btn.quiet}`}>
                    <Chip tone="amber">{k.request}</Chip>
                    {k.review}
                  </a>
                ) : s.status === "confirmed" ? (
                  <div className="flex items-center gap-3">
                    <Chip tone="leaf">{k.booked}</Chip>
                    <Link href={`/clinician/visits/${s.appointment_id}`} className={`${btn.primary} min-h-12 text-lg`}>
                      {t.v3.people.open}
                    </Link>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
