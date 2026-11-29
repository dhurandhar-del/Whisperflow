"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AlertTriangle, Camera, CheckCircle2, Keyboard, Plus, RotateCcw } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { fmtClock } from "@/lib/format";
import type { Draft, DraftItem, DraftWarning, Schedule } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { useRequestKey } from "@/components/use-request-key";
import { ItemCard } from "@/components/setup/item-card";
import { ReadSummary } from "@/components/setup/read-summary";
import { Card, LiveRegion, Notice, Spinner, btn } from "@/components/ui";

type Phase = "choose" | "uploading" | "reading" | "failed" | "manual" | "review" | "published";

const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;
const blank = (): DraftItem => ({ medicine_name: "", dose_text: "", instructions: "", times: ["08:00"], duration_days: null });

function normalize(items: DraftItem[]): DraftItem[] {
  return items.map((i) => ({
    medicine_name: i.medicine_name ?? "",
    dose_text: i.dose_text ?? "",
    instructions: i.instructions ?? "",
    times: i.times?.length ? i.times : ["08:00"],
    duration_days: i.duration_days ?? null,
    start_date: i.start_date ?? null,
    uncertain_fields: i.uncertain_fields ?? [],
  }));
}

/** What the API receives: trimmed, times de-duplicated, review flags cleared. */
function clean(items: DraftItem[]): DraftItem[] {
  return items.map((i) => ({
    medicine_name: i.medicine_name.trim(),
    dose_text: i.dose_text.trim(),
    instructions: i.instructions.trim(),
    times: [...new Set(i.times.filter((x) => TIME_RE.test(x)))].sort(),
    duration_days: i.duration_days || null,
    start_date: i.start_date ?? null,
    uncertain_fields: [],
  }));
}

/**
 * Prescription setup: a photo (extracted by the worker) or manual entry,
 * then review in editable cards, then an explicit Approve that publishes a
 * new schedule version. Drafts stay in memory only.
 */
