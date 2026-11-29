"use client";

import { AlertTriangle, Plus, Trash2, X } from "lucide-react";
import type { DraftItem } from "@/lib/types";
import { useT } from "@/components/i18n-provider";
import { btn, field } from "@/components/ui";

/** One editable medicine. Fields the extractor was unsure about are highlighted. */
export function ItemCard({
  item,
  index,
  onChange,
  onRemove,
}: {
  item: DraftItem;
  index: number;
  onChange: (item: DraftItem) => void;
  onRemove: () => void;
}) {
  const t = useT();
  const uncertain = new Set(item.uncertain_fields ?? []);
  const id = (f: string) => `item-${index}-${f}`;
  const flag = (f: string) => (uncertain.has(f) ? "border-warning bg-warning-soft" : "");
  const set = (patch: Partial<DraftItem>) => onChange({ ...item, ...patch });

  return (
    <li className="rounded-2xl border-2 border-line bg-surface-muted px-5 py-5">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h3 className="text-xl font-bold">{t.setup.card(index + 1)}</h3>
        <button type="button" onClick={onRemove} className={btn.quiet} aria-label={`${t.setup.removeMedicine} (${index + 1})`}>
          <Trash2 aria-hidden="true" className="size-5" />
          {t.setup.removeMedicine}
        </button>
      </div>
      <div className="flex flex-col gap-4">
        <div>
          <label htmlFor={id("name")} className={field.label}>
            {t.setup.name}
          </label>
          <input
            id={id("name")}
            required
            maxLength={120}
            value={item.medicine_name}
            onChange={(e) => set({ medicine_name: e.target.value })}
            className={`${field.input} ${flag("medicine_name")}`}
            aria-describedby={uncertain.has("medicine_name") ? id("name-unsure") : undefined}
          />
          <div id={id("name-unsure")}>
            <Unsure show={uncertain.has("medicine_name")} text={t.setup.uncertain} />
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor={id("dose")} className={field.label}>
              {t.setup.dose}
            </label>
            <input
              id={id("dose")}
              maxLength={120}
              value={item.dose_text}
              placeholder={t.setup.dosePlaceholder}
              onChange={(e) => set({ dose_text: e.target.value })}
              className={`${field.input} ${flag("dose_text")}`}
            />
            <Unsure show={uncertain.has("dose_text")} text={t.setup.uncertain} />
          </div>
          <div>
            <label htmlFor={id("duration")} className={field.label}>
              {t.setup.duration}
            </label>
            <input
              id={id("duration")}
              type="number"
              inputMode="numeric"
              min={1}
              max={3650}
              value={item.duration_days ?? ""}
              onChange={(e) => set({ duration_days: e.target.value ? Math.max(1, Number(e.target.value)) : null })}
              className={`${field.input} ${flag("duration_days")}`}
              aria-describedby={id("duration-hint")}
            />
            <p id={id("duration-hint")} className={field.hint}>
              {t.setup.durationHint}
            </p>
          </div>
        </div>
        <div>
          <label htmlFor={id("instructions")} className={field.label}>
            {t.setup.instructions}
          </label>
          <input
            id={id("instructions")}
            maxLength={300}
            value={item.instructions}
            placeholder={t.setup.instructionsPlaceholder}
            onChange={(e) => set({ instructions: e.target.value })}
            className={`${field.input} ${flag("instructions")}`}
          />
          <Unsure show={uncertain.has("instructions")} text={t.setup.uncertain} />
        </div>
        <fieldset className={`rounded-xl border-2 px-4 py-3 ${uncertain.has("times") ? "border-warning bg-warning-soft" : "border-line"}`}>
          <legend className="px-1 text-lg font-semibold">{t.setup.times}</legend>
          <Unsure show={uncertain.has("times")} text={t.setup.uncertain} />
          <ul className="mt-2 flex flex-col gap-2">
            {item.times.map((time, ti) => (
              <li key={ti} className="flex items-center gap-2">
                <label htmlFor={id(`time-${ti}`)} className="sr-only">
                  {t.setup.timeLabel(ti + 1)}
                </label>
                <input
                  id={id(`time-${ti}`)}
                  type="time"
                  required
                  value={time}
                  onChange={(e) => set({ times: item.times.map((x, xi) => (xi === ti ? e.target.value : x)) })}
                  className={`${field.input} max-w-48`}
                />
                {item.times.length > 1 ? (
                  <button
                    type="button"
                    aria-label={t.setup.removeTime(ti + 1)}
                    onClick={() => set({ times: item.times.filter((_, xi) => xi !== ti) })}
                    className="inline-flex size-14 items-center justify-center rounded-xl text-ink-muted hover:bg-surface"
                  >
                    <X aria-hidden="true" className="size-6" />
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
          {item.times.length < 6 ? (
            <button type="button" onClick={() => set({ times: [...item.times, "20:00"] })} className={`${btn.quiet} mt-1 -ml-3`}>
              <Plus aria-hidden="true" className="size-5" />
              {t.setup.addTime}
            </button>
          ) : null}
        </fieldset>
      </div>
    </li>
  );
}

function Unsure({ show, text }: { show: boolean; text: string }) {
  return show ? (
    <p className="mt-1 flex items-center gap-2 text-base font-semibold text-warning">
      <AlertTriangle aria-hidden="true" className="size-5" />
      {text}
    </p>
  ) : null;
}
