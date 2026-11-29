import Link from "next/link";
import { notFound } from "next/navigation";
import { ChevronLeft, Eye } from "lucide-react";
import { apiGet, getDisplay, requireRole } from "@/lib/api-server";
import { getDictionary } from "@/lib/i18n";
import { addDays, fmtDate, fmtTimeIn } from "@/lib/format";
import type { DoseHistory, Note, Today } from "@/lib/types";
import type { Params } from "@/lib/page-types";
import { STATUS_ICONS } from "@/components/dose-status";
import { HistoryChart } from "@/components/history-chart";
import { RefreshButton } from "@/components/refresh-button";
import { btn } from "@/components/ui";

/**
 * A family member's read-only view of one person: selected person, last
 * refresh time, today's counts, seven-day history (with a table), and the
 * notes that both the grant and the note itself allow.
 */
export default async function PersonPage({ params }: { params: Params<"patientId"> }) {
  const { patientId } = await params;
  const me = await requireRole("family", "patient");
  const grant = me.shared_with_me.find((s) => s.patient_id === patientId);
  if (!grant) notFound();
  const { lang, simplified } = await getDisplay();
  const t = getDictionary(lang);
  const q = `patient_id=${encodeURIComponent(patientId)}`;
  const canDoses = grant.scopes.includes("doses");
  const canNotes = grant.scopes.includes("notes");

  const today = canDoses ? await apiGet<Today>(`/v2/today?${q}`) : null;
  const [history, notes] = await Promise.all([
    today ? apiGet<DoseHistory>(`/v2/doses?from=${addDays(today.local_date, -6)}&to=${today.local_date}&${q}`) : null,
    canNotes ? apiGet<{ notes: Note[] }>(`/v2/notes?${q}`) : null,
  ]);

  const counts = today
    ? [
        { key: "recorded" as const, label: t.person.recorded, n: today.counts.recorded },
        { key: "overdue" as const, label: t.person.overdue, n: today.counts.overdue },
        { key: "upcoming" as const, label: t.person.upcoming, n: today.counts.upcoming + today.counts.due },
      ]
    : [];

  return (
    <div className="flex flex-col gap-6">
      <Link href="/" className={`${btn.quiet} self-start -ml-3`}>
        <ChevronLeft aria-hidden="true" className="size-5" />
        {t.person.back}
      </Link>
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">{grant.display_name}</h1>
          {grant.relationship ? <p className="text-lg text-ink-muted">{grant.relationship}</p> : null}
          {today ? (
            <p className="text-base text-ink-muted">
              {t.person.refreshed(`${fmtDate(today.local_date, lang, "short")}, ${fmtTimeIn(today.refreshed_at, lang, today.patient.time_zone)}`)}
            </p>
          ) : null}
        </div>
        <RefreshButton />
      </header>
      <p className="flex items-center gap-2 rounded-2xl bg-surface-muted px-5 py-3 text-base text-ink-muted">
        <Eye aria-hidden="true" className="size-5 shrink-0" />
        {t.person.readOnly}
      </p>

      {today && history ? (
        <>
          <section aria-labelledby="today-counts">
            <h2 id="today-counts" className="mb-3 text-2xl font-bold">
              {t.person.today} · {fmtDate(today.local_date, lang)}
            </h2>
            <ul className="grid grid-cols-3 gap-3">
              {counts.map((c) => {
                const Icon = STATUS_ICONS[c.key];
                return (
                  <li
                    key={c.key}
                    className={`flex flex-col items-center gap-1 rounded-2xl border-2 px-2 py-4 text-center ${
                      c.key === "overdue" && c.n > 0 ? "border-warning bg-warning-soft text-warning" : "border-line bg-surface-muted"
                    }`}
                  >
                    <Icon aria-hidden="true" className="size-7" />
                    <span className="text-3xl font-bold tabular-nums">{c.n}</span>
                    <span className="text-base font-semibold">{c.label}</span>
                  </li>
                );
              })}
            </ul>
          </section>
          <section aria-labelledby="history" className="rounded-2xl border-2 border-line px-5 py-5">
            <h2 id="history" className="mb-4 text-2xl font-bold">
              {t.today.historyTitle}
            </h2>
            <HistoryChart days={history.days} simplified={simplified} />
          </section>
        </>
      ) : (
        <p className="text-lg text-ink-muted">{t.person.noDoseScope}</p>
      )}

      {notes ? (
        <section aria-labelledby="shared-notes">
          <h2 id="shared-notes" className="mb-3 text-2xl font-bold">
            {t.person.notesTitle}
          </h2>
          {notes.notes.length === 0 ? (
            <p className="text-lg text-ink-muted">{t.person.noNotes}</p>
          ) : (
            <ul className="flex flex-col gap-3">
              {notes.notes.map((n) => (
                <li key={n.id} className="rounded-2xl border-2 border-line bg-surface-muted px-5 py-4">
                  <p className="text-base font-bold text-ink-muted">{fmtDate(n.observed_on, lang)}</p>
                  <p className="text-lg whitespace-pre-wrap">{n.body}</p>
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}
    </div>
  );
}
