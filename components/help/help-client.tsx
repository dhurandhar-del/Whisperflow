"use client";

import { useEffect, useState } from "react";
import { Phone, PhoneCall, PhoneOff, Trash2, UserPlus, XOctagon } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { LOCALES } from "@/lib/format";
import type { HelpAttempt, HelpContact, HelpState } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { useRequestKey } from "@/components/use-request-key";
import { Card, Notice, SimulatedBadge, btn, field } from "@/components/ui";

const ACTIVE: HelpState[] = ["scheduled", "dispatching"];

/**
 * Urgent help. A direct native call link is always on screen and does not
 * depend on the API, speech or the network. Automatic contact identifies the
 * recipient (aloud and in text), counts down to the cancel deadline with a
 * big Cancel, then shows only the state the API reports: "unknown" is "Not
 * confirmed", never success. No decorative motion on this screen.
 */
export function HelpClient({ initialContacts, simulated }: { initialContacts: HelpContact[]; simulated: boolean }) {
  const t = useT();
  const lang = useLanguage();
  const [contacts, setContacts] = useState(initialContacts);
  const [attempt, setAttempt] = useState<HelpAttempt | null>(null);
  const [now, setNow] = useState(0);
  const [msg, setMsg] = useState<{ kind: "success" | "error" | "info"; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const startKey = useRequestKey();

  const auto = contacts.find((c) => c.auto_contact && c.verified) ?? null;
  const primary = auto ?? contacts[0] ?? null;
  const active = attempt !== null && ACTIVE.includes(attempt.state);

  // Countdown clock and status polling while an attempt is in flight.
  useEffect(() => {
    if (!attempt || !ACTIVE.includes(attempt.state)) return;
    const tick = setInterval(() => setNow(Date.now()), 250);
    const poll = setInterval(async () => {
      try {
        const r = await api<{ attempt: HelpAttempt }>(`/v2/help/attempts/${attempt.id}`);
        setAttempt((cur) => (cur && cur.id === r.attempt.id ? { ...r.attempt, recipient: r.attempt.recipient ?? cur.recipient } : cur));
      } catch {
        // Keep showing the last known state; the call link stays available.
      }
    }, 2000);
    return () => {
      clearInterval(tick);
      clearInterval(poll);
    };
  }, [attempt]);

  function readAloud(name: string) {
    try {
      if (!("speechSynthesis" in window)) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(t.help.readAloud(name));
      u.lang = LOCALES[lang];
      window.speechSynthesis.speak(u);
    } catch {
      // The same text is on screen.
    }
  }

  async function start() {
    setBusy("start");
    setMsg(null);
    try {
      const r = await api<{ attempt: HelpAttempt; native_call: { phone: string } }>("/v2/help/attempts", { method: "POST", key: startKey.get() });
      startKey.reset();
      setNow(Date.now());
      setAttempt(r.attempt);
      if (r.attempt.recipient) readAloud(r.attempt.recipient.name);
    } catch (e) {
      if (!isUncertain(e)) startKey.reset();
      setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
    } finally {
      setBusy(null);
    }
  }

  async function cancel() {
    if (!attempt) return;
    setBusy("cancel");
    try {
      const r = await api<{ attempt: HelpAttempt }>(`/v2/help/attempts/${attempt.id}/cancel`, { method: "POST" });
      setAttempt({ ...r.attempt, recipient: attempt.recipient });
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    } catch (e) {
      const err = e instanceof ApiError ? e : null;
      setMsg({ kind: "error", text: errorText(t, err?.code) });
      const cur = err?.detail?.attempt as HelpAttempt | undefined;
      if (cur) setAttempt({ ...cur, recipient: attempt.recipient });
    } finally {
      setBusy(null);
    }
  }

  async function addContact(form: HTMLFormElement) {
    const data = new FormData(form);
    setBusy("add");
    setMsg(null);
    try {
      const r = await api<{ contact: HelpContact }>("/v2/help/contacts", {
        json: { name: String(data.get("name")).trim(), phone: String(data.get("phone")).trim(), auto_contact: data.get("auto") === "on" },
      });
      setContacts((all) => [...all.map((c) => (r.contact.auto_contact ? { ...c, auto_contact: false } : c)), r.contact]);
      form.reset();
      setMsg({ kind: "success", text: t.help.added });
    } catch (e) {
      setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
    } finally {
      setBusy(null);
    }
  }

  async function removeContact(c: HelpContact) {
    setBusy(c.id);
    setMsg(null);
    try {
      await api(`/v2/help/contacts/${c.id}`, { method: "DELETE" });
      const r = await api<{ contacts: HelpContact[] }>("/v2/help/contacts");
      setContacts(r.contacts);
      setMsg({ kind: "success", text: t.help.removed });
    } catch (e) {
      setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
    } finally {
      setBusy(null);
    }
  }

  const name = attempt?.recipient?.name ?? auto?.name ?? "";
  const remaining = attempt ? Math.max(0, Math.ceil((new Date(attempt.cancel_deadline).getTime() - now) / 1000)) : 0;

  return (
    <div className="flex flex-col gap-6">
      {/* Direct native call: always visible, independent of everything else. */}
      <div className="flex flex-col gap-3">
        {primary ? (
          <a
            href={`tel:${primary.phone.replace(/[^\d+]/g, "")}`}
            className="flex min-h-24 items-center justify-center gap-4 rounded-3xl bg-danger px-6 py-5 text-center text-3xl font-bold text-surface"
          >
            <Phone aria-hidden="true" className="size-10 shrink-0" />
            <span className="flex flex-col">
              {t.help.callContact(primary.name)}
              <span className="text-xl font-semibold">{primary.phone}</span>
            </span>
          </a>
        ) : (
          <Notice kind="info">{t.help.noContact}</Notice>
        )}
        <a href="tel:112" className={`${btn.secondary} border-danger text-danger`}>
          <PhoneCall aria-hidden="true" className="size-6" />
          {t.help.emergency}
        </a>
      </div>

      <Card aria-labelledby="auto-title">
        <h2 id="auto-title" className="text-2xl font-bold">
          {t.help.autoTitle}
        </h2>
        {simulated ? (
          <p className="mt-2">
            <SimulatedBadge label={t.help.simulatedLabel} />
          </p>
        ) : null}

        {!attempt ? (
          <>
            <p className="mt-2 text-lg">{auto ? t.help.autoHint(auto.name) : t.help.autoNone}</p>
            {auto ? (
              <button type="button" onClick={start} disabled={busy === "start"} className={`${btn.primary} mt-4 w-full`}>
                <PhoneCall aria-hidden="true" className="size-6" />
                {busy === "start" ? t.common.loading : t.help.start}
              </button>
            ) : null}
          </>
        ) : (
          <div className="mt-3 flex flex-col gap-4">
            {attempt.simulated ? <SimulatedBadge label={t.help.simulatedLabel} /> : null}
            <p role="status" aria-live="assertive" className="text-2xl font-bold">
              {attempt.state === "scheduled" && remaining > 0
                ? t.help.countdown(name, remaining)
                : attempt.state === "connected"
                  ? t.help.connectedTo(name)
                  : t.help.state[attempt.state]}
            </p>
            {attempt.state === "scheduled" ? <p className="text-lg">{t.help.state.scheduled}</p> : null}
            {attempt.state === "scheduled" ? (
              <button
                type="button"
                onClick={cancel}
                disabled={busy === "cancel"}
                className="flex min-h-28 w-full items-center justify-center gap-3 rounded-3xl border-4 border-ink bg-surface text-4xl font-bold text-ink"
              >
                <XOctagon aria-hidden="true" className="size-12" />
                {t.help.cancelBig}
              </button>
            ) : null}
            {!active ? (
              <button
                type="button"
                className={btn.secondary}
                onClick={() => {
                  setAttempt(null);
                  setMsg(null);
                }}
              >
                {attempt.state === "canceled" ? <PhoneOff aria-hidden="true" className="size-5" /> : null}
                {t.help.startAgain}
              </button>
            ) : null}
          </div>
        )}
      </Card>

      {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}

      <section aria-labelledby="contacts-title">
        <h2 id="contacts-title" className="mb-3 text-2xl font-bold">
          {t.help.contactsTitle}
        </h2>
        <ul className="flex flex-col gap-3">
          {contacts.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-line bg-surface-muted px-5 py-4">
              <div>
                <p className="text-xl font-bold">{c.name}</p>
                <p className="text-lg">{c.phone}</p>
                {c.auto_contact ? <p className="text-base font-semibold text-accent">{t.help.autoBadge}</p> : null}
              </div>
              <div className="flex flex-wrap gap-2">
                <a href={`tel:${c.phone.replace(/[^\d+]/g, "")}`} className={btn.secondary} aria-label={t.help.callContact(c.name)}>
                  <Phone aria-hidden="true" className="size-5" />
                </a>
                <button type="button" className={btn.secondary} disabled={busy === c.id || active} onClick={() => removeContact(c)}>
                  <Trash2 aria-hidden="true" className="size-5" />
                  {t.help.remove}
                </button>
              </div>
            </li>
          ))}
        </ul>
        {contacts.length < 5 ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void addContact(e.currentTarget);
            }}
            className="mt-4 flex flex-col gap-3 rounded-2xl border-2 border-dashed border-line px-5 py-4"
          >
            <h3 className="text-xl font-bold">{t.help.addContact}</h3>
            <div>
              <label htmlFor="c-name" className={field.label}>
                {t.help.contactName}
              </label>
              <input id="c-name" name="name" required maxLength={80} className={field.input} />
            </div>
            <div>
              <label htmlFor="c-phone" className={field.label}>
                {t.help.phone}
              </label>
              <input
                id="c-phone"
                name="phone"
                type="tel"
                required
                inputMode="tel"
                minLength={7}
                maxLength={20}
                placeholder="+91 98765 43210"
                className={field.input}
              />
            </div>
            <label className="flex min-h-touch cursor-pointer items-center gap-3">
              <input type="checkbox" name="auto" defaultChecked={!auto} className="size-7 accent-(--color-accent)" />
              <span className="text-lg font-semibold">{t.help.autoContact}</span>
            </label>
            <button type="submit" className={`${btn.primary} self-start`} disabled={busy === "add"}>
              <UserPlus aria-hidden="true" className="size-6" />
              {t.help.addContact}
            </button>
          </form>
        ) : null}
      </section>
    </div>
  );
}
