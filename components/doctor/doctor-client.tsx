"use client";

import { useEffect, useState } from "react";
import { CalendarClock, Check, ChevronLeft, Eye, ShieldOff, Stethoscope, Video, XCircle } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { dateIn, fmtDate, fmtDateTime, fmtTimeIn } from "@/lib/format";
import type { Doctor, Note, Packet, Preview, Slot, Visit, VisitStatus } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { useRequestKey } from "@/components/use-request-key";
import { PacketView } from "@/components/packet-view";
import { Card, CardTitle, Chip, LiveRegion, Notice, Spinner, btn, field, type ChipTone } from "@/components/ui";

const STATUS_TONE: Record<VisitStatus, ChipTone> = { requested: "amber", confirmed: "leaf", canceled: "neutral", failed: "coral", declined: "coral" };
const JOIN_EARLY_MS = 10 * 60 * 1000;

const isLive = (v: Visit) => (v.status === "requested" || v.status === "confirmed") && new Date(v.ends_at) > new Date();

/**
 * The patient's doctor screen. With an upcoming visit: when and with whom,
 * Join call (opens 10 minutes before), Change time, and exactly what the
 * doctor will see. Booking: choose a doctor, pick one of their free times,
 * add an optional note, tick what to share, preview, and send the request
 * with that preview's hash. The doctor approves it from their calendar.
 */
