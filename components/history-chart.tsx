"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Rectangle,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type BarShapeProps,
  type TooltipContentProps,
} from "recharts";
import type { HistoryDay } from "@/lib/types";
import type { Dictionary } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import { useLanguage, useT } from "@/components/i18n-provider";
import { STATUS_ICONS } from "@/components/dose-status";

/**
 * Seven-day dose history as stacked columns, with a labelled legend (word +
 * icon + swatch), a tooltip per day, and the same numbers as a table.
 * "No entry yet" and "Skipped" are separate series: a missing entry is not a
 * confirmed missed dose.
 */
const SERIES = [
  { key: "recorded", color: "var(--color-chart-taken)" },
  { key: "overdue", color: "var(--color-chart-noentry)" },
  { key: "skipped", color: "var(--color-chart-skipped)" },
  { key: "upcoming", color: "var(--color-chart-upcoming)" },
] as const;

type SeriesKey = (typeof SERIES)[number]["key"];
type Row = { date: string; label: string; top: SeriesKey | null } & Record<SeriesKey, number>;

function toRows(days: HistoryDay[], t: Dictionary, lang: ReturnType<typeof useLanguage>): Row[] {
  return days.map((d, i) => {
    const r = {
      date: String(d.date),
      label: i === days.length - 1 ? t.common.today : fmtDate(String(d.date), lang, "weekday"),
      recorded: d.recorded,
      overdue: d.overdue,
      skipped: d.skipped,
      // "Due now" is still upcoming for history purposes.
      upcoming: d.upcoming + d.due,
      top: null as SeriesKey | null,
    };
    r.top = [...SERIES].reverse().find((s) => r[s.key] > 0)?.key ?? null;
    return r;
  });
}

function segment(key: SeriesKey) {
  return function Segment(props: BarShapeProps) {
    const row = props.payload as Row;
    return <Rectangle {...props} radius={row.top === key ? [4, 4, 0, 0] : 0} />;
  };
}

function ChartTooltip({ active, payload, t, lang }: TooltipContentProps & { t: Dictionary; lang: ReturnType<typeof useLanguage> }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as Row;
  return (
    <div className="rounded-xl border-2 border-line bg-surface px-4 py-3 text-base shadow-lg">
      <p className="font-bold text-ink">{fmtDate(row.date, lang)}</p>
      <ul className="mt-2 flex flex-col gap-1">
        {SERIES.filter((s) => row[s.key] > 0).map((s) => (
          <li key={s.key} className="flex items-center gap-2 text-ink">
            <span aria-hidden="true" className="size-3 rounded-sm" style={{ background: s.color }} />
            {t.status[s.key]}: <span className="font-semibold tabular-nums">{row[s.key]}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function HistoryChart({ days, simplified = false }: { days: HistoryDay[]; simplified?: boolean }) {
  const t = useT();
  const lang = useLanguage();
  const rows = toRows(days, t, lang);
  const hasData = rows.some((r) => r.recorded + r.overdue + r.skipped + r.upcoming > 0);

  return (
    <figure className="flex flex-col gap-4">
      <ul className="flex flex-wrap gap-x-5 gap-y-2 text-base text-ink" aria-label={t.history.legend}>
        {SERIES.map(({ key, color }) => {
          const Icon = STATUS_ICONS[key];
          return (
            <li key={key} className="flex items-center gap-2">
              <span aria-hidden="true" className="size-4 rounded" style={{ background: color }} />
              <Icon aria-hidden="true" className="size-4 text-ink-muted" />
              {t.status[key]}
            </li>
          );
        })}
      </ul>

      {!hasData ? (
        <p className="rounded-2xl border-2 border-dashed border-line px-5 py-8 text-center text-lg text-ink-muted">
          {t.history.empty}
        </p>
      ) : simplified ? null : (
        <div className="h-60 w-full" aria-hidden="true">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={rows} margin={{ top: 8, right: 4, bottom: 0, left: -12 }} barCategoryGap="20%">
              <CartesianGrid vertical={false} stroke="var(--color-line)" strokeWidth={1} />
              <XAxis
                dataKey="label"
                tickLine={false}
                axisLine={{ stroke: "var(--color-line)" }}
                tick={{ fill: "var(--color-ink-muted)", fontSize: 14 }}
                interval={0}
              />
              <YAxis
                allowDecimals={false}
                tickLine={false}
                axisLine={false}
                tick={{ fill: "var(--color-ink-muted)", fontSize: 14 }}
                width={40}
              />
              <Tooltip
                content={(props) => <ChartTooltip {...props} t={t} lang={lang} />}
                cursor={{ fill: "var(--color-surface-muted)" }}
              />
              {SERIES.map(({ key, color }) => (
                <Bar
                  key={key}
                  dataKey={key}
                  stackId="day"
                  fill={color}
                  stroke="var(--color-surface)"
                  strokeWidth={2}
                  maxBarSize={24}
                  shape={segment(key)}
                  isAnimationActive={false}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      <details className="text-base" open={simplified && hasData}>
        <summary className="min-h-touch cursor-pointer py-3 font-semibold text-accent">{t.history.showTable}</summary>
        <div className="overflow-x-auto">
          <table className="w-full text-left tabular-nums">
            <caption className="sr-only">{t.history.caption}</caption>
            <thead className="text-ink-muted">
              <tr>
                <th scope="col" className="py-2 pr-3 font-semibold">{t.history.day}</th>
                {SERIES.map((s) => (
                  <th key={s.key} scope="col" className="py-2 pr-3 font-semibold">
                    {t.status[s.key]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.date} className="border-t border-line">
                  <th scope="row" className="py-2 pr-3 font-semibold">
                    {fmtDate(r.date, lang, "short")}
                  </th>
                  <td className="py-2 pr-3">{r.recorded}</td>
                  <td className={`py-2 pr-3 ${r.overdue > 0 ? "font-bold text-warning" : ""}`}>{r.overdue}</td>
                  <td className="py-2 pr-3">{r.skipped}</td>
                  <td className="py-2 pr-3">{r.upcoming}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
