"use client";

import { useEffect, useState } from "react";
import { CalendarClock, Check, Eye, ShieldOff, Video, XCircle } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { fmtDate, fmtDateTime, fmtTimeIn } from "@/lib/format";
import type { Note, Packet, Preview, Slot, Visit, VisitStatus } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { useRequestKey } from "@/components/use-request-key";
import { PacketView } from "@/components/packet-view";
import { Card, CardTitle, Chip, LiveRegion, Notice, Spinner, btn, type ChipTone } from "@/components/ui";

const STATUS_TONE: Record<VisitStatus, ChipTone> = { requested: "rose", confirmed: "leaf", canceled: "neutral", failed: "coral" };
const JOIN_EARLY_MS = 10 * 60 * 1000;

const isLive = (v: Visit) => (v.status === "requested" || v.status === "confirmed") && new Date(v.ends_at) > new Date();

/**
 * The patient's doctor screen. With an upcoming visit: when and with whom,
 * Join call (opens 10 minutes before), Change time, and exactly what the
 * doctor will see. Without one: pick a slot, tick what to share, preview,
 * and book with that preview's hash.
 */
export function DoctorClient({
  timeZone,
  initialSlots,
  initialVisits,
  notes,
  upcomingPacket,
}: {
  timeZone: string;
  initialSlots: Slot[];
  initialVisits: Visit[];
  notes: Note[];
  upcomingPacket: Packet | null;
}) {
  const t = useT();
  const lang = useLanguage();
  const [slots, setSlots] = useState(initialSlots);
  const [visits, setVisits] = useState(initialVisits);
  const [packet, setPacket] = useState(upcomingPacket);
  const [slotId, setSlotId] = useState<string | null>(null);
  const [noteIds, setNoteIds] = useState<Set<string>>(new Set());
  const [includeSchedule, setIncludeSchedule] = useState(true);
  const [includeDoses, setIncludeDoses] = useState(true);
  const [includeVitals, setIncludeVitals] = useState(true);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: "success" | "error" | "warning" | "info"; text: string } | null>(null);
  const bookKey = useRequestKey();

  const upcoming = visits.filter(isLive).sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0] ?? null;
  const earlier = visits.filter((v) => v.id !== upcoming?.id);

  const selection = () => ({
    note_ids: [...noteIds],
    include_schedule: includeSchedule,
    include_doses: includeDoses,
    include_vitals: includeVitals,
  });
  const changed = () => {
    setPreview(null);
    bookKey.reset();
  };

  async function reloadVisits() {
    const v = await api<{ visits: Visit[] }>("/v2/visits");
    setVisits(v.visits);
    const next = v.visits.filter(isLive).sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0];
    setPacket(next ? await api<Packet>(`/v2/visits/${next.id}/packet`).catch(() => null) : null);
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

  async function visitAction(v: Visit, action: "cancel" | "revoke" | "change") {
    if (action === "cancel" && !window.confirm(t.doctor.confirmCancel)) return;
    if (action === "change" && !window.confirm(t.v3.doctor.changeConfirm)) return;
    setBusy(v.id + action);
    setMsg(null);
    try {
      await api(`/v2/visits/${v.id}/${action === "revoke" ? "packet/revoke" : "cancel"}`, { method: "POST" });
      setMsg({ kind: "success", text: action === "revoke" ? t.doctor.revokedDone : t.doctor.canceled });
      await reloadVisits();
      if (action !== "revoke") {
        const s = await api<{ slots: Slot[] }>("/v2/visits/slots").catch(() => null);
        if (s) setSlots(s.slots);
      }
    } catch (e) {
      setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />
      {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}

      {upcoming ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <UpcomingCard
            v={upcoming}
            timeZone={timeZone}
            busy={busy}
            onChange={() => visitAction(upcoming, "change")}
            onCancel={() => visitAction(upcoming, "cancel")}
          />
          <Card delay={2}>
            <CardTitle>{t.v3.doctor.whatSee}</CardTitle>
            <p className="text-lg text-ink-muted">{t.v3.doctor.whatSeeHint}</p>
            {packet && !upcoming.packet_revoked_at ? (
              <>
                <ul>
                  {packet.records.schedule.length || packet.records.dose_summary ? <Ticked label={t.v3.doctor.meds} on /> : null}
                  {packet.records.vitals?.length ? <Ticked label={t.v3.doctor.vitalsItem} on /> : null}
                  {packet.records.notes.map((n) => (
                    <Ticked key={n.id} on label={t.v3.doctor.noteItem(shorten(n.body), fmtDate(n.observed_on, lang, "short"))} />
                  ))}
                  {notes
                    .filter((n) => !packet.records.notes.some((p) => p.id === n.id))
                    .slice(0, 3)
                    .map((n) => (
                      <Ticked key={n.id} on={false} label={t.v3.doctor.noteItem(shorten(n.body), fmtDate(n.observed_on, lang, "short"))} />
                    ))}
                </ul>
                <button
                  type="button"
                  disabled={busy !== null}
                  onClick={() => visitAction(upcoming, "revoke")}
                  className={`${btn.help} self-start`}
                >
                  <ShieldOff aria-hidden="true" className="size-5" />
                  {t.doctor.revoke}
                </button>
              </>
            ) : (
              <p className="flex items-center gap-2 text-lg text-ink-muted">
                <ShieldOff aria-hidden="true" className="size-5" />
                {t.doctor.revoked}
              </p>
            )}
          </Card>
        </div>
      ) : (
        <BookingFlow
          timeZone={timeZone}
          slots={slots}
          slotId={slotId}
          onSlot={(id) => {
            setSlotId(id);
            bookKey.reset();
          }}
          notes={notes}
          noteIds={noteIds}
          setNoteIds={(n) => {
            setNoteIds(n);
            changed();
          }}
          toggles={[
            { label: t.doctor.includeSchedule, checked: includeSchedule, set: setIncludeSchedule },
            { label: t.doctor.includeDoses, checked: includeDoses, set: setIncludeDoses },
            { label: t.v3.doctor.vitalsItem, checked: includeVitals, set: setIncludeVitals },
          ]}
          onToggle={changed}
          preview={preview}
          busy={busy}
          onPreview={doPreview}
          onBook={book}
        />
      )}

      {earlier.length ? (
        <Card delay={4}>
          <CardTitle id="visits-title">{t.v3.doctor.earlier}</CardTitle>
          <ul aria-labelledby="visits-title">
            {earlier.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center justify-between gap-3 border-t-[1.5px] border-line py-4">
                <div>
                  <p className="text-lg font-bold">{fmtDateTime(v.starts_at, lang, timeZone)}</p>
                  <p className="text-base text-ink-muted">{t.doctor.with(v.display_name, v.specialty)}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Chip tone={STATUS_TONE[v.status]}>{t.doctor.visitStatus[v.status]}</Chip>
                  {isLive(v) ? (
                    <button type="button" className={`${btn.secondary} min-h-12 text-lg`} disabled={busy !== null} onClick={() => visitAction(v, "cancel")}>
                      <XCircle aria-hidden="true" className="size-5" />
                      {t.doctor.cancel}
                    </button>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </div>
  );
}

function shorten(body: string) {
  const first = body.split(/[.\n]/)[0].trim();
  return (first.length > 40 ? `${first.slice(0, 38)}…` : first).replace(/^./, (c) => c.toLowerCase());
}

function Ticked({ label, on }: { label: string; on: boolean }) {
  return (
    <li className="flex items-center gap-3.5 border-t-[1.5px] border-line py-4 text-lg md:text-xl">
      <span
        aria-hidden="true"
        className={`flex size-7 shrink-0 items-center justify-center rounded-lg ${on ? "bg-leaf text-white" : "border-2 border-line-strong"}`}
      >
        {on ? <Check className="size-5" strokeWidth={3} /> : null}
      </span>
      <span>
        <span className="sr-only">{on ? "✓ " : "✗ "}</span>
        {label}
      </span>
    </li>
  );
}

function UpcomingCard({ v, timeZone, busy, onChange, onCancel }: {
  v: Visit;
  timeZone: string;
  busy: string | null;
  onChange: () => void;
  onCancel: () => void;
}) {
  const t = useT();
  const lang = useLanguage();
  // Re-check once a minute so Join opens on time without a reload.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(id);
  }, []);
  const opensAt = new Date(v.starts_at).getTime() - JOIN_EARLY_MS;
  const canJoin = v.status === "confirmed" && now >= opensAt && now < new Date(v.ends_at).getTime();
  const [joined, setJoined] = useState(false);

  return (
    <Card delay={1}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Chip tone={STATUS_TONE[v.status]}>{t.doctor.visitStatus[v.status]}</Chip>
        <Chip icon={Video}>{t.v3.home.videoCall}</Chip>
      </div>
      <p className="font-display text-[1.667rem] leading-tight font-semibold md:text-[1.889rem]">
        {fmtDate(new Intl.DateTimeFormat("en-CA", { timeZone }).format(new Date(v.starts_at)), lang, "dayShort")},{" "}
        {fmtTimeIn(v.starts_at, lang, timeZone)}
      </p>
      <p className="text-xl md:text-[1.222rem]">{t.doctor.with(v.display_name, v.specialty)}</p>
      <div className="mt-2 flex flex-wrap gap-4">
        <button type="button" disabled={!canJoin} onClick={() => setJoined(true)} className={btn.primary}>
          <Video aria-hidden="true" className="size-6" />
          {t.v3.doctor.joinCall}
        </button>
        <button type="button" disabled={busy !== null} onClick={onChange} className={btn.secondary}>
          {t.v3.doctor.changeTime}
        </button>
      </div>
      {!canJoin && v.status === "confirmed" ? (
        <p className="text-base text-ink-muted">{t.v3.doctor.joinOpens(fmtTimeIn(new Date(opensAt).toISOString(), lang, timeZone))}</p>
      ) : null}
      {joined ? <Notice kind="info">{t.v3.doctor.joinHint}</Notice> : null}
      <button type="button" disabled={busy !== null} onClick={onCancel} className={`${btn.quiet} self-start`}>
        <XCircle aria-hidden="true" className="size-5" />
        {t.doctor.cancel}
      </button>
    </Card>
  );
}

function BookingFlow(p: {
  timeZone: string;
  slots: Slot[];
  slotId: string | null;
  onSlot: (id: string) => void;
  notes: Note[];
  noteIds: Set<string>;
  setNoteIds: (n: Set<string>) => void;
  toggles: { label: string; checked: boolean; set: (v: boolean) => void }[];
  onToggle: () => void;
  preview: Preview | null;
  busy: string | null;
  onPreview: () => void;
  onBook: () => void;
}) {
  const t = useT();
  const lang = useLanguage();
  return (
    <>
      <Card delay={1}>
        <CardTitle>{t.v3.doctor.bookTitle}</CardTitle>
        <fieldset>
          <legend className="text-xl font-bold">{t.doctor.slotsTitle}</legend>
          <p className="mb-3 text-base text-ink-muted">{t.doctor.timesIn(p.timeZone.replace(/_/g, " "))}</p>
          {p.slots.length === 0 ? (
            <p className="text-lg text-ink-muted">{t.doctor.slotsEmpty}</p>
          ) : (
            <ul className="grid max-h-[28rem] gap-3 overflow-y-auto pr-1 sm:grid-cols-2">
              {p.slots.map((s) => (
                <li key={s.id}>
                  <label
                    className={`flex min-h-touch cursor-pointer items-start gap-3 rounded-2xl border-[1.5px] px-4 py-3 has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-accent ${
                      p.slotId === s.id ? "border-accent bg-accent-soft" : "border-line bg-surface"
                    }`}
                  >
                    <input
                      type="radio"
                      name="slot"
                      value={s.id}
                      checked={p.slotId === s.id}
                      onChange={() => p.onSlot(s.id)}
                      className="mt-1 size-6 shrink-0 accent-(--color-accent)"
                    />
                    <span>
                      <span className="block text-lg font-bold">{fmtDateTime(s.starts_at, lang, p.timeZone)}</span>
                      <span className="block text-base text-ink-muted">{t.doctor.with(s.display_name, s.specialty)}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
      </Card>

      <Card delay={2}>
        <fieldset className="flex flex-col gap-1">
          <legend className="mb-1 text-xl font-bold">{t.v3.doctor.whatSee}</legend>
          <p className="mb-2 text-lg text-ink-muted">{t.v3.doctor.whatSeeHint}</p>
          {p.toggles.map((o) => (
            <label key={o.label} className="flex min-h-touch cursor-pointer items-center gap-3.5 border-t-[1.5px] border-line py-2 text-lg md:text-xl">
              <input
                type="checkbox"
                checked={o.checked}
                onChange={(e) => {
                  o.set(e.target.checked);
                  p.onToggle();
                }}
                className="size-7 accent-(--color-leaf)"
              />
              {o.label}
            </label>
          ))}
          {p.notes.length === 0 ? (
            <p className="border-t-[1.5px] border-line pt-3 text-base text-ink-muted">{t.doctor.noNotes}</p>
          ) : (
            <ul className="max-h-80 overflow-y-auto">
              {p.notes.map((n) => (
                <li key={n.id}>
                  <label className="flex min-h-touch cursor-pointer items-start gap-3.5 border-t-[1.5px] border-line py-3 text-lg">
                    <input
                      type="checkbox"
                      checked={p.noteIds.has(n.id)}
                      onChange={(e) => {
                        const next = new Set(p.noteIds);
                        if (e.target.checked) next.add(n.id);
                        else next.delete(n.id);
                        p.setNoteIds(next);
                      }}
                      className="mt-0.5 size-7 shrink-0 accent-(--color-leaf)"
                    />
                    <span>
                      <span className="block text-base font-bold text-accent">{fmtDate(n.observed_on, lang, "dayShort")}</span>
                      <span className="line-clamp-2 block">{n.body}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
        <button type="button" onClick={p.onPreview} disabled={p.busy === "preview"} className={`${btn.secondary} self-start`}>
          {p.busy === "preview" ? <Spinner label={t.common.loading} /> : (<><Eye aria-hidden="true" className="size-6" />{t.doctor.previewButton}</>)}
        </button>
      </Card>

      {p.preview ? (
        <Card aria-labelledby="preview-title" className="saved-in">
          <CardTitle id="preview-title">{t.doctor.previewTitle}</CardTitle>
          <PacketView records={p.preview.preview} />
          <button type="button" onClick={p.onBook} disabled={p.busy === "book" || !p.slotId} className={`${btn.primary} self-start`}>
            {p.busy === "book" ? <Spinner label={t.common.saving} /> : (<><CalendarClock aria-hidden="true" className="size-6" />{t.doctor.book}</>)}
          </button>
          {!p.slotId ? <p className="text-base text-ink-muted">{t.doctor.pickSlot}</p> : null}
        </Card>
      ) : null}
    </>
  );
}
