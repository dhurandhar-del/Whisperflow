import { Activity, Droplet, HeartPulse, Scale } from "lucide-react";
import { apiGet, getDisplay, requireRole } from "@/lib/api-server";
import { getDictionary, type Dictionary } from "@/lib/i18n";
import { dateIn, fmtDate, fmtTimeIn } from "@/lib/format";
import type { HealthSummary, Language, VitalKind, VitalsList } from "@/lib/types";
import { BpChart, Sparkline, dateRange } from "@/components/charts";
import { Card, CardTitle, PageHeader } from "@/components/ui";
import { VitalsActions, ReadingsTable } from "@/components/vitals/vitals-client";

const ICONS: Record<VitalKind, typeof Activity> = { bp: HeartPulse, sugar: Droplet, pulse: Activity, weight: Scale };
const KINDS: VitalKind[] = ["bp", "sugar", "pulse", "weight"];

export default async function VitalsPage() {
  const me = await requireRole("patient");
  const [{ lang }, list, s] = await Promise.all([
    getDisplay(),
    apiGet<VitalsList>("/v2/vitals"),
    apiGet<HealthSummary>("/v2/health/summary"),
  ]);
  const t = getDictionary(lang);
  const v = t.v3.vitals;
  const tz = s.patient.time_zone;
  const today = dateIn(new Date().toISOString(), tz);
  const bpTarget = list.targets.bp ?? null;

  return (
    <>
      <PageHeader title={v.title} subtitle={v.subtitle} />
      <div className="flex flex-col gap-6">
        <VitalsActions today={today} timeZone={me.profile!.time_zone} />

        <div className="grid gap-6 sm:grid-cols-2 xl:grid-cols-4">
          {KINDS.map((k, i) => (
            <Tile key={k} kind={k} s={s} list={list} t={t} lang={lang} tz={tz} today={today} delay={i + 1} />
          ))}
        </div>

        <Card delay={5}>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <CardTitle>{v.bpChart}</CardTitle>
              <p className="text-lg text-ink-muted">
                {bpTarget ? v.band(bpTarget.set_by || "—", bpTarget.low, bpTarget.high) : v.noBand}
              </p>
            </div>
            <ul className="flex flex-wrap gap-5">
              <li className="inline-flex items-center gap-2 text-[0.944rem]">
                <span aria-hidden="true" className="h-1 w-6 rounded bg-[var(--color-chart-sys)]" />
                {v.top}
              </li>
              <li className="inline-flex items-center gap-2 text-[0.944rem]">
                <span aria-hidden="true" className="h-1 w-6 rounded bg-[var(--color-chart-dia)]" />
                {v.bottom}
              </li>
            </ul>
          </div>
          <BpChart points={s.vitals?.series.bp ?? []} dates={dateRange(s.range.from, s.range.to)} target={bpTarget} t={t} lang={lang} />
        </Card>

        <Card delay={6}>
          <CardTitle>{v.recent}</CardTitle>
          <ReadingsTable readings={list.readings.slice(0, 20)} timeZone={tz} today={today} />
        </Card>
      </div>
    </>
  );
}

function Tile({ kind, s, list, t, lang, tz, today, delay }: {
  kind: VitalKind;
  s: HealthSummary;
  list: VitalsList;
  t: Dictionary;
  lang: Language;
  tz: string;
  today: string;
  delay: number;
}) {
  const v = t.v3.vitals;
  const latest = s.vitals?.latest[kind] ?? list.readings.find((r) => r.kind === kind);
  const series = s.vitals?.series[kind] ?? [];
  const Icon = ICONS[kind];
  const title = kind === "sugar" && latest?.context ? v.sugarCtx[latest.context] : v.kind[kind];
  const target = list.targets[kind];
  return (
    <Card delay={delay} className="!gap-2.5">
      <span className="flex items-center gap-2.5 text-[1.056rem] font-bold">
        <span aria-hidden="true" className="flex size-11 items-center justify-center rounded-[14px] bg-accent-soft text-accent">
          <Icon className="size-6" />
        </span>
        {title}
      </span>
      <p>
        <span className="font-display text-[2.111rem] font-bold">
          {latest ? (kind === "bp" ? `${latest.value}/${latest.value2}` : latest.value) : "—"}
        </span>{" "}
        <span className="text-lg text-ink-muted">{v.unit[kind]}</span>
      </p>
      <Sparkline
        values={series.map((p) => p.value)}
        color={kind === "bp" ? "var(--color-chart-sys)" : "var(--color-chart-dia)"}
        band={target ? { low: target.low, high: target.high } : null}
      />
      <p className="text-base text-ink-muted">
        {latest
          ? String(latest.local_date) === today
            ? `${t.common.today}, ${fmtTimeIn(latest.measured_at, lang, tz)}`
            : fmtDate(latest.local_date, lang, "dayShort")
          : v.empty.split(".")[0]}
      </p>
    </Card>
  );
}
