import type { Dictionary } from "@/lib/i18n";
import type { Note } from "@/lib/types";
import { Chip } from "@/components/ui";

type Facts = NonNullable<Note["facts"]>;

/** Words for each extracted detail, in the reader's language. */
export function factLabels(facts: Facts | undefined, t: Dictionary): string[] {
  if (!facts) return [];
  const f = t.v3.facts;
  const out: string[] = [];
  for (const s of facts.symptoms ?? []) {
    const name =
      s.kind === "other"
        ? s.label || f.symptom.other
        : s.kind === "pain" && s.body_part
          ? f.pain[s.body_part as keyof typeof f.pain] ?? f.pain.other
          : f.symptom[s.kind as keyof typeof f.symptom] ?? s.kind;
    out.push(s.severity ? `${name} · ${f.severity[s.severity]}` : name);
  }
  for (const e of facts.events ?? []) out.push(e.kind === "other" ? e.label || f.event.other : f.event[e.kind as keyof typeof f.event] ?? e.kind);
  for (const m of facts.medicines ?? []) {
    const short = m.name.replace(/\s+\d.*$/, "");
    out.push((f.med[m.action as keyof typeof f.med] ?? f.med.mentioned)(short));
  }
  return [...new Set(out)];
}

/** The note's details as chips, plus the readings it added to Vitals. */
export function FactChips({ note, t }: { note: Note; t: Dictionary }) {
  const labels = factLabels(note.facts, t);
  const readings = (note.vitals ?? []).map((v) =>
    v.kind === "bp" ? `${t.v3.vitals.short.bp} ${v.value}/${v.value2}` : `${t.v3.vitals.short[v.kind]} ${v.value} ${t.v3.vitals.unit[v.kind]}`,
  );
  if (!labels.length && !readings.length) return null;
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-sm font-bold tracking-wide text-ink-muted uppercase">{t.v3.facts.found}</span>
      <ul className="flex flex-wrap gap-2">
        {labels.map((l) => (
          <li key={l}><Chip tone="rose">{l}</Chip></li>
        ))}
        {readings.map((r) => (
          <li key={r}><Chip tone="leaf">{r}</Chip></li>
        ))}
      </ul>
    </div>
  );
}
