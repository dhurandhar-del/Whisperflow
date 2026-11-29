import Link from "next/link";
import { notFound } from "next/navigation";
import { Check, ChevronLeft } from "lucide-react";
import { apiGet, apiGetOrNull, getDisplay, requireRole } from "@/lib/api-server";
import { getDictionary } from "@/lib/i18n";
import { fmtClock, fmtDate, fmtTimeIn } from "@/lib/format";
import type { DayCounts, HealthSummary, Note, Today } from "@/lib/types";
import type { Params } from "@/lib/page-types";
import { Sparkline } from "@/components/charts";
import { RefreshButton } from "@/components/refresh-button";
import { Card, CardTitle, Chip, PageHeader, btn, type ChipTone } from "@/components/ui";

/**
 * A family member's read-only view of one person: today's doses (who
 * recorded them), the last seven days, notes that both the grant and the
 * note allow, and this week's health when vitals are shared.
 */
export default async function PersonPage({ params }: { params: Params<"patientId"> }) {
  const { patientId } = await params;
  const me = await requireRole("family", "patient");
  const grant = me.shared_with_me.find((s) => s.patient_id === patientId);
  if (!grant) notFound();
  const { lang } = await getDisplay();
  const t = getDictionary(lang);
  const p = t.v3.people;
  const q = `patient_id=${encodeURIComponent(patientId)}`;
  const first = grant.display_name.split(" ")[0];

  const [today, summary, notes] = await Promise.all([
    grant.scopes.includes("doses") ? apiGetOrNull<Today>(`/v2/today?${q}`) : null,
    apiGetOrNull<HealthSummary>(`/v2/health/summary?${q}`),
    grant.scopes.includes("notes") ? apiGet<{ notes: Note[] }>(`/v2/notes?${q}`) : null,
  ]);
  const tz = today?.patient.time_zone ?? summary?.patient.time_zone ?? "Asia/Kolkata";
  const days = summary?.doses?.days ?? [];
  const bp = summary?.vitals?.latest.bp;
  const sugar = summary?.vitals?.latest.sugar;

  return (
    <div className="flex flex-col gap-6">
      <Link href="/" className={`${btn.quiet} self-start`}>
        <ChevronLeft aria-hidden="true" className="size-5" />
        {t.person.back}
      </Link>
      <PageHeader
        title={grant.display_name}
        subtitle={today ? p.updated(fmtTimeIn(today.refreshed_at, lang, tz)) : undefined}
      >
        <div className="mt-3">
          <RefreshButton />
        </div>
      </PageHeader>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <Card delay={1}>
          <CardTitle>{t.person.today}</CardTitle>
          {today ? (
            today.items.length ? (
              <ul>
                {today.items.map((o) => (
                  <li key={o.id} className="flex flex-wrap items-center justify-between gap-4 border-t-[1.5px] border-line py-5">
                    <div className="flex min-w-0 items-center gap-5">
                      <span className="min-w-[5.5rem] text-xl font-bold text-accent md:min-w-[110px]">{fmtClock(o.local_time, lang)}</span>
                      <div className="min-w-0">
                        <p className="text-[1.222rem] leading-tight font-bold break-words">{o.medicine_name}</p>
                        <p className="text-lg text-ink-muted">
                          {o.state === "taken" || o.state === "skipped"
                            ? p.recordedBy(first)
                            : o.status === "upcoming"
                              ? p.later
                              : p.notRecorded}
                        </p>
                      </div>
                    </div>
                    {o.state === "taken" ? (
                      <Chip tone="leaf" icon={Check}>{t.v3.today.takenAt(o.state_at ? fmtTimeIn(o.state_at, lang, tz) : "")}</Chip>
                    ) : o.state === "skipped" ? (
                      <Chip>{t.v3.today.skippedChip}</Chip>
                    ) : o.status === "overdue" ? (
                      <Chip tone="amber">{t.v3.today.noEntryChip}</Chip>
                    ) : o.status === "due" ? (
                      <Chip tone="coral">{t.status.due}</Chip>
                    ) : (
                      <Chip>{t.v3.today.laterChip}</Chip>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-lg text-ink-muted">{t.v3.home.nothingToday}</p>
            )
          ) : (
            <p className="text-lg text-ink-muted">{t.person.noDoseScope}</p>
          )}
        </Card>

        <Card delay={2}>
          <CardTitle>{t.v3.health.last7}</CardTitle>
          {days.length ? (
            <ul className="grid grid-cols-7 gap-1.5 md:gap-2" aria-label={t.v3.health.chartLabel}>
              {days.map((d, i) => (
                <DayChip key={d.date} d={d} isToday={i === days.length - 1} lang={lang} t={t} />
              ))}
            </ul>
          ) : (
            <p className="text-lg text-ink-muted">{t.person.noDoseScope}</p>
          )}
          {notes ? (
            <>
              <CardTitle>{p.sharedNote}</CardTitle>
              {notes.notes.length ? (
                <ul className="flex flex-col gap-3">
                  {notes.notes.slice(0, 3).map((n) => (
                    <li key={n.id} className="text-xl">
                      <span className="font-bold">{fmtDate(n.observed_on, lang, "dayShort")}</span> — {n.body}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-lg text-ink-muted">{t.person.noNotes}</p>
              )}
            </>
          ) : null}
        </Card>
      </div>

      {summary && (summary.doses || summary.vitals) ? (
        <Card delay={3}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle>{p.healthWeek}</CardTitle>
            <Chip>{p.sharedBy(first)}</Chip>
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            {summary.doses ? (
              <div>
                <p className="text-[0.944rem] text-ink-muted">{t.v3.health.dosesTaken}</p>
                <p className="font-display mt-0.5 text-[1.556rem] font-bold">{summary.doses.pct != null ? `${summary.doses.pct}%` : "—"}</p>
                <p className="text-base text-ink-muted">{t.v3.health.of(summary.doses.taken, summary.doses.due)}</p>
              </div>
            ) : null}
            {summary.vitals ? (
              <>
                <div>
                  <p className="text-[0.944rem] text-ink-muted">{t.v3.vitals.kind.bp}</p>
                  <p className="font-display mt-0.5 text-[1.556rem] font-bold">{bp ? `${bp.value}/${bp.value2}` : "—"}</p>
                  <Sparkline values={summary.vitals.series.bp.map((x) => x.value)} color="var(--color-chart-sys)" />
                </div>
                <div>
                  <p className="text-[0.944rem] text-ink-muted">{sugar?.context ? t.v3.vitals.sugarCtx[sugar.context] : t.v3.vitals.kind.sugar}</p>
                  <p className="font-display mt-0.5 text-[1.556rem] font-bold">{sugar ? sugar.value : "—"}</p>
                  <Sparkline values={summary.vitals.series.sugar.map((x) => x.value)} color="var(--color-chart-dia)" />
                </div>
              </>
            ) : null}
          </div>
        </Card>
      ) : null}

      <p className="text-lg text-ink-muted">{p.readOnly(first)}</p>
    </div>
  );
}

function DayChip({ d, isToday, lang, t }: { d: DayCounts; isToday: boolean; lang: Parameters<typeof fmtDate>[1]; t: ReturnType<typeof getDictionary> }) {
  const total = d.taken + d.skipped + d.no_entry + d.due + d.upcoming;
  const label = isToday ? t.v3.people.soFar(d.taken, total) : total === 0 ? t.v3.people.none : d.taken === 0 ? t.v3.people.noEntry : `${d.taken}/${total}`;
  const tone: ChipTone = isToday ? "rose" : total && d.taken === total ? "leaf" : d.taken === 0 ? "neutral" : "coral";
  return (
    <li className="flex flex-col items-center gap-2 text-center">
      <span className="text-base text-ink-muted">{isToday ? t.common.today : fmtDate(d.date, lang, "weekday")}</span>
      <Chip tone={tone} className="justify-center !px-2 text-sm md:!px-3 md:text-base">{label}</Chip>
    </li>
  );
}