export function SetupClient({ initialSchedule }: { initialSchedule: Schedule }) {
  const t = useT();
  const lang = useLanguage();
  const [phase, setPhase] = useState<Phase>("choose");
  const [items, setItems] = useState<DraftItem[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [warnings, setWarnings] = useState<DraftWarning[]>([]);
  const [schedule, setSchedule] = useState(initialSchedule);
  const [keep, setKeep] = useState<Set<string>>(() => new Set(initialSchedule.items.map((i) => i.id)));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [published, setPublished] = useState(0);
  const fileRef = useRef<HTMLInputElement>(null);
  const alive = useRef(true);
  const publishKey = useRequestKey();

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  function validate(list: DraftItem[]): string | null {
    for (let i = 0; i < list.length; i++) {
      if (!list[i].medicine_name.trim()) return t.setup.needName(i + 1);
      if (!list[i].times.some((x) => TIME_RE.test(x))) return t.setup.needTime(i + 1);
    }
    return null;
  }

  async function upload(file: File) {
    setError(null);
    setPhase("uploading");
    const form = new FormData();
    form.append("image", file);
    try {
      const res = await api<{ job_id: string; draft: Draft }>("/v2/prescriptions/drafts", { form });
      setPhase("reading");
      const started = Date.now();
      while (alive.current && Date.now() - started < 120_000) {
        await new Promise((r) => setTimeout(r, 2000));
        const job = await api<{ status: Draft["status"]; draft: Draft }>(`/v2/jobs/${res.job_id}`);
        if (job.status === "ready") {
          setDraft(job.draft);
          setItems(normalize(job.draft.items));
          setWarnings(job.draft.warnings);
          setPhase("review");
          return;
        }
        if (job.status === "failed") {
          setError(errorText(t, job.draft.error_code));
          setPhase("failed");
          return;
        }
      }
      if (alive.current) {
        setError(t.errors.temporarily_unavailable);
        setPhase("failed");
      }
    } catch (e) {
      setError(errorText(t, e instanceof ApiError ? e.code : null));
      setPhase("failed");
    }
  }

  async function toReview() {
    const msg = validate(items);
    if (msg) return setError(msg);
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ draft: Draft }>("/v2/prescriptions/drafts/manual", { json: { items: clean(items) } });
      setDraft(res.draft);
      setItems(normalize(res.draft.items));
      setWarnings(res.draft.warnings);
      setPhase("review");
    } catch (e) {
      setError(errorText(t, e instanceof ApiError ? e.code : null));
    } finally {
      setBusy(false);
    }
  }

  async function approve() {
    if (!draft) return;
    const msg = items.length ? validate(items) : null;
    if (msg) return setError(msg);
    setBusy(true);
    setError(null);
    try {
      await api(`/v2/prescriptions/${draft.id}/publish`, {
        json: { draft_revision: draft.revision, items: clean(items), keep_item_ids: [...keep] },
        key: publishKey.get(),
      });
      publishKey.reset();
      setPublished(items.length + keep.size);
      setPhase("published");
    } catch (e) {
      if (isUncertain(e)) {
        setError(e instanceof ApiError && e.code === "network" ? t.errors.network : t.errors.unknownOutcome);
      } else {
        publishKey.reset();
        const code = e instanceof ApiError ? e.code : null;
        setError(errorText(t, code));
        if (code === "stale_schedule") {
          const s = await api<Schedule>("/v2/schedule").catch(() => null);
          if (s) {
            setSchedule(s);
            setKeep(new Set(s.items.map((i) => i.id)));
          }
        }
      }
    } finally {
      setBusy(false);
    }
  }

  function startOver() {
    setPhase("choose");
    setItems([]);
    setDraft(null);
    setWarnings([]);
    setError(null);
    publishKey.reset();
  }

  const status =
    phase === "uploading" ? t.setup.uploading : phase === "reading" ? t.setup.reading : phase === "published" ? t.setup.publishedTitle : null;

  if (phase === "published") {
    return (
      <Card className="saved-in flex flex-col items-start gap-4">
        <LiveRegion message={status} />
        <p className="flex items-center gap-3 text-2xl font-bold text-success">
          <CheckCircle2 aria-hidden="true" className="size-8" />
          {t.setup.publishedTitle}
        </p>
        <p className="text-lg">{t.setup.publishedBody(published)}</p>
        <Link href="/today" className={btn.primary}>
          {t.setup.goToday}
        </Link>
      </Card>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={status} />
      <input
        ref={fileRef}
        type="file"
        accept="image/jpeg,image/png,image/webp,image/heic"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) void upload(f);
        }}
      />

      {phase === "choose" ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Card className="flex flex-col gap-3">
            <h2 className="text-2xl font-bold">{t.setup.photoTitle}</h2>
            <p className="text-lg text-ink-muted">{t.setup.photoHint}</p>
            <button type="button" className={btn.primary} onClick={() => fileRef.current?.click()}>
              <Camera aria-hidden="true" className="size-6" />
              {t.setup.choosePhoto}
            </button>
          </Card>
          <Card className="flex flex-col gap-3">
            <h2 className="text-2xl font-bold">{t.setup.manualTitle}</h2>
            <p className="text-lg text-ink-muted">{t.setup.manualHint}</p>
            <button
              type="button"
              className={btn.secondary}
              onClick={() => {
                setItems([blank()]);
                setPhase("manual");
              }}
            >
              <Keyboard aria-hidden="true" className="size-6" />
              {t.setup.startManual}
            </button>
          </Card>
        </div>
      ) : null}

      {phase === "uploading" || phase === "reading" ? (
        <Card className="text-xl font-semibold" aria-busy="true">
          <Spinner label={status ?? ""} />
        </Card>
      ) : null}

      {phase === "failed" ? (
        <Card className="flex flex-col gap-3">
          <h2 className="flex items-center gap-2 text-2xl font-bold">
            <AlertTriangle aria-hidden="true" className="size-7 text-warning" />
            {t.setup.failedTitle}
          </h2>
          {error ? <p className="text-lg">{error}</p> : null}
          <p className="text-lg text-ink-muted">{t.setup.failedBody}</p>
          <div className="flex flex-wrap gap-3">
            <button type="button" className={btn.primary} onClick={() => fileRef.current?.click()}>
              <Camera aria-hidden="true" className="size-6" />
              {t.setup.tryAnotherPhoto}
            </button>
            <button
              type="button"
              className={btn.secondary}
              onClick={() => {
                setError(null);
                setItems([blank()]);
                setPhase("manual");
              }}
            >
              <Keyboard aria-hidden="true" className="size-6" />
              {t.setup.enterManually}
            </button>
          </div>
        </Card>
      ) : null}

      {phase === "manual" || phase === "review" ? (
        <>
          {phase === "review" ? (
            <div>
              <h2 className="text-2xl font-bold">{t.setup.reviewTitle}</h2>
              <p className="text-lg text-ink-muted">{t.setup.reviewHint}</p>
            </div>
          ) : null}

          {phase === "review" ? <ReadSummary items={items} /> : null}

          {warnings.filter((w) => w.kind === "possible_duplicate").length ? (
            <section className="rounded-2xl border-2 border-warning bg-warning-soft px-5 py-4 text-warning" aria-labelledby="dup-title">
              <h3 id="dup-title" className="flex items-center gap-2 text-xl font-bold">
                <AlertTriangle aria-hidden="true" className="size-6" />
                {t.setup.duplicatesTitle}
              </h3>
              <ul className="mt-2 flex list-disc flex-col gap-1 pl-6 text-lg">
                {warnings
                  .filter((w) => w.kind === "possible_duplicate")
                  .map((w, i) => (
                    <li key={i}>{t.setup.duplicate(w.medicines?.[0] ?? "", w.medicines?.[1] ?? "", w.ingredient ?? "")}</li>
                  ))}
              </ul>
            </section>
          ) : null}

          <ul className="flex flex-col gap-4">
            {items.map((it, i) => (
              <ItemCard
                key={i}
                item={it}
                index={i}
                onChange={(next) => setItems((all) => all.map((x, xi) => (xi === i ? next : x)))}
                onRemove={() => setItems((all) => all.filter((_, xi) => xi !== i))}
              />
            ))}
          </ul>
          {items.length < 20 ? (
            <button type="button" className={`${btn.secondary} self-start`} onClick={() => setItems((all) => [...all, blank()])}>
              <Plus aria-hidden="true" className="size-6" />
              {t.setup.addMedicine}
            </button>
          ) : null}

          {phase === "review" && schedule.items.length ? (
            <fieldset className="rounded-2xl border-2 border-line px-5 py-4">
              <legend className="px-1 text-xl font-bold">{t.setup.currentTitle}</legend>
              <p className="mb-3 text-base text-ink-muted">{t.setup.currentHint}</p>
              <ul className="flex flex-col gap-2">
                {schedule.items.map((s) => (
                  <li key={s.id}>
                    <label className="flex min-h-touch cursor-pointer items-center gap-4 rounded-xl px-2 hover:bg-surface-muted">
                      <input
                        type="checkbox"
                        className="size-7 accent-(--color-accent)"
                        checked={keep.has(s.id)}
                        aria-label={t.setup.keep(s.medicine_name)}
                        onChange={(e) =>
                          setKeep((cur) => {
                            const n = new Set(cur);
                            if (e.target.checked) n.add(s.id);
                            else n.delete(s.id);
                            return n;
                          })
                        }
                      />
                      <span>
                        <span className="block text-lg font-bold">{s.medicine_name}</span>
                        <span className="block text-base text-ink-muted">
                          {[s.dose_text, s.times.map((x) => fmtClock(x, lang)).join(", ")].filter(Boolean).join(" · ")}
                        </span>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            </fieldset>
          ) : null}

          {error ? <Notice kind="error">{error}</Notice> : null}

          <div className="flex flex-wrap gap-3">
            {phase === "manual" ? (
              <button type="button" className={btn.primary} disabled={busy || !items.length} onClick={toReview} aria-busy={busy}>
                {busy ? <Spinner label={t.common.saving} /> : t.setup.continueReview}
              </button>
            ) : (
              <button
                type="button"
                className={btn.primary}
                disabled={busy || (!items.length && !keep.size)}
                onClick={approve}
                aria-busy={busy}
              >
                {busy ? (
                  <Spinner label={t.common.saving} />
                ) : (
                  <>
                    <CheckCircle2 aria-hidden="true" className="size-6" />
                    {t.setup.approve}
                  </>
                )}
              </button>
            )}
            <button type="button" className={btn.secondary} onClick={startOver} disabled={busy}>
              <RotateCcw aria-hidden="true" className="size-5" />
              {t.setup.startOver}
            </button>
          </div>
        </>
      ) : null}
    </div>
  );
}
