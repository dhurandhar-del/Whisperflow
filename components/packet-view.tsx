"use client";

import { ClipboardCheck, NotebookPen, ListChecks } from "lucide-react";
import type { PacketRecords } from "@/lib/types";
import { dateIn, fmtClock, fmtDate } from "@/lib/format";
import { useLanguage, useT } from "@/components/i18n-provider";

/**
 * The records a clinician sees, each labelled by source and dated:
 * patient-reported notes vs reviewed prescription entries, and the dose
 * summary marked self-reported. Used for the patient's preview and the
 * clinician's packet, so both see exactly the same thing.
 */
export function PacketView({ records }: { records: PacketRecords }) {
  const t = useT();
  const lang = useLanguage();
  // valid_from is an instant; show its calendar date in the patient's zone.
  const tz = records.patient?.time_zone ?? "Asia/Kolkata";
  const empty = !records.notes.length && !records.schedule.length && !records.dose_summary;
  if (empty) return <p className="text-lg text-ink-muted">{t.packet.noRecords}</p>;

  return (
    <div className="flex flex-col gap-4">
      {records.schedule.length ? (
        <ul className="flex flex-col gap-2">
          {records.schedule.map((s) => (
            <li key={s.id} className="rounded-2xl border-[1.5px] border-line bg-surface px-5 py-4">
              <p className="flex items-center gap-2 text-base font-bold text-success">
                <ClipboardCheck aria-hidden="true" className="size-5" />
                {t.packet.reviewedEntry}
              </p>
              <p className="text-xl font-bold">
                {s.medicine_name}
                {s.dose_text ? <span className="font-normal"> · {s.dose_text}</span> : null}
              </p>
              <p className="text-base">
                {t.packet.times(s.times.map((x) => fmtClock(x, lang)).join(", "))}
                {s.instructions ? ` · ${s.instructions}` : ""}
              </p>
              <p className="text-base text-ink-muted">{t.packet.approved(s.version_no, fmtDate(dateIn(s.valid_from, tz), lang))}</p>
            </li>
          ))}
        </ul>
      ) : null}
      {records.notes.length ? (
        <ul className="flex flex-col gap-2">
          {records.notes.map((n) => (
            <li key={n.id} className="rounded-2xl border-[1.5px] border-line bg-surface px-5 py-4">
              <p className="flex items-center gap-2 text-base font-bold text-accent">
                <NotebookPen aria-hidden="true" className="size-5" />
                {t.packet.patientReported}
              </p>
              <p className="text-base text-ink-muted">{t.packet.noted(fmtDate(n.observed_on, lang))}</p>
              <p className="text-lg whitespace-pre-wrap">{n.body}</p>
            </li>
          ))}
        </ul>
      ) : null}
      {records.dose_summary ? (
        <div className="rounded-2xl border-[1.5px] border-line bg-surface px-5 py-4">
          <p className="flex items-center gap-2 text-base font-bold">
            <ListChecks aria-hidden="true" className="size-5" />
            {t.packet.doseSummary}
          </p>
          <p className="text-base text-ink-muted">
            {t.packet.range(fmtDate(records.dose_summary.from, lang), fmtDate(records.dose_summary.to, lang))}
          </p>
          <p className="text-lg">
            {t.packet.doseCounts(records.dose_summary.recorded, records.dose_summary.skipped, records.dose_summary.no_entry)}
          </p>
        </div>
      ) : null}
    </div>
  );
}
