"use client";

import { useState } from "react";
import Link from "next/link";
import { Keyboard, Mic, Plus, Search, Trash2, X } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import type { Note } from "@/lib/types";
import { VoiceTrigger } from "@/components/voice/voice-sheet";
import { useLanguage, useT } from "@/components/i18n-provider";
import { useRequestKey } from "@/components/use-request-key";
import { Card, Chip, LiveRegion, Notice, Spinner, Toggle, btn, field } from "@/components/ui";
import { shareChips } from "@/components/notes/share-chip";
import { FactChips } from "@/components/notes/fact-chips";

export function NotesClient({ initialNotes, today }: { initialNotes: Note[]; today: string }) {
  const t = useT();
  const lang = useLanguage();
  const [notes, setNotes] = useState(initialNotes);
  const [q, setQ] = useState("");
  const [activeQ, setActiveQ] = useState("");
  const [date, setDate] = useState(today);
  const [body, setBody] = useState("");
  const [share, setShare] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [editing, setEditing] = useState<{ id: string; body: string; date: string; share: boolean } | null>(null);
  const [composing, setComposing] = useState(false);
  const createKey = useRequestKey();

  const fail = (e: unknown) => {
    const code = e instanceof ApiError ? e.code : null;
    setMsg({ kind: "error", text: isUncertain(e) && code !== "network" ? t.errors.unknownOutcome : errorText(t, code) });
    return code;
  };

  /** The details are extracted in the background; fetch again shortly. */
  function refreshSoon() {
    setTimeout(() => void load(activeQ).catch(() => null), 4000);
  }

  async function load(query: string) {
    const res = await api<{ notes: Note[] }>(`/v2/notes${query ? `?q=${encodeURIComponent(query)}` : ""}`);
    setNotes(res.notes);
    setActiveQ(query);
  }

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!body.trim()) return;
    setBusy("create");
    setMsg(null);
    try {
      const res = await api<{ note: Note }>("/v2/notes", {
        json: { observed_on: date, body: body.trim(), shared_with_family: share },
        key: createKey.get(),
      });
      createKey.reset();
      setBody("");
      setShare(false);
      setComposing(false);
      setMsg({ kind: "success", text: t.notes.saved });
      if (activeQ) await load(activeQ);
      else setNotes((all) => [res.note, ...all].sort((a, b) => b.observed_on.localeCompare(a.observed_on)));
      refreshSoon();
    } catch (err) {
      if (!isUncertain(err)) createKey.reset();
      fail(err);
    } finally {
      setBusy(null);
    }
  }

  async function update(n: Note, patch: Partial<Pick<Note, "body" | "observed_on" | "shared_with_family">>, done: string) {
    setBusy(n.id);
    setMsg(null);
    try {
      const res = await api<{ note: Note }>(`/v2/notes/${n.id}`, {
        method: "PATCH",
        json: { expected_revision: n.revision, ...patch },
      });
      setNotes((all) => all.map((x) => (x.id === n.id ? res.note : x)));
      setEditing(null);
      refreshSoon();
      setMsg({ kind: "success", text: done });
    } catch (err) {
      if (fail(err) === "stale_revision") await load(activeQ).catch(() => null);
    } finally {
      setBusy(null);
    }
  }

  async function remove(n: Note) {
    if (!window.confirm(t.notes.confirmDelete)) return;
    setBusy(n.id);
    setMsg(null);
    try {
      await api(`/v2/notes/${n.id}?expected_revision=${n.revision}`, { method: "DELETE" });
      setNotes((all) => all.filter((x) => x.id !== n.id));
      setMsg({ kind: "success", text: t.notes.deleted });
    } catch (err) {
      if (fail(err) === "stale_revision") await load(activeQ).catch(() => null);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />

      <div className="flex flex-wrap items-center gap-4">
        <VoiceTrigger className={btn.primary}>
          <Mic aria-hidden="true" className="size-6" />
          {t.v3.notes.sayNote}
        </VoiceTrigger>
        <button type="button" aria-expanded={composing} onClick={() => setComposing((v) => !v)} className={btn.secondary}>
          {composing ? <X aria-hidden="true" className="size-6" /> : <Keyboard aria-hidden="true" className="size-6" />}
          {composing ? t.common.close : t.v3.notes.typeNote}
        </button>
        <form
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            load(q.trim()).catch(fail);
          }}
          className="flex min-w-64 flex-1 gap-2 md:max-w-md md:ml-auto"
        >
          <label htmlFor="note-q" className="sr-only">{t.notes.search}</label>
          <input
            id="note-q"
            type="search"
            maxLength={100}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t.notes.search}
            className={`${field.input} min-h-14 min-w-0 flex-1 rounded-full text-lg`}
          />
          <button type="submit" aria-label={t.notes.searchButton} className="inline-flex size-14 shrink-0 items-center justify-center rounded-full border-[1.5px] border-line-strong bg-surface text-accent">
            <Search aria-hidden="true" className="size-6" />
          </button>
        </form>
      </div>
      {activeQ ? (
        <button
          type="button"
          className={`${btn.quiet} self-start`}
          onClick={() => {
            setQ("");
            load("").catch(fail);
          }}
        >
          {t.notes.clearSearch}
        </button>
      ) : null}

      {composing ? (
        <Card as="div" className="saved-in">
          <h2 className="text-2xl font-semibold">{t.notes.newTitle}</h2>
          <form onSubmit={create} className="flex flex-col gap-4">
            <div className="max-w-xs">
              <label htmlFor="note-date" className={field.label}>{t.notes.date}</label>
              <input id="note-date" type="date" required max={today} value={date} onChange={(e) => setDate(e.target.value)} className={field.input} />
            </div>
            <div>
              <label htmlFor="note-body" className={field.label}>{t.notes.text}</label>
              <textarea id="note-body" required maxLength={2000} rows={3} value={body} onChange={(e) => setBody(e.target.value)} className={`${field.input} py-4`} />
            </div>
            <div className="flex items-center justify-between gap-4 rounded-2xl bg-surface-muted px-5 py-2">
              <span>
                <span className="block text-lg font-bold">{t.notes.share}</span>
                <span className="block text-base text-ink-muted">{t.notes.shareHint}</span>
              </span>
              <Toggle label={t.notes.share} checked={share} onChange={setShare} />
            </div>
            <button type="submit" className={`${btn.primary} self-start`} disabled={busy === "create" || !body.trim()}>
              {busy === "create" ? <Spinner label={t.common.saving} /> : (<><Plus aria-hidden="true" className="size-6" />{t.notes.add}</>)}
            </button>
          </form>
        </Card>
      ) : null}

      {msg ? <Notice kind={msg.kind} className="saved-in">{msg.text}</Notice> : null}

      {notes.length === 0 ? (
        <Card as="div">
          <p className="text-center text-lg text-ink-muted">{activeQ ? t.notes.emptySearch : t.notes.empty}</p>
        </Card>
      ) : (
        <ul className="grid gap-6 md:grid-cols-2">
          {notes.map((n, i) => {
            const d = fmtDate(n.observed_on, lang, "dayShort");
            const isEditing = editing?.id === n.id;
            return (
              <Card as="li" key={n.id} delay={Math.min(i, 6)}>
                <div className="flex items-center justify-between gap-3">
                  <Chip tone="rose">{d}</Chip>
                  {isEditing ? null : (
                    <button
                      type="button"
                      className="inline-flex min-h-11 items-center px-1 text-base font-bold text-accent hover:underline"
                      disabled={busy === n.id}
                      aria-label={t.notes.editLabel(d)}
                      onClick={() => setEditing({ id: n.id, body: n.body, date: n.observed_on, share: n.shared_with_family })}
                    >
                      {t.common.edit}
                    </button>
                  )}
                </div>
                {isEditing ? (
                  <form
                    className="flex flex-col gap-3"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void update(
                        n,
                        { body: editing.body.trim(), observed_on: editing.date, shared_with_family: editing.share },
                        t.notes.updated,
                      );
                    }}
                  >
                    <label htmlFor={`edit-date-${n.id}`} className={field.label}>{t.notes.date}</label>
                    <input id={`edit-date-${n.id}`} type="date" max={today} required value={editing.date} onChange={(e) => setEditing({ ...editing, date: e.target.value })} className={`${field.input} max-w-xs`} />
                    <label htmlFor={`edit-body-${n.id}`} className={field.label}>{t.notes.text}</label>
                    <textarea id={`edit-body-${n.id}`} rows={3} required maxLength={2000} value={editing.body} onChange={(e) => setEditing({ ...editing, body: e.target.value })} className={`${field.input} py-4`} />
                    <div className="flex items-center justify-between gap-4">
                      <span className="text-lg font-bold">{t.notes.share}</span>
                      <Toggle label={t.notes.share} checked={editing.share} onChange={(v) => setEditing({ ...editing, share: v })} />
                    </div>
                    <div className="flex flex-wrap gap-3">
                      <button type="submit" className={btn.primary} disabled={busy === n.id || !editing.body.trim()}>
                        {busy === n.id ? <Spinner label={t.common.saving} /> : t.common.save}
                      </button>
                      <button type="button" className={btn.secondary} onClick={() => setEditing(null)}>
                        {t.common.cancel}
                      </button>
                      <button type="button" className={btn.help} disabled={busy === n.id} aria-label={t.notes.deleteLabel(d)} onClick={() => remove(n)}>
                        <Trash2 aria-hidden="true" className="size-5" />
                        {t.common.delete}
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <p className="text-xl leading-snug whitespace-pre-wrap md:text-[1.222rem]">{n.body}</p>
                    <FactChips note={n} t={t} />
                    <div className="flex flex-wrap gap-2">
                      {shareChips(n, t).map((c) => (
                        <Chip key={c}>{c}</Chip>
                      ))}
                      {n.source === "voice" ? <Chip icon={Mic}>{t.notes.voiceBadge}</Chip> : null}
                    </div>
                  </>
                )}
              </Card>
            );
          })}
        </ul>
      )}
    </div>
  );
}
