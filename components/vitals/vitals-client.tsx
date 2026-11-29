"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Keyboard, Mic, Trash2, X } from "lucide-react";
import { api, ApiError, isUncertain, newKey } from "@/lib/api";
import { errorText, type Dictionary } from "@/lib/i18n";
import { fmtDate, fmtTimeIn } from "@/lib/format";
import type { SugarContext, Vital, VitalKind } from "@/lib/types";
import { VoiceTrigger } from "@/components/voice/voice-sheet";
import { useLanguage, useT } from "@/components/i18n-provider";
import { Card, CardTitle, Chip, LiveRegion, Notice, Segmented, Spinner, btn, field } from "@/components/ui";

export function readingLabel(r: Pick<Vital, "kind" | "value" | "value2" | "context">, t: Dictionary): string {
  const v = t.v3.vitals;
  if (r.kind === "bp") return `${v.short.bp} ${r.value}/${r.value2}`;
  const name = v.short[r.kind];
  const ctx = r.kind === "sugar" && r.context && r.context !== "random" ? ` (${v.ctx[r.context].toLowerCase()})` : "";
  return `${name} ${r.value} ${v.unit[r.kind]}${ctx}`;
}

/** "Say a reading" (voice) and "Type a reading" (form), as in the design. */
export function VitalsActions({ today, timeZone }: { today: string; timeZone: string }) {
  const t = useT();
  const v = t.v3.vitals;
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<VitalKind>("bp");
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [ctx, setCtx] = useState<SugarContext>("fasting");
  const [when, setWhen] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [key, setKey] = useState(newKey);

  function nowLocal() {
    // Wall-clock time in the patient's zone, for the datetime-local default.
    const parts = new Intl.DateTimeFormat("en-CA", {
      year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false, timeZone,
    }).formatToParts(new Date());
    const g = (k: string) => parts.find((p) => p.type === k)?.value ?? "00";
    return `${g("year")}-${g("month")}-${g("day")}T${g("hour") === "24" ? "00" : g("hour")}:${g("minute")}`;
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    const body = {
      kind,
      value: Number(a),
      value2: kind === "bp" ? Number(b) : null,
      context: kind === "sugar" ? ctx : null,
      // Naive local time: the API reads it in the patient's time zone.
      measured_at: when ? `${when}:00` : null,
      source: "typed",
    };
    try {
      const res = await api<{ reading: Vital }>("/v2/vitals", { json: body, key });
      setMsg({ kind: "success", text: v.saved(readingLabel(res.reading, t)) });
      setA("");
      setB("");
      setKey(newKey());
      router.refresh();
    } catch (err) {
      setMsg({ kind: "error", text: isUncertain(err) ? t.errors.unknownOutcome : errorText(t, err instanceof ApiError ? err.code : null) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />
      <div className="flex flex-wrap gap-4">
        <VoiceTrigger className={btn.primary}>
          <Mic aria-hidden="true" className="size-6" />
          {v.say}
        </VoiceTrigger>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => {
            setOpen((o) => !o);
            if (!when) setWhen(nowLocal());
          }}
          className={btn.secondary}
        >
          {open ? <X aria-hidden="true" className="size-6" /> : <Keyboard aria-hidden="true" className="size-6" />}
          {open ? t.common.close : v.type}
        </button>
      </div>
      {msg ? <Notice kind={msg.kind} className="saved-in">{msg.text}</Notice> : null}
      {open ? (
        <Card as="div" className="saved-in">
          <form onSubmit={submit} className="flex flex-col gap-5">
            <CardTitle>{v.formTitle}</CardTitle>
            <div>
              <p className={field.label}>{v.formKind}</p>
              <Segmented
                label={v.formKind}
                value={kind}
                onChange={(k) => setKind(k)}
                options={(["bp", "sugar", "pulse", "weight"] as VitalKind[]).map((k) => ({ value: k, label: v.kind[k] }))}
              />
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="v-a" className={field.label}>{kind === "bp" ? v.sys : v.value(v.unit[kind])}</label>
                <input
                  id="v-a"
                  required
                  inputMode="decimal"
                  pattern="[0-9]+([.,][0-9])?"
                  value={a}
                  onChange={(e) => setA(e.target.value.replace(",", "."))}
                  className={field.input}
                  placeholder={kind === "bp" ? "130" : kind === "sugar" ? "118" : kind === "pulse" ? "76" : "61.5"}
                />
              </div>
              {kind === "bp" ? (
                <div>
                  <label htmlFor="v-b" className={field.label}>{v.dia}</label>
                  <input id="v-b" required inputMode="numeric" pattern="[0-9]+" value={b} onChange={(e) => setB(e.target.value)} className={field.input} placeholder="82" />
                </div>
              ) : null}
            </div>
            {kind === "sugar" ? (
              <div>
                <p className={field.label}>{v.context}</p>
                <Segmented
                  label={v.context}
                  value={ctx}
                  onChange={setCtx}
                  options={(["fasting", "after_food", "random"] as SugarContext[]).map((c) => ({ value: c, label: v.ctx[c] }))}
                />
              </div>
            ) : null}
            <div className="max-w-sm">
              <label htmlFor="v-when" className={field.label}>{v.measuredAt}</label>
              <input
                id="v-when"
                type="datetime-local"
                value={when}
                max={`${today}T23:59`}
                onChange={(e) => setWhen(e.target.value)}
                className={field.input}
              />
            </div>
            <button type="submit" disabled={busy} className={`${btn.primary} self-start`}>
              {busy ? <Spinner label={t.common.saving} /> : v.save}
            </button>
          </form>
        </Card>
      ) : null}
    </div>
  );
}

type Group = { key: string; at: string; localDate: string; source: Vital["source"]; items: Vital[] };

/** Recent readings, grouped when taken together (e.g. BP and pulse at 8:00). */
export function ReadingsTable({ readings, timeZone, today, readOnly = false }: {
  readings: Vital[];
  timeZone: string;
  today: string;
  readOnly?: boolean;
}) {
  const t = useT();
  const lang = useLanguage();
  const v = t.v3.vitals;
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  const groups: Group[] = [];
  for (const r of readings) {
    const k = `${r.measured_at}|${r.source}`;
    const g = groups.find((x) => x.key === k);
    if (g) g.items.push(r);
    else groups.push({ key: k, at: r.measured_at, localDate: String(r.local_date), source: r.source, items: [r] });
  }
  const when = (g: Group) =>
    g.localDate === today ? `${t.common.today}, ${fmtTimeIn(g.at, lang, timeZone)}` : fmtDate(g.localDate, lang, "dayShort");

  async function remove(g: Group) {
    if (!window.confirm(v.confirmDelete)) return;
    setBusy(g.key);
    setMsg(null);
    try {
      for (const r of g.items) {
        await api(`/v2/vitals/${r.id}?expected_revision=${r.revision}`, { method: "DELETE" });
      }
      setMsg({ kind: "success", text: v.deleted });
      router.refresh();
    } catch (err) {
      setMsg({ kind: "error", text: errorText(t, err instanceof ApiError ? err.code : null) });
    } finally {
      setBusy(null);
    }
  }

  if (!readings.length) return <p className="text-lg text-ink-muted">{v.empty}</p>;
  return (
    <div className="flex flex-col gap-3">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />
      {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-[1.056rem]">
          <thead>
            <tr className="text-[0.944rem] text-ink-muted">
              <th scope="col" className="px-2 py-2.5">{v.when}</th>
              <th scope="col" className="px-2 py-2.5">{v.reading}</th>
              <th scope="col" className="px-2 py-2.5">{v.addedBy}</th>
              {readOnly ? null : <th scope="col" className="px-2 py-2.5"><span className="sr-only">{v.remove}</span></th>}
            </tr>
          </thead>
          <tbody>
            {groups.map((g) => {
              const label = g.items.map((r) => readingLabel(r, t)).join(" · ");
              return (
                <tr key={g.key} className="border-t border-line align-middle">
                  <th scope="row" className="px-2 py-3.5 font-bold whitespace-nowrap">{when(g)}</th>
                  <td className="px-2 py-3.5">{label}</td>
                  <td className="px-2 py-3.5"><Chip>{v.source[g.source]}</Chip></td>
                  {readOnly ? null : (
                    <td className="px-2 py-2 text-right">
                      {g.source === "note" ? (
                        <span className="sr-only">{v.fromNoteHint}</span>
                      ) : (
                        <button
                          type="button"
                          disabled={busy !== null}
                          onClick={() => remove(g)}
                          aria-label={v.removeLabel(label, when(g))}
                          className="inline-flex size-12 min-h-12 items-center justify-center rounded-full text-ink-muted hover:bg-danger-soft hover:text-danger"
                        >
                          {busy === g.key ? <Spinner label="" /> : <Trash2 aria-hidden="true" className="size-5" />}
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
