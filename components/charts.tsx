import type { Dictionary } from "@/lib/i18n";
import type { DayCounts, Language, VitalPoint, VitalTarget } from "@/lib/types";
import { fmtDate } from "@/lib/format";

/**
 * Charts from the Glass design, drawn as plain SVG/CSS so they render on
 * the server and print. Every chart has a text or table alternative, and
 * colour is never the only carrier: legends name each series.
 */

export function AdherenceRing({ pct, size = 110, label }: { pct: number | null; size?: number; label: string }) {
  const r = 46;
  const c = 2 * Math.PI * r;
  const p = Math.max(0, Math.min(100, pct ?? 0));
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="img" aria-label={label}>
      <svg width={size} height={size} viewBox="0 0 110 110" aria-hidden="true">
        <circle cx="55" cy="55" r={r} fill="none" stroke="var(--color-line)" strokeWidth="12" />
        <circle
          className="mm-ring"
          cx="55"
          cy="55"
          r={r}
          fill="none"
          stroke="var(--color-chart-taken)"
          strokeWidth="12"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - p / 100)}
          transform="rotate(-90 55 55)"
        />
      </svg>
      <span aria-hidden="true" className="font-display absolute inset-0 flex items-center justify-center text-[1.444rem] font-bold">
        {pct === null ? "—" : `${pct}%`}
      </span>
    </div>
  );
}

const DAY_SERIES = [
  { key: "taken", color: "var(--color-chart-taken)" },
  { key: "no_entry", color: "var(--color-chart-noentry)" },
  { key: "skipped", color: "var(--color-chart-skipped)" },
  { key: "upcoming", color: "var(--color-chart-upcoming)" },
] as const;

type SeriesKey = (typeof DAY_SERIES)[number]["key"];
const dayValue = (d: DayCounts, k: SeriesKey) => (k === "upcoming" ? d.upcoming + d.due : d[k]);

export function DayLegend({ t }: { t: Dictionary }) {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-2" aria-label={t.history.legend}>
      {DAY_SERIES.map((s) => (
        <li key={s.key} className="inline-flex items-center gap-2 text-[0.944rem]">
          <span aria-hidden="true" className="size-4 rounded-[5px]" style={{ background: s.color }} />
          {t.v3.health.legend[s.key]}
        </li>
      ))}
    </ul>
  );
}

