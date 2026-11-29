import Link from "next/link";
import { CalendarCheck2, HeartPulse, NotebookPen } from "lucide-react";
import { apiGet, getDisplay, requireRole } from "@/lib/api-server";
import { getDictionary, type Dictionary } from "@/lib/i18n";
import { fmtDate, fmtTimeIn } from "@/lib/format";
import type { HealthSummary, Language, Note, VitalKind } from "@/lib/types";
import { AdherenceRing, DayLegend, StackedDays } from "@/components/charts";
import { VitalMini } from "@/components/health/vital-mini";
import { Card, CardTitle, Chip, IconTile, PageHeader } from "@/components/ui";
import { shareChip } from "@/components/notes/share-chip";
import { factLabels } from "@/components/notes/fact-chips";

export default async function HealthPage() {
  await requireRole("patient");
  const [{ lang }, s] = await Promise.all([getDisplay(), apiGet<HealthSummary>("/v2/health/summary")]);
  const t = getDictionary(lang);
  const h = t.v3.health;
  const d = s.doses;
  const bp = s.vitals?.latest.bp;
  const tz = s.patient.time_zone;

  return (
    <>
      <PageHeader title={h.title} subtitle={h.subtitle} />
      <div className="flex flex-col gap-6">
        <div className="grid gap-6 sm:grid-cols-2 xl:grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,1fr))]">
          <Card delay={1}>
            <div className="flex items-center gap-5">
              <AdherenceRing pct={d?.pct ?? null} label={d?.pct != null ? `${d.pct}%` : h.noDoses} />
              <div>
                <p className="text-xl font-bold">{h.dosesTaken}</p>
                <p className="text-lg text-ink-muted">{d && d.due ? h.dosesOf(d.taken, d.due) : h.noDoses}</p>
              </div>
            </div>
          </Card>
          <Stat
            delay={2}
            icon={<CalendarCheck2 className="size-6" />}
            value={d ? h.of(d.full_days.length, d.past_days) : "—"}
            label={h.fullDays}
            hint={d?.full_days.length ? d.full_days.map((x) => fmtDate(x, lang, "short")).join(", ") : h.noFullDays}
          />
          <Stat
            delay={3}
            icon={<NotebookPen className="size-6" />}
            value={String(s.notes?.count ?? 0)}
            label={h.notesWeek}
            hint={s.notes?.recent.length ? s.notes.recent.map((n) => shortNote(n.body)).join(", ") : h.noNotes}
          />
          <Stat
            delay={4}
            icon={<HeartPulse className="size-6" />}
            value={bp ? `${bp.value}/${bp.value2}` : "—"}
            label={h.latestBp}
            hint={bp ? whenLabel(bp.local_date, bp.measured_at, s.range.to, lang, tz, t) : h.noBp}
          />
        </div>

        {d ? (
          <Card delay={5}>
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <CardTitle>{h.last7}</CardTitle>
                <p className="text-lg text-ink-muted">{h.last7Hint}</p>
              </div>
              <DayLegend t={t} />
            </div>
            <StackedDays days={d.days} t={t} lang={lang} />
          </Card>
        ) : null}

        <div className="grid gap-6 lg:grid-cols-2">
          <Card delay={6}>
            <div className="flex items-center justify-between gap-3">
              <CardTitle>{h.vitals}</CardTitle>
              <Link href="/health/vitals" className="inline-flex min-h-11 items-center text-lg font-bold text-accent hover:underline">
                {h.seeAll}
              </Link>
            </div>
            {s.vitals && Object.keys(s.vitals.latest).length ? (
              <div className="grid grid-cols-2 gap-4">
                {(["bp", "sugar"] as VitalKind[]).map((k) => (
                  <VitalMini key={k} kind={k} s={s} t={t} />
                ))}
              </div>
            ) : (
              <p className="text-lg text-ink-muted">{h.noVitals}</p>
            )}
          </Card>
          <Card delay={7}>
            <div className="flex items-center justify-between gap-3">
              <CardTitle>{h.fromNotes}</CardTitle>
              <Link href="/notes" className="inline-flex min-h-11 items-center text-lg font-bold text-accent hover:underline">
                {h.allNotes}
              </Link>
            </div>
            {s.notes?.recent.length ? (
              <ul>
                {s.notes.recent.map((n) => (
                  <NoteLine key={n.id} n={n} t={t} lang={lang} />
                ))}
              </ul>
            ) : (
              <p className="text-lg text-ink-muted">{h.noNotes}</p>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

function shortNote(body: string) {
  const first = body.split(/[.,;\n]/)[0].trim();
  return first.length > 28 ? `${first.slice(0, 26)}…` : first;
}

function whenLabel(localDate: string, at: string, today: string, lang: Language, tz: string, t: Dictionary) {
  const time = fmtTimeIn(at, lang, tz);
  return String(localDate) === String(today) ? `${t.common.today}, ${time}` : `${fmtDate(localDate, lang, "dayShort")}`;
}

function Stat({ icon, value, label, hint, delay }: { icon: React.ReactNode; value: string; label: string; hint: string; delay: number }) {
  return (
    <Card delay={delay} className="!gap-2.5">
      <IconTile>{icon}</IconTile>
      <p className="font-display text-[1.889rem] leading-tight font-bold">{value}</p>
      <div>
        <p className="text-[1.056rem] font-bold">{label}</p>
        <p className="text-base text-ink-muted">{hint}</p>
      </div>
    </Card>
  );
}

function NoteLine({ n, t, lang }: { n: Note; t: Dictionary; lang: Language }) {
  const chip = shareChip(n, t);
  return (
    <li className="flex items-start gap-4 border-t-[1.5px] border-line py-4">
      <span aria-hidden="true" className="mt-1.5 size-3.5 shrink-0 rounded-full bg-[#F29BBB] shadow-[0_0_0_5px_var(--color-accent-soft)]" />
      <div className="min-w-0 flex-1">
        <p className="text-base font-bold text-accent">{fmtDate(n.observed_on, lang, "dayShort")}</p>
        <p className="mt-1 text-xl">{n.body}</p>
        {factLabels(n.facts, t).length > 0 && (
          <ul aria-label={t.v3.facts.found} className="mt-2 flex flex-wrap gap-1.5">
            {factLabels(n.facts, t).map((l) => (
              <li key={l}><Chip tone="rose">{l}</Chip></li>
            ))}
          </ul>
        )}
      </div>
      <Chip className="hidden shrink-0 sm:inline-flex">{chip}</Chip>
    </li>
  );
}
