"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { BookOpen, Check, ChevronRight, HeartPulse, Mic, NotebookPen, Send, Undo2, Volume2, X } from "lucide-react";
import { api, ApiError, isUncertain, newKey } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { fmtClock, fmtDate } from "@/lib/format";
import type { CallProposal, ConfirmResult, DoseProposal, NoteProposal, VitalProposal, VoiceChoice, VoiceTurn } from "@/lib/types";
import { RelayStatus } from "@/components/help/relay-status";
import { LogoMark } from "@/components/brand";
import { useLanguage, useT } from "@/components/i18n-provider";
import { readingLabel } from "@/components/vitals/vitals-client";
import { DoseStatusBadge } from "@/components/dose-status";
import { Chip, LiveRegion, Notice, Spinner, btn, field } from "@/components/ui";

const MAX_RECORDING_MS = 30_000;
const MIME_CANDIDATES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];

type TurnBody = { text?: string; choice_occurrence_id?: string; dose_action?: "taken" | "skipped" };

type ProposalState = "pending" | "confirming" | "committed" | "canceled" | "stale" | "failed";

type Entry = {
  id: number;
  asked: string | null; // what the patient typed (audio shows the transcript instead)
  turn: VoiceTurn | null; // null while processing
  error: string | null;
  replay: TurnBody | null; // how to ask again (stale proposal)
  proposalState?: ProposalState;
  proposalError?: string | null;
  committed?: ConfirmResult;
  undo?: "idle" | "busy" | "done" | "failed";
  undoError?: string | null;
  audio?: { url: string | null; failed: boolean };
};

const noop = () => () => {};
const micSupported = () =>
  typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";

let seq = 0;

/**
 * Ask MediMantra. The controls sit at the top and the newest reply directly
 * under them, so nothing covers the answer on a small phone. Push-to-talk (tap to start, tap to stop, 30 s cap) with a
 * text box that always works. Text arrives first; speech is fetched
 * separately and can fail without losing the answer. Any write is a
 * proposal: the patient confirms the exact medicine and time (or note and
 * date), and success is shown only from the committed result.
 */
