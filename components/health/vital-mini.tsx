import type { Dictionary } from "@/lib/i18n";
import type { HealthSummary, VitalKind } from "@/lib/types";
import { Sparkline } from "@/components/charts";

/** Latest value of one vital with its trend, for Health, the family view and Home. */
export function VitalMini({ kind, s, t }: { kind: VitalKind; s: HealthSummary; t: Dictionary }) {
  const v = s.vitals?.latest[kind];
  const series = s.vitals?.series[kind] ?? [];
  const label = kind === "sugar" && v?.context ? t.v3.vitals.sugarCtx[v.context] : t.v3.vitals.kind[kind];
  const target = s.vitals?.targets[kind];
  return (
    <div>
      <p className="text-[0.944rem] text-ink-muted">{label}</p>
      <p className="font-display mt-0.5 text-[1.556rem] font-bold">
        {v ? (kind === "bp" ? `${v.value}/${v.value2}` : v.value) : "—"}
        {v && kind !== "bp" ? <span className="ml-1 text-base font-normal text-ink-muted">{t.v3.vitals.unit[kind]}</span> : null}
      </p>
      <Sparkline
        values={series.map((p) => p.value)}
        color={kind === "bp" ? "var(--color-chart-sys)" : "var(--color-chart-dia)"}
        band={target ? { low: target.low, high: target.high } : null}
      />
    </div>
  );
}

