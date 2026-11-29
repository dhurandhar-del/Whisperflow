"use client";

import { useState } from "react";
import { Lock, Mic, Pencil, Plus, Search, Share2, Trash2, Users } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import type { Note } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { useRequestKey } from "@/components/use-request-key";
import { Card, LiveRegion, Notice, Spinner, btn, field } from "@/components/ui";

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
  const [editing, setEditing] = useState<{ id: string; body: string; date: string } | null>(null);
  const createKey = useRequestKey();

  const fail = (e: unknown) => {
    const code = e instanceof ApiError ? e.code : null;
    setMsg({ kind: "error", text: isUncertain(e) && code !== "network" ? t.errors.unknownOutcome : errorText(t, code) });
    return code;
  };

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
      setMsg({ kind: "success", text: t.notes.saved });
      if (activeQ) await load(activeQ);
      else setNotes((all) => [res.note, ...all].sort((a, b) => b.observed_on.localeCompare(a.observed_on)));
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

      <Card>
        <h2 className="mb-4 text-2xl font-bold">{t.notes.newTitle}</h2>
        <form onSubmit={create} className="flex flex-col gap-4">
          <div>
            <label htmlFor="note-date" className={field.label}>
              {t.notes.date}
            </label>
            <input
              id="note-date"
              type="date"
              required
              max={today}
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className={`${field.input} max-w-64`}
            />
          </div>
          <div>
            <label htmlFor="note-body" className={field.label}>
              {t.notes.text}
            </label>
            <textarea
              id="note-body"
              required
              maxLength={2000}
              rows={3}
              value={body}
              onChange={(e) => setBody(e.target.value)}
              className={field.input}
            />
          </div>
          <label className="flex min-h-touch cursor-pointer items-start gap-3">
            <input
              type="checkbox"
              checked={share}
              onChange={(e) => setShare(e.target.checked)}
              className="mt-1 size-7 shrink-0 accent-(--color-accent)"
              aria-describedby="share-hint"
            />
            <span>
              <span className="block text-lg font-semibold">{t.notes.share}</span>
              <span id="share-hint" className="block text-base text-ink-muted">
                {t.notes.shareHint}
              </span>
            </span>
          </label>
          <button type="submit" className={`${btn.primary} self-start`} disabled={busy === "create" || !body.trim()}>
            {busy === "create" ? (
              <Spinner label={t.common.saving} />
            ) : (
              <>
                <Plus aria-hidden="true" className="size-6" />
                {t.notes.add}
              </>
            )}
          </button>
        </form>
      </Card>

      {msg ? (
        <Notice kind={msg.kind} className="saved-in">
          {msg.text}
        </Notice>
      ) : null}

      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          load(q.trim()).catch(fail);
        }}
        className="flex flex-wrap gap-2"
      >
        <label htmlFor="note-q" className="sr-only">
          {t.notes.search}
        </label>
        <input
          id="note-q"
          type="search"
          maxLength={100}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t.notes.search}
          className={`${field.input} min-w-0 flex-1`}
        />
        <button type="submit" className={btn.secondary}>
          <Search aria-hidden="true" className="size-5" />
          {t.notes.searchButton}
        </button>
        {activeQ ? (
          <button
            type="button"
            className={btn.quiet}
            onClick={() => {
              setQ("");
              load("").catch(fail);
            }}
          >
            {t.notes.clearSearch}
          </button>
        ) : null}
      </form>

      {notes.length === 0 ? (
        <p className="rounded-2xl border-2 border-dashed border-line px-5 py-8 text-center text-lg text-ink-muted">
          {activeQ ? t.notes.emptySearch : t.notes.empty}
        </p>
      ) : (
        <ul className="flex flex-col gap-4">
          {notes.map((n) => {
            const d = fmtDate(n.observed_on, lang);
            const isEditing = editing?.id === n.id;
            return (
              <li key={n.id} className="rounded-2xl border-2 border-line bg-surface-muted px-5 py-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-lg font-bold">{d}</p>
                  <div className="flex flex-wrap gap-2 text-base">
                    {n.shared_with_family ? (
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-3 py-1 font-semibold text-accent">
                        <Users aria-hidden="true" className="size-4" />
                        {t.notes.sharedBadge}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-surface px-3 py-1 font-semibold text-ink-muted">
                        <Lock aria-hidden="true" className="size-4" />
                        {t.notes.privateBadge}
                      </span>
                    )}
                    {n.source === "voice" ? (
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-surface px-3 py-1 font-semibold text-ink-muted">
                        <Mic aria-hidden="true" className="size-4" />
                        {t.notes.voiceBadge}
                      </span>
                    ) : null}
                  </div>
                </div>
                {isEditing ? (
                  <form
                    className="mt-3 flex flex-col gap-3"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void update(n, { body: editing.body.trim(), observed_on: editing.date }, t.notes.updated);
                    }}
                  >
                    <label htmlFor={`edit-date-${n.id}`} className={field.label}>
                      {t.notes.date}
                    </label>
                    <input
                      id={`edit-date-${n.id}`}
                      type="date"
                      max={today}
                      required
                      value={editing.date}
                      onChange={(e) => setEditing({ ...editing, date: e.target.value })}
                      className={`${field.input} max-w-64`}
                    />
                    <label htmlFor={`edit-body-${n.id}`} className={field.label}>
                      {t.notes.text}
                    </label>
                    <textarea
                      id={`edit-body-${n.id}`}
                      rows={3}
                      required
                      maxLength={2000}
                      value={editing.body}
                      onChange={(e) => setEditing({ ...editing, body: e.target.value })}
                      className={field.input}
                    />
                    <div className="flex flex-wrap gap-2">
                      <button type="submit" className={btn.primary} disabled={busy === n.id || !editing.body.trim()}>
                        {busy === n.id ? <Spinner label={t.common.saving} /> : t.common.save}
                      </button>
                      <button type="button" className={btn.secondary} onClick={() => setEditing(null)}>
                        {t.common.cancel}
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <p className="mt-2 text-lg whitespace-pre-wrap">{n.body}</p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <button
                        type="button"
                        className={btn.secondary}
                        disabled={busy === n.id}
                        aria-label={t.notes.editLabel(d)}
                        onClick={() => setEditing({ id: n.id, body: n.body, date: n.observed_on })}
                      >
                        <Pencil aria-hidden="true" className="size-5" />
                        {t.common.edit}
                      </button>
                      <button
                        type="button"
                        className={btn.secondary}
                        disabled={busy === n.id}
                        onClick={() =>
                          update(n, { shared_with_family: !n.shared_with_family }, n.shared_with_family ? t.notes.unshare : t.notes.sharedBadge)
                        }
                      >
                        <Share2 aria-hidden="true" className="size-5" />
                        {n.shared_with_family ? t.notes.unshare : t.notes.shareNow}
                      </button>
                      <button
                        type="button"
                        className={btn.secondary}
                        disabled={busy === n.id}
                        aria-label={t.notes.deleteLabel(d)}
                        onClick={() => remove(n)}
                      >
                        <Trash2 aria-hidden="true" className="size-5" />
                        {t.common.delete}
                      </button>
                    </div>
                  </>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