export function VoiceClient({ autoListen = false, compact = false, onCommitted }: {
  /** Start the microphone as soon as this mounts (the pop-up opened from "Tap to speak"). */
  autoListen?: boolean;
  /** Smaller microphone, for the pop-up. */
  compact?: boolean;
  /** Called after a confirmed save or undo, so the screen underneath can refresh. */
  onCommitted?: () => void;
} = {}) {
  const t = useT();
  const lang = useLanguage();
  const hasMic = useSyncExternalStore(noop, micSupported, () => true);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [phase, setPhase] = useState<"idle" | "listening" | "processing">("idle");
  const [seconds, setSeconds] = useState(0);
  const [text, setText] = useState("");
  const [micError, setMicError] = useState<string | null>(null);
  const [announce, setAnnounce] = useState<string | null>(null);

  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const stopTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const player = useRef<HTMLAudioElement | null>(null);
  const confirmKeys = useRef(new Map<string, string>());
  const urls = useRef<string[]>([]);
  const discard = useRef(false);
  const listRef = useRef<HTMLOListElement>(null);

  useEffect(() => {
    if (phase !== "listening") return;
    const id = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [phase]);

  useEffect(
    () => () => {
      recorder.current?.stream.getTracks().forEach((tr) => tr.stop());
      if (stopTimer.current) clearTimeout(stopTimer.current);
      player.current?.pause();
      urls.current.forEach((u) => URL.revokeObjectURL(u));
    },
    [],
  );

  const patch = (id: number, p: Partial<Entry> | ((e: Entry) => Partial<Entry>)) =>
    setEntries((all) => all.map((e) => (e.id === id ? { ...e, ...(typeof p === "function" ? p(e) : p) } : e)));

  function play(url: string) {
    const audio = (player.current ??= new Audio());
    audio.pause();
    audio.src = url;
    audio.play().catch(() => null);
  }

  /** Fetch the spoken reply separately; the text is already on screen. */
  async function speak(entryId: number, speechUrl: string) {
    try {
      const res = await fetch(speechUrl, { credentials: "same-origin", cache: "no-store" });
      const blob = res.ok ? await res.blob() : null;
      if (!blob || blob.size === 0) throw new Error("no audio");
      const url = URL.createObjectURL(blob);
      urls.current.push(url);
      patch(entryId, { audio: { url, failed: false } });
      play(url);
    } catch {
      patch(entryId, { audio: { url: null, failed: true } });
    }
  }

  async function ask(body: TurnBody | FormData, asked: string | null, replay: TurnBody | null) {
    const id = ++seq;
    setEntries((all) => [...all, { id, asked, turn: null, error: null, replay }]);
    setPhase("processing");
    setAnnounce(t.voice.processing);
    try {
      const turn =
        body instanceof FormData
          ? await api<VoiceTurn>("/v2/voice/turns", { form: body })
          : await api<VoiceTurn>("/v2/voice/turns", { json: { ...body, locale: lang } });
      patch(id, {
        turn,
        replay: replay ?? (turn.transcript ? { text: turn.transcript } : null),
        proposalState: turn.proposal ? "pending" : undefined,
      });
      setAnnounce(turn.display_text);
      void speak(id, turn.speech_url);
    } catch (e) {
      const msg = errorText(t, e instanceof ApiError ? e.code : null);
      patch(id, { error: msg });
      setAnnounce(msg);
    } finally {
      setPhase("idle");
    }
  }

  async function confirm(entry: Entry, proposal: DoseProposal | NoteProposal | VitalProposal | CallProposal) {
    const key = confirmKeys.current.get(proposal.id) ?? newKey();
    confirmKeys.current.set(proposal.id, key);
    patch(entry.id, { proposalState: "confirming", proposalError: null });
    try {
      const result = await api<ConfirmResult>(`/v2/voice/proposals/${proposal.id}/confirm`, { method: "POST", key });
      patch(entry.id, { proposalState: "committed", committed: result, undo: "idle" });
      onCommitted?.();
      setAnnounce(result.display_text);
      void speak(entry.id, result.speech_url);
    } catch (e) {
      if (isUncertain(e)) {
        // Outcome unknown: keep the same key so a retry cannot write twice.
        patch(entry.id, {
          proposalState: "pending",
          proposalError: e instanceof ApiError && e.code === "network" ? t.errors.network : t.errors.unknownOutcome,
        });
        return;
      }
      confirmKeys.current.delete(proposal.id);
      const code = e instanceof ApiError ? e.code : null;
      const msg = errorText(t, code);
      patch(entry.id, { proposalState: code === "proposal_stale" ? "stale" : "failed", proposalError: msg });
      setAnnounce(msg);
      // The list changed under the proposal: ask the same question again so
      // the new answer reflects the current records.
      if (code === "proposal_stale" && entry.replay) void ask(entry.replay, entry.replay.text ?? null, entry.replay);
    }
  }

  async function undo(entry: Entry) {
    if (entry.committed?.result !== "dose_recorded") return;
    const { occurrence_id, expected_revision } = entry.committed.undo;
    patch(entry.id, { undo: "busy", undoError: null });
    try {
      await api(`/v2/doses/${occurrence_id}/events`, {
        json: { kind: "undo", expected_revision },
        key: `dose-${occurrence_id}-undo-${expected_revision}`,
      });
      patch(entry.id, { undo: "done" });
      onCommitted?.();
      setAnnounce(t.voice.undoDone);
    } catch (e) {
      const msg = isUncertain(e) ? t.errors.unknownOutcome : errorText(t, e instanceof ApiError ? e.code : null);
      patch(entry.id, { undo: "failed", undoError: msg });
    }
  }

  async function startListening() {
    setMicError(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setMicError(t.voice.micDenied);
      return;
    }
    // Unlock audio playback inside the tap (iOS blocks later autoplay otherwise).
    player.current ??= new Audio();
    const mimeType = MIME_CANDIDATES.find((m) => MediaRecorder.isTypeSupported(m));
    const rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    chunks.current = [];
    rec.ondataavailable = (e) => {
      if (e.data.size > 0) chunks.current.push(e.data);
    };
    rec.onstop = () => {
      stream.getTracks().forEach((tr) => tr.stop());
      if (discard.current) {
        discard.current = false;
        setPhase("idle");
        return;
      }
      const blob = new Blob(chunks.current, { type: rec.mimeType || "audio/webm" });
      if (blob.size < 1000) {
        setPhase("idle");
        setMicError(t.voice.tooShort);
        return;
      }
      const form = new FormData();
      const type = blob.type.split(";")[0];
      const ext = type.includes("mp4") ? "mp4" : type.includes("ogg") ? "ogg" : "webm";
      form.append("audio", new File([blob], `speech.${ext}`, { type }));
      form.append("locale", lang);
      void ask(form, null, null);
    };
    recorder.current = rec;
    rec.start();
    setSeconds(0);
    setPhase("listening");
    setAnnounce(t.voice.listening(0));
    stopTimer.current = setTimeout(stopListening, MAX_RECORDING_MS);
  }

  function stopListening() {
    if (stopTimer.current) clearTimeout(stopTimer.current);
    if (recorder.current?.state === "recording") {
      setPhase("processing");
      recorder.current.stop();
    }
  }

  /** Cancel while listening: stop the microphone and send nothing. */
  function cancelListening() {
    if (stopTimer.current) clearTimeout(stopTimer.current);
    if (recorder.current?.state === "recording") {
      discard.current = true;
      recorder.current.stop();
    }
    setPhase("idle");
  }

  // In the pop-up, bring the newest reply into view as it arrives.
  const newest = entries.length ? `${entries[entries.length - 1].id}-${entries[entries.length - 1].turn ? 1 : 0}` : "";
  useEffect(() => {
    if (compact && newest) listRef.current?.firstElementChild?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [compact, newest]);

  // Opened from "Tap to speak": listen straight away.
  const autoStarted = useRef(false);
  useEffect(() => {
    if (!autoListen || autoStarted.current || !micSupported()) return;
    autoStarted.current = true;
    void startListening();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoListen]);

  function submitText(e: React.FormEvent) {
    e.preventDefault();
    const q = text.trim();
    if (!q || phase !== "idle") return;
    setText("");
    void ask({ text: q }, q, { text: q });
  }

  const listening = phase === "listening";
  const processing = phase === "processing";

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={announce} />

      <section className={`flex flex-col items-center text-center ${compact ? "gap-4" : "gap-6 py-2 md:gap-7"}`}>
        {hasMic ? (
          <>
            <div className={`relative flex items-center justify-center ${compact ? "size-40" : "size-52 md:size-64"}`}>
              <svg aria-hidden="true" viewBox="0 0 260 260" className={`absolute inset-0 size-full ${listening ? "spin" : ""}`} style={{ animationDuration: "6s" }}>
                <circle cx="130" cy="130" r="124" fill="none" stroke="var(--color-line-strong)" strokeWidth="2" strokeDasharray="6 10" />
              </svg>
              <button
                type="button"
                onClick={listening ? stopListening : startListening}
                disabled={processing}
                aria-pressed={listening}
                className={`leaf-gradient relative flex items-center justify-center gap-2 rounded-full text-leaf-ink shadow-[var(--shadow-leaf)] disabled:opacity-70 ${compact ? "size-28" : "size-36 md:size-[170px]"} ${listening ? "mm-pulse" : ""}`}
              >
                {listening ? (
                  [28, 56, 80, 56, 28].map((h, i) => (
                    <span key={i} aria-hidden="true" className="mm-wave block w-2.5 rounded-md bg-white" style={{ height: h * 0.8, animationDelay: `${i * 0.12}s` }} />
                  ))
                ) : processing ? (
                  <span className="spin inline-block size-14 rounded-full border-4 border-white border-t-transparent" aria-hidden="true" />
                ) : (
                  <Mic aria-hidden="true" className="size-16" strokeWidth={2} />
                )}
                <span className="sr-only">{listening ? t.voice.tapWhenDone : t.voice.tapToSpeak}</span>
              </button>
            </div>
            <div aria-hidden="true">
              <p className={`font-display font-semibold ${compact ? "text-2xl md:text-3xl" : "text-3xl md:text-4xl"}`}>
                {listening ? t.v3.voice.listening : processing ? t.voice.processing : t.v3.voice.tap}
              </p>
              <p className="mt-2 text-xl text-ink-muted md:text-[1.222rem]">
                {listening ? `${t.v3.voice.speakHint} · ${seconds}s` : t.v3.voice.speakHint}
              </p>
            </div>
            {listening ? (
              <div className="flex flex-wrap justify-center gap-4">
                <button type="button" onClick={stopListening} className={btn.primary}>
                  <Check aria-hidden="true" className="size-6" strokeWidth={3} />
                  {t.common.done}
                </button>
                <button type="button" onClick={cancelListening} className={btn.secondary}>
                  {t.common.cancel}
                </button>
              </div>
            ) : null}
          </>
        ) : (
          <Notice kind="info">{t.voice.micUnavailable}</Notice>
        )}
        {micError ? <Notice kind="error">{micError}</Notice> : null}
        <form onSubmit={submitText} className="flex w-full max-w-2xl flex-col gap-2 text-left">
          <label htmlFor="voice-text" className="text-lg font-bold">
            {t.voice.typeLabel}
          </label>
          <div className="flex gap-3">
            <input
              id="voice-text"
              value={text}
              maxLength={500}
              onChange={(e) => setText(e.target.value)}
              placeholder={t.voice.typePlaceholder}
              className={field.input}
              autoComplete="off"
            />
            <button type="submit" className={`${btn.primary} shrink-0 px-5`} disabled={phase !== "idle" || !text.trim()}>
              <Send aria-hidden="true" className="size-6" />
              <span className="sr-only sm:not-sr-only">{t.voice.send}</span>
            </button>
          </div>
        </form>
      </section>

      {entries.length === 0 ? (
        <div className="mx-auto flex max-w-2xl flex-col items-center gap-3 text-center">
          <p className="text-lg font-bold">{t.voice.examplesTitle}</p>
          <ul className="flex flex-wrap justify-center gap-2.5">
            {t.v3.home.askExamples.map((ex) => (
              <li key={ex}>
                <Chip>{ex}</Chip>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <ol ref={listRef} className="mx-auto flex w-full max-w-3xl scroll-mt-4 flex-col gap-6">
        {[...entries].reverse().map((entry) => (
          <li key={entry.id} className="flex flex-col gap-3">
            {entry.asked || entry.turn?.transcript ? (
              <p className="ml-10 max-w-[80%] self-end rounded-[24px_24px_6px_24px] border-[1.5px] border-line bg-surface px-6 py-4 text-xl md:text-[1.222rem]">
                <span className="sr-only">{t.voice.youSaid}: </span>
                {entry.turn?.transcript || entry.asked}
              </p>
            ) : null}
            {entry.turn ? (
              <TurnView
                entry={entry}
                onReplay={(url) => play(url)}
                onConfirm={(p) => confirm(entry, p)}
                onCancel={() => patch(entry.id, { proposalState: "canceled" })}
                onChoice={(c) => {
                  const body = { choice_occurrence_id: c.occurrence_id, dose_action: c.dose_action };
                  void ask(body, null, body);
                }}
                onUndo={() => undo(entry)}
                onAsk={(text) => void ask({ text }, text, { text })}
                busy={phase !== "idle"}
              />
            ) : entry.error ? (
              <Notice kind="error">{entry.error}</Notice>
            ) : (
              <p className="mr-8 self-start rounded-[24px_24px_24px_6px] bg-accent-soft px-6 py-4 text-xl text-ink-muted">
                <Spinner label={t.voice.processing} />
              </p>
            )}
          </li>
        ))}
      </ol>

    </div>
  );
}

function TurnView({
  entry,
  onReplay,
  onConfirm,
  onCancel,
  onChoice,
  onUndo,
  onAsk,
  busy,
}: {
  entry: Entry;
  onReplay: (url: string) => void;
  onConfirm: (p: DoseProposal | NoteProposal | VitalProposal | CallProposal) => void;
  onCancel: () => void;
  onChoice: (c: VoiceChoice) => void;
  onUndo: () => void;
  /** Ask again with this text (e.g. after picking whom to call). */
  onAsk: (text: string) => void;
  busy: boolean;
}) {
  const t = useT();
  const lang = useLanguage();
  const turn = entry.turn!;
  const p = turn.proposal;
  const state = entry.proposalState;

  return (
    <div className="flex items-end gap-3.5">
    <span className="hidden shrink-0 sm:block"><LogoMark size={44} /></span>
    <div className="flex min-w-0 flex-1 flex-col gap-3 rounded-[24px_24px_24px_6px] bg-accent-soft px-6 py-5 md:px-7 md:py-6">
      {p ? null : <p className="text-xl leading-relaxed">{turn.display_text}</p>}

      {entry.audio?.url ? (
        <button type="button" onClick={() => onReplay(entry.audio!.url!)} className={`${btn.quiet} self-start`}>
          <Volume2 aria-hidden="true" className="size-6" />
          {t.v3.voice.hearAgain}
        </button>
      ) : entry.audio?.failed ? (
        <p className="text-base text-ink-muted">{t.voice.audioFailed}</p>
      ) : null}

      {turn.items?.length ? (
        <ul className="flex flex-col gap-2">
          {turn.items.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-surface px-4 py-2">
              <span className="text-lg font-semibold">
                {o.medicine_name} · {fmtClock(o.local_time, lang)}
              </span>
              <DoseStatusBadge status={o.status} t={t} />
            </li>
          ))}
        </ul>
      ) : null}

      {p ? (
        <section aria-label={t.voice.confirmTitle} className="flex flex-col gap-1">
          <h3 className="text-lg font-normal text-accent">
            {p.action === "call_contact"
              ? t.v3.relay.shallCall(p.summary.contact_name)
              : p.action === "save_vital"
                ? t.v3.voice.shallSave
                : p.action === "save_note"
                  ? t.v3.voice.shallNote
                  : t.v3.voice.shallRecord}
          </h3>
          {p.action === "call_contact" ? (
            <p className="text-2xl leading-snug font-bold md:text-[1.556rem]">“{p.summary.issue || t.v3.relay.plainHelp}”</p>
          ) : p.action === "save_vital" ? (
            <p className="text-2xl leading-snug font-bold md:text-[1.556rem]">
              {p.summary.label}
              <br />
              <span className="text-xl font-semibold text-ink-muted">
                {t.common.today}, {p.summary.time}
              </span>
            </p>
          ) : p.action === "save_note" ? (
            <>
              <p className="mt-1 text-xl font-bold">{t.voice.confirmNote(fmtDate(p.summary.observed_on, lang))}</p>
              <blockquote className="mt-2 border-l-4 border-accent pl-3 text-lg">{p.summary.body}</blockquote>
              {p.summary.readings?.length ? (
                <p className="mt-2 text-base font-bold text-leaf">
                  {t.v3.facts.alsoVitals(p.summary.readings.map((r) => readingLabel(r, t)).join(" · "))}
                </p>
              ) : null}
              {p.summary.date_how !== "explicit" ? <p className="mt-2 text-base text-ink-muted">{t.voice.noteDateCheck}</p> : null}
            </>
          ) : (
            <p className="text-2xl leading-snug font-bold md:text-[1.556rem]">
              {(p.summary.dose_action === "taken" ? t.voice.confirmTaken : t.voice.confirmSkipped)(
                p.summary.name,
                p.summary.dose,
                p.summary.time,
              )}
            </p>
          )}

          {state === "pending" || state === "confirming" ? (
            <div className="mt-4 flex flex-wrap gap-4">
              <button type="button" className={`${btn.primary} min-h-[4.5rem] px-9 text-[1.222rem]`} disabled={state === "confirming"} onClick={() => onConfirm(p)}>
                {state === "confirming" ? (
                  <Spinner label={t.common.saving} />
                ) : (
                  <>
                    <Check aria-hidden="true" className="size-6" strokeWidth={3} />
                    {p.action === "call_contact"
                      ? t.v3.relay.yesCall(p.summary.contact_name)
                      : p.action === "dose_taken" || p.action === "dose_skipped"
                        ? t.v3.voice.yes
                        : t.v3.voice.yesSave}
                  </>
                )}
              </button>
              <button type="button" className={`${btn.secondary} min-h-[4.5rem] text-[1.222rem]`} disabled={state === "confirming"} onClick={onCancel}>
                <X aria-hidden="true" className="size-6" />
                {t.v3.voice.no}
              </button>
            </div>
          ) : null}
          {entry.proposalError ? (
            <Notice kind={state === "pending" ? "warning" : "error"} className="mt-3">
              {entry.proposalError}
            </Notice>
          ) : null}
          {state === "canceled" ? (
            <Notice kind="info" className="mt-3">
              {t.voice.canceled}
            </Notice>
          ) : null}
          {state === "committed" && entry.committed ? (
            <div className="saved-in mt-3 flex flex-col gap-3">
              {entry.committed.result === "call_started" ? (
                <RelayStatus initial={entry.committed.relay} />
              ) : (
                <Notice kind="success">{entry.committed.display_text}</Notice>
              )}
              {entry.committed.result === "call_started" ? null : entry.committed.result === "dose_recorded" ? (
                entry.undo === "done" ? (
                  <Notice kind="info">{t.voice.undoDone}</Notice>
                ) : (
                  <button type="button" onClick={onUndo} disabled={entry.undo === "busy"} className={`${btn.secondary} self-start`}>
                    {entry.undo === "busy" ? (
                      <Spinner label={t.common.saving} />
                    ) : (
                      <>
                        <Undo2 aria-hidden="true" className="size-5" />
                        {t.common.undo}
                      </>
                    )}
                  </button>
                )
              ) : entry.committed.result === "vital_saved" ? (
                <Link href="/health/vitals" className={`${btn.quiet} self-start`}>
                  <HeartPulse aria-hidden="true" className="size-5" />
                  {t.voice.goTo(t.v3.vitals.title)}
                </Link>
              ) : (
                <Link href="/notes" className={`${btn.quiet} self-start`}>
                  <NotebookPen aria-hidden="true" className="size-5" />
                  {t.voice.goTo(t.voice.places["/notes"])}
                </Link>
              )}
              {entry.undoError ? <Notice kind="error">{entry.undoError}</Notice> : null}
            </div>
          ) : null}
        </section>
      ) : null}

      {turn.contact_choices?.length ? (
        <div role="group" aria-label={t.v3.relay.whom} className="flex flex-col gap-2">
          {turn.contact_choices.map((c) => (
            <button
              key={c.id}
              type="button"
              disabled={busy}
              onClick={() => onAsk(`Call ${c.name}. ${turn.issue ?? ""}`.trim())}
              className={`${btn.secondary} justify-start`}
            >
              {c.name}
            </button>
          ))}
        </div>
      ) : null}

      {turn.choices?.length ? (
        <div role="group" aria-label={t.voice.choose} className="flex flex-col gap-2">
          {turn.choices.map((c) => (
            <button key={c.occurrence_id} type="button" disabled={busy} onClick={() => onChoice(c)} className={`${btn.secondary} justify-start`}>
              {t.voice.choice(c.name, c.time)}
            </button>
          ))}
        </div>
      ) : null}

      {turn.notes?.length ? (
        <section aria-label={t.voice.notesTitle}>
          <ul className="flex flex-col gap-2">
            {turn.notes.map((n) => (
              <li key={n.id} className="rounded-xl bg-surface px-4 py-3">
                <p className="text-base font-semibold text-ink-muted">{fmtDate(n.observed_on, lang)}</p>
                <p className="text-lg">{n.body}</p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {turn.sources?.length ? (
        <section aria-labelledby={`src-${entry.id}`}>
          <h3 id={`src-${entry.id}`} className="mb-2 flex items-center gap-2 text-lg font-bold">
            <BookOpen aria-hidden="true" className="size-5" />
            {t.voice.sourcesTitle}
          </h3>
          <ul className="flex flex-col gap-2">
            {turn.sources.map((s) => (
              <li key={s.guide_id} className="rounded-xl bg-surface px-4 py-3">
                <p className="text-lg font-bold">{s.title}</p>
                <p className="text-base text-ink-muted">{s.body}</p>
                {s.app_path ? (
                  <Link href={s.app_path} className={btn.quiet}>
                    {t.voice.goTo(t.voice.places[s.app_path] ?? s.title)}
                    <ChevronRight aria-hidden="true" className="size-5" />
                  </Link>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {turn.navigate && !turn.sources?.some((s) => s.app_path === turn.navigate) ? (
        <Link
          href={turn.navigate}
          className={turn.navigate === "/help" ? `${btn.danger} self-start` : `${btn.primary} self-start`}
        >
          {t.voice.goTo(t.voice.places[turn.navigate] ?? turn.navigate)}
          <ChevronRight aria-hidden="true" className="size-6" />
        </Link>
      ) : null}
    </div>
    </div>
  );
}