/** Seven stacked day columns, bottom to top: taken, no entry, skipped, coming up. */
export function StackedDays({ days, t, lang, height = 260, compact = false, lastIsToday = true }: {
  days: DayCounts[];
  t: Dictionary;
  lang: Language;
  height?: number;
  compact?: boolean;
  /** False when the range ends before today (the clinician's snapshot). */
  lastIsToday?: boolean;
}) {
  const totals = days.map((d) => DAY_SERIES.reduce((n, s) => n + dayValue(d, s.key), 0));
  const max = Math.max(1, ...totals);
  return (
    <figure className="flex flex-col gap-4">
      <div
        role="img"
        aria-label={t.v3.health.chartLabel}
        className="grid gap-2 border-b-[1.5px] border-line px-1 pt-3 md:gap-3 md:px-2"
        style={{ gridTemplateColumns: `repeat(${days.length}, minmax(0, 1fr))`, height }}
      >
        {days.map((d, i) => {
          const total = totals[i];
          const label = lastIsToday && i === days.length - 1 ? t.common.today : fmtDate(d.date, lang, "weekday");
          return (
            <div key={d.date} className="flex h-full flex-col items-center gap-2.5">
              <div
                className="mm-bar flex w-full max-w-14 flex-1 flex-col justify-end gap-[3px]"
                style={{ animationDelay: `${i * 0.08}s` }}
                data-total={total}
              >
                {[...DAY_SERIES].reverse().map((s) => {
                  const v = dayValue(d, s.key);
                  return v ? (
                    <div key={s.key} className="rounded-md" style={{ height: `${(v / max) * 100}%`, background: s.color }} />
                  ) : null;
                })}
              </div>
              <span className={`font-bold text-ink-muted ${compact ? "text-sm" : "text-base"}`}>{label}</span>
            </div>
          );
        })}
      </div>
      <details className="text-lg">
        <summary className="flex min-h-11 cursor-pointer items-center font-bold text-accent">{t.v3.health.table}</summary>
        <div className="overflow-x-auto">
          <table className="w-full text-left tabular-nums">
            <caption className="sr-only">{t.v3.health.chartLabel}</caption>
            <thead>
              <tr className="text-[0.944rem] text-ink-muted">
                <th scope="col" className="px-2 py-3">{t.v3.health.day}</th>
                {DAY_SERIES.map((s) => (
                  <th key={s.key} scope="col" className="px-2 py-3">{t.v3.health.legend[s.key]}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {days.map((d) => (
                <tr key={d.date} className="border-t border-line">
                  <th scope="row" className="px-2 py-3 font-bold">{fmtDate(d.date, lang, "short")}</th>
                  {DAY_SERIES.map((s) => (
                    <td key={s.key} className="px-2 py-3">{dayValue(d, s.key)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

/** A small trend line under a stat. Decorative: the number beside it is the content. */
export function Sparkline({ values, width = 160, height = 44, color = "var(--color-accent)", band }: {
  values: number[];
  width?: number;
  height?: number;
  color?: string;
  band?: { low: number; high: number } | null;
}) {
  if (values.length < 2) return <div aria-hidden="true" style={{ height }} />;
  const lo = Math.min(...values, band?.low ?? Infinity);
  const hi = Math.max(...values, band?.high ?? -Infinity);
  const span = hi - lo || 1;
  const pad = 5;
  const x = (i: number) => pad + (i * (width - 2 * pad)) / (values.length - 1);
  const y = (v: number) => pad + (1 - (v - lo) / span) * (height - 2 * pad);
  const pts = values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return (
    <svg width="100%" height={height} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true" className="max-w-[220px]">
      {band ? (
        <rect x="0" width={width} y={y(band.high)} height={Math.max(0, y(band.low) - y(band.high))} fill="var(--color-chart-band)" rx="4" />
      ) : null}
      <polyline className="mm-line" points={pts} fill="none" stroke={color} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      <circle cx={x(values.length - 1)} cy={y(values[values.length - 1])} r="3.5" fill={color} />
    </svg>
  );
}

/**
 * Blood pressure over a date range: systolic (rose) and diastolic (leaf),
 * one point per reading day (the latest that day), with the target band
 * when a clinician has set one.
 */
export function BpChart({ points, dates, target, t, lang }: {
  points: VitalPoint[];
  dates: string[];
  target?: VitalTarget | null;
  t: Dictionary;
  lang: Language;
}) {
  const W = 720;
  const H = 280;
  const L = 44;
  const R = 16;
  const T = 16;
  const B = 36;
  const byDay = new Map<string, VitalPoint>();
  for (const p of points) byDay.set(String(p.local_date), p);
  const vals = [...byDay.values()].flatMap((p) => [p.value, p.value2 ?? p.value]);
  const lo = Math.floor(Math.min(60, ...vals, target?.low2 ?? 60) / 10) * 10;
  const hi = Math.ceil(Math.max(160, ...vals, target?.high ?? 0) / 10) * 10;
  const x = (i: number) => L + (i * (W - L - R)) / Math.max(1, dates.length - 1);
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const ticks = [lo, lo + (hi - lo) / 4, lo + (hi - lo) / 2, lo + (3 * (hi - lo)) / 4, hi].map(Math.round);
  const series = (key: "value" | "value2") =>
    dates
      .map((d, i) => {
        const p = byDay.get(d);
        const v = p ? (key === "value" ? p.value : p.value2) : null;
        return v == null ? null : { x: x(i), y: y(v), v };
      })
      .filter((p): p is { x: number; y: number; v: number } => p !== null);
  const sys = series("value");
  const dia = series("value2");
  const path = (pts: { x: number; y: number }[]) => pts.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");

  if (sys.length < 2) return <p className="text-lg text-ink-muted">{t.v3.vitals.noChart}</p>;
  return (
    <figure className="flex flex-col gap-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={t.v3.vitals.tableLabel}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--color-line)" strokeWidth="1" />
            <text x={L - 8} y={y(v) + 5} textAnchor="end" fontSize="14" fill="var(--color-ink-muted)">{v}</text>
          </g>
        ))}
        {target ? (
          <rect x={L} width={W - L - R} y={y(target.high)} height={y(target.low) - y(target.high)} fill="var(--color-chart-band)" />
        ) : null}
        <path className="mm-line" d={path(sys)} fill="none" stroke="var(--color-chart-sys)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
        <path className="mm-line" d={path(dia)} fill="none" stroke="var(--color-chart-dia)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" style={{ animationDelay: ".2s" }} />
        {sys.map((p) => <circle key={`s${p.x}`} cx={p.x} cy={p.y} r="5" fill="var(--color-surface)" stroke="var(--color-chart-sys)" strokeWidth="3" />)}
        {dia.map((p) => <circle key={`d${p.x}`} cx={p.x} cy={p.y} r="5" fill="var(--color-surface)" stroke="var(--color-chart-dia)" strokeWidth="3" />)}
        <text x={sys[sys.length - 1].x} y={sys[sys.length - 1].y - 12} textAnchor="end" fontSize="15" fontWeight="700" fill="var(--color-chart-sys)">{sys[sys.length - 1].v}</text>
        <text x={dia[dia.length - 1].x} y={dia[dia.length - 1].y + 24} textAnchor="end" fontSize="15" fontWeight="700" fill="var(--color-chart-dia)">{dia[dia.length - 1].v}</text>
        {dates.map((d, i) => (
          <text key={d} x={x(i)} y={H - 10} textAnchor="middle" fontSize="14" fontWeight="700" fill="var(--color-ink-muted)">
            {i === dates.length - 1 ? t.common.today : fmtDate(d, lang, "weekday")}
          </text>
        ))}
      </svg>
      <details className="text-lg">
        <summary className="flex min-h-11 cursor-pointer items-center font-bold text-accent">{t.v3.health.table}</summary>
        <table className="w-full text-left tabular-nums">
          <caption className="sr-only">{t.v3.vitals.tableLabel}</caption>
          <thead>
            <tr className="text-[0.944rem] text-ink-muted">
              <th scope="col" className="px-2 py-3">{t.v3.vitals.date}</th>
              <th scope="col" className="px-2 py-3">{t.v3.vitals.top}</th>
              <th scope="col" className="px-2 py-3">{t.v3.vitals.bottom}</th>
            </tr>
          </thead>
          <tbody>
            {dates.filter((d) => byDay.has(d)).map((d) => (
              <tr key={d} className="border-t border-line">
                <th scope="row" className="px-2 py-3 font-bold">{fmtDate(d, lang, "short")}</th>
                <td className="px-2 py-3">{byDay.get(d)!.value}</td>
                <td className="px-2 py-3">{byDay.get(d)!.value2}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

/** Consecutive ISO dates from `from` to `to`, inclusive. */
export function dateRange(from: string, to: string): string[] {
  const out: string[] = [];
  const d = new Date(`${from.slice(0, 10)}T00:00:00Z`);
  const end = new Date(`${to.slice(0, 10)}T00:00:00Z`);
  while (d <= end && out.length < 62) {
    out.push(d.toISOString().slice(0, 10));
    d.setUTCDate(d.getUTCDate() + 1);
  }
  return out;
}
