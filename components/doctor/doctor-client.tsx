"use client";

import { useState } from "react";
import { CalendarClock, Eye, Info, ShieldOff, XCircle } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { fmtDate, fmtDateTime } from "@/lib/format";
import type { Note, Preview, Slot, Visit, VisitStatus } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { useRequestKey } from "@/components/use-request-key";
import { PacketView } from "@/components/packet-view";
import { Card, LiveRegion, Notice, SimulatedBadge, Spinner, btn } from "@/components/ui";

const STATUS_STYLE: Record<VisitStatus, string> = {
  requested: "border-line bg-surface text-ink",
  confirmed: "border-success bg-success-soft text-success",
  canceled: "border-line bg-surface text-ink-muted",
  failed: "border-danger bg-danger-soft text-danger",
};

/**
 * Pick a slot (shown in the patient's zone and language), choose records,
 * preview exactly what the clinician will see, then book with that
 * preview's hash. Conflicts come back with fresh options.
 */
export function DoctorClient({
  timeZone,
  initialSlots,
  initialVisits,
  notes,
}: {
  timeZone: string;
  initialSlots: Slot[];
  initialVisits: Visit[];
  notes: Note[];
}) {
  const t = useT();
  const lang = useLanguage();
  const [slots, setSlots] = useState(initialSlots);
  const [visits, setVisits] = useState(initialVisits);
  const [slotId, setSlotId] = useState<string | null>(null);
  const [noteIds, setNoteIds] = useState<Set<string>>(new Set());
  const [includeSchedule, setIncludeSchedule] = useState(true);
  const [includeDoses, setIncludeDoses] = useState(true);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: "success" | "error" | "warning"; text: string } | null>(null);
  const bookKey = useRequestKey();

  const selection = () => ({ note_ids: [...noteIds], include_schedule: includeSchedule, include_doses: includeDoses });
  const changed = () => {
    setPreview(null);
    bookKey.reset();
  };

  async function reloadVisits() {
    const v = await api<{ visits: Visit[] }>("/v2/visits");
    setVisits(v.visits);
  }

  async function doPreview() {
    setBusy("preview");
    setMsg(null);
    try {
      setPreview(await api<Preview>("/v2/visits/preview", { json: selection() }));
    } catch (e) {
      setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
    } finally {
      setBusy(null);
    }
  }

  async function book() {
    if (!preview) return;
    if (!slotId) return setMsg({ kind: "error", text: t.doctor.pickSlot });
    setBusy("book");
    setMsg(null);
    try {
      await api("/v2/visits", { json: { ...selection(), slot_id: slotId, preview_hash: preview.preview_hash }, key: bookKey.get() });
      bookKey.reset();
      setMsg({ kind: "success", text: t.doctor.booked });
      setPreview(null);
      setSlotId(null);
      setSlots((all) => all.filter((s) => s.id !== slotId));
      await reloadVisits();
    } catch (e) {
      if (isUncertain(e)) {
        setMsg({ kind: "error", text: e instanceof ApiError && e.code === "network" ? t.errors.network : t.errors.unknownOutcome });
        return;
      }
      bookKey.reset();
      const err = e instanceof ApiError ? e : null;
      setMsg({ kind: "warning", text: errorText(t, err?.code) });
      if (err?.code === "slot_taken") {
        setSlots((err.detail.slots as Slot[]) ?? []);
        setSlotId(null);
      } else if (err?.code === "preview_stale") {
        setPreview({ preview: err.detail.preview as Preview["preview"], preview_hash: err.detail.preview_hash as string });
      } else if (err?.code === "slot_not_found") {
        const s = await api<{ slots: Slot[] }>("/v2/visits/slots").catch(() => null);
        if (s) setSlots(s.slots);
        setSlotId(null);
      }
    } finally {
      setBusy(null);
    }
  }

  async function visitAction(v: Visit, action: "cancel" | "revoke") {
    if (action === "cancel" && !window.confirm(t.doctor.confirmCancel)) return;
    setBusy(v.id + action);
    setMsg(null);
    try {
      await api(`/v2/visits/${v.id}/${action === "cancel" ? "cancel" : "packet/revoke"}`, { method: "POST" });
      setMsg({ kind: "success", text: action === "cancel" ? t.doctor.canceled : t.doctor.revokedDone });
      await reloadVisits();
    } catch (e) {
      setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
    } finally {
      setBusy(null);
    }
  }

  const anySimulated = slots.some((s) => s.simulated) || visits.some((v) => v.simulated);

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />
      {anySimulated ? (
        <p className="flex items-start gap-3 rounded-2xl border-2 border-warning bg-warning-soft px-5 py-4 text-lg font-semibold text-warning">
          <Info aria-hidden="true" className="mt-0.5 size-6 shrink-0" />
          {t.doctor.simulatedNote}
        </p>
      ) : null}

      <Card>
        <fieldset>
          <legend className="text-2xl font-bold">{t.doctor.slotsTitle}</legend>
          <p className="mb-3 text-base text-ink-muted">{t.doctor.timesIn(timeZone.replace(/_/g, " "))}</p>
          {slots.length === 0 ? (
            <p className="text-lg text-ink-muted">{t.doctor.slotsEmpty}</p>
          ) : (
            <ul className="grid max-h-[28rem] gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
              {slots.map((s) => (
                <li key={s.id}>
                  <label
                    className={`flex min-h-touch cursor-pointer items-start gap-3 rounded-xl border-2 px-4 py-3 has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-accent ${
                      slotId === s.id ? "border-accent bg-accent-soft" : "border-line bg-surface"
                    }`}
                  >
                    <input
                      type="radio"
                      name="slot"
                      value={s.id}
                      checked={slotId === s.id}
                      onChange={() => {
                        setSlotId(s.id);
                        bookKey.reset();
                      }}
                      className="mt-1 size-6 shrink-0 accent-(--color-accent)"
                    />
                    <span>
                      <span className="block text-lg font-bold">{fmtDateTime(s.starts_at, lang, timeZone)}</span>
                      <span className="block text-base text-ink-muted">{t.doctor.with(s.display_name, s.specialty)}</span>
                      {s.simulated ? <SimulatedBadge label={t.common.simulated} /> : null}
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
      </Card>

      <Card>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 text-2xl font-bold">{t.doctor.shareTitle}</legend>
          {[
            { label: t.doctor.includeSchedule, checked: includeSchedule, set: setIncludeSchedule },
            { label: t.doctor.includeDoses, checked: includeDoses, set: setIncludeDoses },
          ].map((o) => (
            <label key={o.label} className="flex min-h-touch cursor-pointer items-center gap-3">
              <input
                type="checkbox"
                checked={o.checked}
                onChange={(e) => {
                  o.set(e.target.checked);
                  changed();
                }}
                className="size-7 accent-(--color-accent)"
              />
              <span className="text-lg font-semibold">{o.label}</span>
            </label>
          ))}
          <p className="mt-2 text-lg font-bold">{t.doctor.chooseNotes}</p>
          {notes.length === 0 ? (
            <p className="text-base text-ink-muted">{t.doctor.noNotes}</p>
          ) : (
            <ul className="flex max-h-72 flex-col gap-1 overflow-y-auto">
              {notes.map((n) => (
                <li key={n.id}>
                  <label className="flex min-h-touch cursor-pointer items-start gap-3 rounded-xl px-2 py-2 hover:bg-surface">
                    <input
                      type="checkbox"
                      checked={noteIds.has(n.id)}
                      onChange={(e) => {
                        setNoteIds((cur) => {
                          const next = new Set(cur);
                          if (e.target.checked) next.add(n.id);
                          else next.delete(n.id);
                          return next;
                        });
                        changed();
                      }}
                      className="mt-1 size-7 shrink-0 accent-(--color-accent)"
                    />
                    <span>
                      <span className="block text-base font-semibold text-ink-muted">{fmtDate(n.observed_on, lang)}</span>
                      <span className="line-clamp-2 block text-lg">{n.body}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
        <button type="button" onClick={doPreview} disabled={busy === "preview"} className={`${btn.secondary} mt-4`}>
          {busy === "preview" ? (
            <Spinner label={t.common.loading} />
          ) : (
            <>
              <Eye aria-hidden="true" className="size-6" />
              {t.doctor.previewButton}
            </>
          )}
        </button>
      </Card>

      {preview ? (
        <Card aria-labelledby="preview-title" className="saved-in">
          <h2 id="preview-title" className="mb-3 text-2xl font-bold">
            {t.doctor.previewTitle}
          </h2>
          <PacketView records={preview.preview} />
          <button type="button" onClick={book} disabled={busy === "book" || !slotId} className={`${btn.primary} mt-4`}>
            {busy === "book" ? (
              <Spinner label={t.common.saving} />
            ) : (
              <>
                <CalendarClock aria-hidden="true" className="size-6" />
                {t.doctor.book}
              </>
            )}
          </button>
          {!slotId ? <p className="mt-2 text-base text-ink-muted">{t.doctor.pickSlot}</p> : null}
        </Card>
      ) : null}

      {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}

      <section aria-labelledby="visits-title">
        <h2 id="visits-title" className="mb-3 text-2xl font-bold">
          {t.doctor.visitsTitle}
        </h2>
        {visits.length === 0 ? (
          <p className="text-lg text-ink-muted">{t.doctor.noVisits}</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {visits.map((v) => (
              <li key={v.id} className="rounded-2xl border-2 border-line bg-surface-muted px-5 py-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-lg font-bold">{fmtDateTime(v.starts_at, lang, timeZone)}</p>
                    <p className="text-base text-ink-muted">{t.doctor.with(v.display_name, v.specialty)}</p>
                    {v.simulated ? <SimulatedBadge label={t.common.simulated} /> : null}
                  </div>
                  <span className={`rounded-full border-2 px-3 py-1 text-base font-bold ${STATUS_STYLE[v.status]}`}>
                    {t.doctor.visitStatus[v.status]}
                  </span>
                </div>
                {v.packet_revoked_at ? (
                  <p className="mt-2 flex items-center gap-2 text-base text-ink-muted">
                    <ShieldOff aria-hidden="true" className="size-5" />
                    {t.doctor.revoked}
                  </p>
                ) : null}
                {v.status === "requested" || v.status === "confirmed" ? (
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button type="button" className={btn.secondary} disabled={busy !== null} onClick={() => visitAction(v, "cancel")}>
                      <XCircle aria-hidden="true" className="size-5" />
                      {t.doctor.cancel}
                    </button>
                    {v.packet_id && !v.packet_revoked_at ? (
                      <button type="button" className={btn.secondary} disabled={busy !== null} onClick={() => visitAction(v, "revoke")}>
                        <ShieldOff aria-hidden="true" className="size-5" />
                        {t.doctor.revoke}
                      </button>
                    ) : null}
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
