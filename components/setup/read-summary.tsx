"use client";

import { AlertTriangle, Check } from "lucide-react";
import type { Dictionary } from "@/lib/i18n";
import type { DraftItem } from "@/lib/types";
import { useT } from "@/components/i18n-provider";
import { Chip } from "@/components/ui";

type Slot = "morning" | "afternoon" | "night";
const slotOf = (hhmm: string): Slot => {
  const h = Number(hhmm.slice(0, 2));
  return h < 11 ? "morning" : h < 17 ? "afternoon" : "night";
};

/** "1-0-1", the morning-afternoon-night code doctors write, from the reviewed times. */
export function doseCode(times: string[]): string {
  const n = { morning: 0, afternoon: 0, night: 0 };
  for (const x of times) n[slotOf(x)] += 1;
  return `${n.morning}-${n.afternoon}-${n.night}`;
}

function plainWords(item: DraftItem, t: Dictionary): string {
  const s = t.v3.setup;
  const slots = (["morning", "afternoon", "night"] as Slot[]).filter((k) => item.times.some((x) => slotOf(x) === k));
  const names = slots.map((k) => s.slots[k]);
  const when = names.length === 1 ? s.only(names[0]) : names.length ? `${names.slice(0, -1).join(", ")} ${s.and} ${names[names.length - 1].toLowerCase()}` : "";
  return [when, item.instructions.trim().toLowerCase()].filter(Boolean).join(", ");
}

/**
 * The design's "We read your prescription" table: each line in plain words
 * with the doctor's code, and whether anything was hard to read. The
 * editable cards below stay the source of truth.
 */
export function ReadSummary({ items }: { items: DraftItem[] }) {
  const t = useT();
  if (!items.length) return null;
  return (
    <section aria-labelledby="read-title" className="glass mm-in flex flex-col gap-2 rounded-3xl p-6 md:p-7">
      <h2 id="read-title" className="text-2xl font-semibold">{t.v3.setup.readTitle}</h2>
      <p className="text-lg text-ink-muted">{t.v3.setup.readHint}</p>
      <ul className="mt-2">
        {items.map((it, i) => {
          const unsure = (it.uncertain_fields?.length ?? 0) > 0 || !it.medicine_name.trim();
          return (
            <li
              key={i}
              className="grid grid-cols-1 items-center gap-2 border-t-[1.5px] border-line py-4 sm:grid-cols-[minmax(0,1.2fr)_auto_minmax(0,1.4fr)_auto] sm:gap-4"
            >
              <p className="text-[1.222rem] font-bold break-words">{it.medicine_name || "—"}</p>
              <span className="font-mono text-xl text-ink-muted">{doseCode(it.times)}</span>
              <p className="text-xl">{plainWords(it, t)}</p>
              {unsure ? (
                <Chip tone="amber" icon={AlertTriangle}>{t.v3.setup.check}</Chip>
              ) : (
                <Chip tone="leaf" icon={Check}>{t.v3.setup.looksRight}</Chip>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
