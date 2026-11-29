"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { LifeBuoy, Phone, PhoneCall, PhoneOff, Trash2, UserPlus } from "lucide-react";
import { api, ApiError, isUncertain } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { LOCALES } from "@/lib/format";
import type { HelpAttempt, HelpContact, HelpState, Relay } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { useRequestKey } from "@/components/use-request-key";
import { WebCall } from "@/components/help/web-call";
import { RelayStatus } from "@/components/help/relay-status";
import { Card, CardTitle, Chip, Notice, SimulatedBadge, Toggle, btn, field } from "@/components/ui";

const ACTIVE: HelpState[] = ["scheduled", "dispatching"];

/**
 * Urgent help. A direct native call link is always on screen and does not
 * depend on the API, speech or the network. Automatic contact identifies the
 * recipient (aloud and in text), counts down to the cancel deadline with a
 * big Cancel, then shows only the state the API reports: "unknown" is "Not
 * confirmed", never success. No decorative motion on this screen.
 */
export function HelpClient({ initialContacts, simulated, autoStart = false, webCalling = false, relays = [] }: {
  initialContacts: HelpContact[];
  simulated: boolean;
  /** A browser call provider is configured: offer "Call … from this device". */
  webCalling?: boolean;
  /** Recent "call Ravi and tell him…" requests made by voice. */
  relays?: Relay[];
  /** True only when the patient tapped "Get help" on Home: the countdown starts at once. */
  autoStart?: boolean;
}) {
  const router = useRouter();
  const started = useRef(false);
  const [autoOn, setAutoOn] = useState(true);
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

  // The Home "Get help" tap is the request: start the cancelable countdown
  // once, then drop ?start from the URL so a reload never starts another.
  useEffect(() => {
    if (!autoStart || started.current) return;
    started.current = true;
    router.replace("/help");
    if (auto) void start();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
  const tel = (phone: string) => `tel:${phone.replace(/[^\d+]/g, "")}`;
  const counting = attempt?.state === "scheduled";

  return (
    <div className="flex flex-col gap-8">
      <section className="flex flex-col items-center gap-6 py-3 text-center">
        {counting ? (
          <>
            <div className="flex size-52 flex-col items-center justify-center rounded-full bg-danger-soft md:size-60" aria-hidden="true">
              <PhoneCall className="mb-1 size-8 text-danger" />
              <span className="font-display text-[4.444rem] leading-none font-semibold text-danger md:text-[5.333rem]">{remaining}</span>
              <span className="text-lg font-bold text-danger">{t.v3.help.seconds}</span>
            </div>
            <p role="status" aria-live="assertive" className="font-display text-3xl font-semibold md:text-[1.889rem]">
              {t.v3.help.calling(name)}
            </p>
            <p className="text-xl text-ink-muted md:text-[1.222rem]">
              <span className="sr-only">{t.help.countdown(name, remaining)}. </span>
              {t.v3.help.willHear}
            </p>
            <div className="flex flex-wrap justify-center gap-4">
              <button type="button" onClick={cancel} disabled={busy === "cancel"} className={`${btn.secondary} min-h-20 px-14 text-2xl`}>
                {t.help.cancelBig}
              </button>
              {attempt?.recipient ? (
                <a href={tel(attempt.recipient.phone)} onClick={() => void cancel()} className={`${btn.primary} min-h-20 px-12 text-2xl`}>
                  <Phone aria-hidden="true" className="size-7" />
                  {t.v3.help.callNow}
                </a>
              ) : null}
            </div>
          </>
        ) : attempt ? (
          <>
            <p role="status" aria-live="assertive" className="font-display text-3xl font-semibold">
              {attempt.state === "connected" ? t.help.connectedTo(name) : t.help.state[attempt.state]}
            </p>
            {attempt.state === "dispatching" ? <p className="text-xl text-ink-muted">{t.v3.help.willHear}</p> : null}
            {!active ? (
              <button type="button" className={btn.secondary} onClick={() => { setAttempt(null); setMsg(null); }}>
                {attempt.state === "canceled" ? <PhoneOff aria-hidden="true" className="size-5" /> : null}
                {t.help.startAgain}
              </button>
            ) : null}
            {primary ? (
              <a href={tel(primary.phone)} className={btn.primary}>
                <Phone aria-hidden="true" className="size-6" />
                {t.help.callContact(primary.name)}
              </a>
            ) : null}
          </>
        ) : auto ? (
          <>
            <p className="max-w-xl text-xl text-ink-muted">{t.help.autoHint(auto.name)}</p>
            <button type="button" onClick={start} disabled={busy === "start"} className={`${btn.help} min-h-24 w-full max-w-xl text-[1.444rem]`}>
              <LifeBuoy aria-hidden="true" className="size-9" />
              {busy === "start" ? t.common.loading : t.v3.home.getHelp}
            </button>
            {webCalling ? <WebCall contactId={auto.id} name={auto.name} /> : null}
            <a href={tel(auto.phone)} className={btn.secondary}>
              <Phone aria-hidden="true" className="size-6" />
              {t.help.callContact(auto.name)}
            </a>
          </>
        ) : primary ? (
          <>
          {webCalling ? <WebCall contactId={primary.id} name={primary.name} /> : null}
          <a href={tel(primary.phone)} className={`${btn.help} min-h-24 w-full max-w-xl text-[1.444rem]`}>
            <Phone aria-hidden="true" className="size-9" />
            {t.help.callContact(primary.name)}
          </a>
          </>
        ) : (
          <Notice kind="info">{t.help.noContact}</Notice>
        )}
        {attempt?.simulated || (simulated && !attempt) ? <SimulatedBadge label={t.help.simulatedLabel} /> : null}
        <a href="tel:112" className="inline-flex min-h-touch items-center gap-2 text-lg font-bold text-accent underline-offset-4 hover:underline">
          <PhoneCall aria-hidden="true" className="size-5" />
          {t.v3.help.call112}
        </a>
      </section>

      {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}

      {relays.length ? (
        <Card aria-labelledby="relays-title">
          <CardTitle id="relays-title">{t.v3.relay.recent}</CardTitle>
          <ul className="flex flex-col gap-3">
            {relays.slice(0, 5).map((r) => (
              <li key={r.id}>
                <RelayStatus initial={r} />
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <Card aria-labelledby="contacts-title">
        <CardTitle id="contacts-title">{t.help.contactsTitle}</CardTitle>
        <ul>
          {contacts.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 border-t-[1.5px] border-line py-4">
              <div>
                <p className="text-xl font-bold">{c.name}</p>
                <p className="text-lg">{c.phone}</p>
                {c.auto_contact ? <Chip tone="rose" className="mt-1">{t.help.autoBadge}</Chip> : null}
              </div>
              <div className="flex flex-wrap gap-2">
                <a href={tel(c.phone)} className={`${btn.secondary} min-h-12 px-5`} aria-label={t.help.callContact(c.name)}>
                  <Phone aria-hidden="true" className="size-5" />
                </a>
                <button type="button" className={`${btn.secondary} min-h-12 px-5 text-lg`} disabled={busy === c.id || active} onClick={() => removeContact(c)}>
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
            id="add-contact"
            className="flex scroll-mt-24 flex-col gap-4 rounded-2xl bg-surface-muted p-5"
          >
            <h3 className="text-xl font-bold">{t.help.addContact}</h3>
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <label htmlFor="c-name" className={field.label}>{t.help.contactName}</label>
                <input id="c-name" name="name" required maxLength={80} className={field.input} />
              </div>
              <div>
                <label htmlFor="c-phone" className={field.label}>{t.help.phone}</label>
                <input id="c-phone" name="phone" type="tel" required inputMode="tel" minLength={7} maxLength={20} placeholder="+91 98765 43210" className={field.input} />
              </div>
            </div>
            <div className="flex items-center justify-between gap-4">
              <span className="text-lg font-bold">{t.help.autoContact}</span>
              <input type="hidden" name="auto" value={autoOn ? "on" : ""} />
              <Toggle label={t.help.autoContact} checked={autoOn} onChange={setAutoOn} />
            </div>
            <button type="submit" className={`${btn.primary} self-start`} disabled={busy === "add"}>
              <UserPlus aria-hidden="true" className="size-6" />
              {t.help.addContact}
            </button>
          </form>
        ) : null}
      </Card>
    </div>
  );
}