export function DoctorClient({
  timeZone,
  doctors,
  initialVisits,
  notes,
  upcomingPacket,
}: {
  timeZone: string;
  doctors: Doctor[];
  initialVisits: Visit[];
  notes: Note[];
  upcomingPacket: Packet | null;
}) {
  const t = useT();
  const lang = useLanguage();
  const [doctorId, setDoctorId] = useState<string | null>(null);
  const [slots, setSlots] = useState<Slot[] | null>(null);
  const [requestNote, setRequestNote] = useState("");
  const [showBooking, setShowBooking] = useState(false);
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
  const doctor = doctors.find((d) => d.id === doctorId) ?? null;

  async function loadSlots(id: string) {
    const s = await api<{ slots: Slot[] }>(`/v2/visits/slots?provider_id=${encodeURIComponent(id)}`).catch(() => null);
    setSlots(s ? s.slots : []);
  }

  function chooseDoctor(id: string | null) {
    setDoctorId(id);
    setSlotId(null);
    setSlots(null);
    bookKey.reset();
    if (id) void loadSlots(id);
  }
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
      await api("/v2/visits", {
        json: { ...selection(), slot_id: slotId, preview_hash: preview.preview_hash, note: requestNote.trim() || null },
        key: bookKey.get(),
      });
      bookKey.reset();
      setMsg({ kind: "success", text: t.v3.appt.sent(doctor?.display_name ?? "") });
      setPreview(null);
      setSlotId(null);
      setRequestNote("");
      setShowBooking(false);
      chooseDoctor(null);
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
        if (doctorId) await loadSlots(doctorId);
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
      if (action !== "revoke" && doctorId) await loadSlots(doctorId);
      if (action === "change") {
        setShowBooking(true);
        chooseDoctor(v.provider_id);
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
      ) : null}

      {upcoming && !showBooking ? (
        <button type="button" onClick={() => setShowBooking(true)} className={`${btn.secondary} self-start`}>
          <CalendarClock aria-hidden="true" className="size-6" />
          {t.v3.appt.bookAnother}
        </button>
      ) : (
        <BookingFlow
          timeZone={timeZone}
          doctors={doctors}
          doctor={doctor}
          onDoctor={chooseDoctor}
          requestNote={requestNote}
          onRequestNote={setRequestNote}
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
                <div className="min-w-0 flex-1">
                  <p className="text-lg font-bold">{fmtDateTime(v.starts_at, lang, timeZone)}</p>
                  <p className="text-base text-ink-muted">{t.doctor.with(v.display_name, v.specialty)}</p>
                  {v.patient_note ? <p className="mt-1 text-base">{t.v3.appt.yourNote}: {v.patient_note}</p> : null}
                  {v.doctor_note ? <p className="mt-1 text-base font-bold">{t.v3.appt.doctorNote}: {v.doctor_note}</p> : null}
                  {v.status === "declined" && new Date(v.starts_at) > new Date() ? (
                    <p className="mt-1 text-base text-danger">{t.v3.appt.declinedHint}</p>
                  ) : null}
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
      {v.status === "requested" ? <Notice kind="info">{t.v3.appt.waiting}</Notice> : null}
      {v.patient_note ? (
        <p className="text-lg">
          <span className="font-bold">{t.v3.appt.yourNote}:</span> {v.patient_note}
        </p>
      ) : null}
      {v.doctor_note ? (
        <p className="text-lg">
          <span className="font-bold">{t.v3.appt.doctorNote}:</span> {v.doctor_note}
        </p>
      ) : null}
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
  doctors: Doctor[];
  doctor: Doctor | null;
  onDoctor: (id: string | null) => void;
  requestNote: string;
  onRequestNote: (v: string) => void;
  slots: Slot[] | null;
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
        {!p.doctor ? (
          <fieldset>
            <legend className="mb-3 text-xl font-bold">{t.v3.appt.chooseDoctor}</legend>
            <ul className="grid gap-3 sm:grid-cols-2">
              {p.doctors.map((d) => (
                <li key={d.id}>
                  <button
                    type="button"
                    disabled={d.open_slots === 0}
                    onClick={() => p.onDoctor(d.id)}
                    className="flex min-h-touch w-full items-start gap-3.5 rounded-2xl border-[1.5px] border-line bg-surface px-4 py-3.5 text-left transition hover:-translate-y-0.5 hover:border-accent hover:bg-accent-soft disabled:opacity-60"
                  >
                    <span aria-hidden="true" className="mt-0.5 flex size-11 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent">
                      <Stethoscope className="size-6" />
                    </span>
                    <span className="min-w-0">
                      <span className="block text-lg font-bold">{d.display_name}</span>
                      <span className="block text-base text-ink-muted">{d.specialty}</span>
                      <span className="mt-1 block text-base font-bold text-leaf">
                        {d.next_open ? t.v3.appt.nextFree(fmtDateTime(d.next_open, lang, p.timeZone)) : t.v3.appt.noFree}
                      </span>
                      {d.open_slots ? <span className="block text-sm text-ink-muted">{t.v3.appt.freeCount(d.open_slots)}</span> : null}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </fieldset>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-accent-soft px-4 py-3">
              <span>
                <span className="block text-lg font-bold">{p.doctor.display_name}</span>
                <span className="block text-base text-ink-muted">{p.doctor.specialty}</span>
              </span>
              <button type="button" onClick={() => p.onDoctor(null)} className={btn.quiet}>
                <ChevronLeft aria-hidden="true" className="size-5" />
                {t.v3.appt.changeDoctor}
              </button>
            </div>
            <TimePicker
              title={t.v3.appt.pickTime(p.doctor.display_name)}
              timeZone={p.timeZone}
              slots={p.slots}
              slotId={p.slotId}
              onSlot={p.onSlot}
            />
            <label htmlFor="visit-note" className="text-xl font-bold">{t.v3.appt.addNote}</label>
            <textarea
              id="visit-note"
              rows={3}
              maxLength={500}
              value={p.requestNote}
              onChange={(e) => p.onRequestNote(e.target.value)}
              placeholder={t.v3.appt.notePlaceholder}
              aria-describedby="visit-note-hint"
              className={`${field.input} py-4`}
            />
            <p id="visit-note-hint" className="-mt-2 text-base text-ink-muted">{t.v3.appt.noteHint}</p>
          </>
        )}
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
            {p.busy === "book" ? <Spinner label={t.common.saving} /> : (<><CalendarClock aria-hidden="true" className="size-6" />{t.v3.appt.request}</>)}
          </button>
          {!p.slotId ? <p className="text-base text-ink-muted">{p.doctor ? t.doctor.pickSlot : t.v3.appt.pickDoctorFirst}</p> : null}
        </Card>
      ) : null}
    </>
  );
}

/** The doctor's free times: a row of days, then that day's times. */
function TimePicker({ title, timeZone, slots, slotId, onSlot }: {
  title: string;
  timeZone: string;
  slots: Slot[] | null;
  slotId: string | null;
  onSlot: (id: string) => void;
}) {
  const t = useT();
  const lang = useLanguage();
  const byDay = new Map<string, Slot[]>();
  for (const s of slots ?? []) {
    const d = dateIn(s.starts_at, timeZone);
    byDay.set(d, [...(byDay.get(d) ?? []), s]);
  }
  const days = [...byDay.keys()];
  const [picked, setPicked] = useState<string | null>(null);
  const day = picked && byDay.has(picked) ? picked : days[0] ?? null;
  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="mb-1 text-xl font-bold">{title}</legend>
      <p className="text-base text-ink-muted">{t.doctor.timesIn(timeZone.replace(/_/g, " "))}</p>
      {slots === null ? (
        <p className="text-lg text-ink-muted">{t.v3.appt.loadingTimes}</p>
      ) : days.length === 0 ? (
        <p className="text-lg text-ink-muted">{t.v3.appt.noFree}</p>
      ) : (
        <>
          <div role="group" aria-label={title} className="flex gap-2 overflow-x-auto pb-1">
            {days.map((d) => (
              <button
                key={d}
                type="button"
                aria-pressed={d === day}
                onClick={() => setPicked(d)}
                className={`min-h-12 shrink-0 rounded-2xl border-[1.5px] px-4 text-base font-bold ${
                  d === day ? "border-accent bg-accent text-white" : "border-line bg-surface text-ink"
                }`}
              >
                {fmtDate(d, lang, "dayShort")}
              </button>
            ))}
          </div>
          <ul className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">
            {(day ? byDay.get(day) ?? [] : []).map((s) => (
              <li key={s.id}>
                <label
                  className={`flex min-h-touch cursor-pointer items-center justify-center gap-2 rounded-2xl border-[1.5px] px-3 py-2 text-center text-lg font-bold has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-accent ${
                    slotId === s.id ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface"
                  }`}
                >
                  <input type="radio" name="slot" value={s.id} checked={slotId === s.id} onChange={() => onSlot(s.id)} className="sr-only" />
                  {slotId === s.id ? <Check aria-hidden="true" className="size-5" strokeWidth={3} /> : null}
                  {fmtTimeIn(s.starts_at, lang, timeZone)} – {fmtTimeIn(s.ends_at, lang, timeZone)}
                </label>
              </li>
            ))}
          </ul>
        </>
      )}
    </fieldset>
  );
}
