"use client";

import { useRef, useState } from "react";
import { HeartHandshake, LogIn, Mic, Stethoscope, User } from "lucide-react";
import { api, ApiError, hardNavigate } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { LOCALES } from "@/lib/format";
import { useLanguage, useT } from "@/components/i18n-provider";
import { Notice, Spinner, btn, field } from "@/components/ui";

/** Fictional demo accounts seeded by `python -m medimantra.demo`. */
const DEMO = {
  patients: [
    { email: "kamala.demo@example.com", name: "Kamala Devi", note: "English" },
    { email: "sunita.demo@example.com", name: "Sunita Sharma", note: "हिन्दी" },
    { email: "ramesh.demo@example.com", name: "Ramesh Gupta", note: "हिन्दी · diabetes" },
    { email: "fatima.demo@example.com", name: "Fatima Sheikh", note: "English · knee" },
    { email: "venkat.demo@example.com", name: "Venkat Rao", note: "తెలుగు · elder care" },
  ],
  family: [
    { email: "ravi.demo@example.com", name: "Ravi Kumar", note: "Kamala’s son" },
    { email: "priya.demo@example.com", name: "Priya Kumar", note: "Kamala’s daughter" },
  ],
  clinicians: [
    { email: "meera.rao@clinic.example.com", name: "Dr. Meera Rao", note: "General physician" },
    { email: "kavita.menon@clinic.example.com", name: "Dr. Kavita Menon", note: "Orthopaedics" },
    { email: "farhan.qureshi@clinic.example.com", name: "Dr. Farhan Qureshi", note: "Diabetes" },
    { email: "neha.kapoor@clinic.example.com", name: "Dr. Neha Kapoor", note: "Elder care" },
  ],
} as const;
type DemoGroup = keyof typeof DEMO;

const DEVANAGARI_TELUGU_DIGITS: Record<string, string> = Object.fromEntries(
  [..."०१२३४५६७८९"].map((d, i) => [d, String(i)]).concat([..."౦౧౨౩౪౫౬౭౮౯"].map((d, i) => [d, String(i)])),
);

function formatPhone(digits: string) {
  const d = digits.replace(/\D/g, "").slice(-10);
  return d.length === 10 ? `+91 ${d.slice(0, 5)} ${d.slice(5)}` : digits;
}

type SpeechRec = { lang: string; interimResults: boolean; onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null; onerror: (() => void) | null; onend: (() => void) | null; start: () => void };

/**
 * Sign-in from the design: mobile number, then a one-time code. In this
 * build the identity emulator issues the code and shows it (there is no SMS
 * vendor). "Say your number" uses the browser's own speech recognition
 * where available. Family and clinician demo accounts are one tap away, and
 * email sign-in stays for family invitations, which are sent by email.
 */
export function SignInForm({ next, invite }: { next: string | null; invite: boolean }) {
  const t = useT();
  const lang = useLanguage();
  const s = t.v3.signin;
  const [step, setStep] = useState<"phone" | "code">("phone");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [demoCode, setDemoCode] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [heard, setHeard] = useState<string | null>(null);
  const [demo, setDemo] = useState<DemoGroup | null>(null);
  const [emailOpen, setEmailOpen] = useState(invite);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const codeRef = useRef<HTMLInputElement>(null);

  const fail = (err: unknown) => {
    setBusy(false);
    setError(errorText(t, err instanceof ApiError ? err.code : null));
  };

  async function session(idToken: string) {
    await api("/v2/session", { json: { id_token: idToken } });
    hardNavigate(next ?? "/");
  }

  async function sendCode(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ sent: boolean; demo_code?: string }>("/dev-idp/phone/start", { json: { phone } });
      setDemoCode(r.demo_code ?? null);
      setCode(r.demo_code ?? "");
      setStep("code");
      setBusy(false);
      setTimeout(() => codeRef.current?.focus(), 0);
    } catch (err) {
      fail(err);
    }
  }

  async function verify(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ id_token: string }>("/dev-idp/phone/verify", { json: { phone, code } });
      await session(r.id_token);
    } catch (err) {
      fail(err);
    }
  }

  async function emailSignIn(emailValue: string, nameValue: string) {
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ id_token: string }>("/dev-idp/token", { json: { email: emailValue, name: nameValue } });
      await session(r.id_token);
    } catch (err) {
      fail(err);
    }
  }

  function sayNumber() {
    const w = window as unknown as { SpeechRecognition?: new () => SpeechRec; webkitSpeechRecognition?: new () => SpeechRec };
    const Rec = w.SpeechRecognition ?? w.webkitSpeechRecognition;
    setError(null);
    setHeard(null);
    if (!Rec) {
      setError(s.notHeard);
      return;
    }
    const rec = new Rec();
    rec.lang = LOCALES[lang];
    rec.interimResults = false;
    rec.onresult = (ev) => {
      const said = Array.from(ev.results).map((r) => r[0].transcript).join(" ");
      const digits = said.replace(/[०-९౦-౯]/g, (c) => DEVANAGARI_TELUGU_DIGITS[c] ?? c).replace(/\D/g, "");
      if (digits.length >= 10) {
        const p = formatPhone(digits);
        setPhone(p);
        setHeard(s.heard(p));
      } else {
        setError(s.notHeard);
      }
    };
    rec.onerror = () => setError(s.notHeard);
    rec.onend = () => setListening(false);
    setListening(true);
    rec.start();
  }

  return (
    <div className="flex flex-col gap-4">
      <h2 className="text-2xl font-semibold">{t.signin.title}</h2>
      {invite ? <Notice kind="info">{t.signin.inviteNote}</Notice> : null}

      {step === "phone" ? (
        <form onSubmit={sendCode} className="flex flex-col gap-4">
          <label htmlFor="ph" className="text-lg font-bold">{s.mobile}</label>
          <input
            id="ph"
            type="tel"
            inputMode="tel"
            autoComplete="tel"
            required
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="+91 98765 43210"
            className={`${field.input} text-[1.222rem]`}
          />
          {heard ? <p role="status" className="text-base font-bold text-success">{heard}</p> : null}
          <button type="submit" disabled={busy || listening} className={`${btn.primary} w-full`}>
            {busy ? <Spinner label={t.common.loading} /> : s.sendCode}
          </button>
          <div className="flex items-center gap-3 text-ink-muted" aria-hidden="true">
            <span className="h-[1.5px] flex-1 bg-line" />
            {s.or}
            <span className="h-[1.5px] flex-1 bg-line" />
          </div>
          <button type="button" onClick={sayNumber} disabled={busy || listening} className={`${btn.secondary} w-full`}>
            <Mic aria-hidden="true" className="size-6" />
            {listening ? s.listening : s.sayNumber}
          </button>
        </form>
      ) : (
        <form onSubmit={verify} className="flex flex-col gap-4">
          <p className="text-lg font-bold">{s.codeTitle}</p>
          <p className="text-lg text-ink-muted">{s.codeSent(formatPhone(phone))}</p>
          {demoCode ? <p role="status" className="rounded-2xl bg-warning-soft px-4 py-3 text-base font-bold text-warning">{s.demoCode(demoCode)}</p> : null}
          <label htmlFor="otp" className="sr-only">{s.code}</label>
          <input
            id="otp"
            ref={codeRef}
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="\d{6}"
            maxLength={6}
            required
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            className={`${field.input} text-center font-mono text-[1.556rem] tracking-[0.4em]`}
          />
          <button type="submit" disabled={busy || code.length !== 6} className={`${btn.primary} w-full`}>
            {busy ? <Spinner label={t.common.loading} /> : (<><LogIn aria-hidden="true" className="size-6" />{s.verify}</>)}
          </button>
          <button type="button" onClick={() => { setStep("phone"); setCode(""); setError(null); }} className={`${btn.quiet} self-center`}>
            {s.changeNumber}
          </button>
        </form>
      )}

      {error ? <Notice kind="error">{error}</Notice> : null}

      <p className="text-base text-ink-muted">
        {s.familyOrDoctor}{" "}
        <button type="button" onClick={() => setDemo(demo === "family" ? null : "family")} className="font-bold text-accent hover:underline" style={{ minHeight: "auto" }}>
          {s.familySignIn}
        </button>{" "}
        ·{" "}
        <button type="button" onClick={() => setDemo(demo === "clinicians" ? null : "clinicians")} className="font-bold text-accent hover:underline" style={{ minHeight: "auto" }}>
          {s.clinicianSignIn}
        </button>
      </p>

      <details
        open={demo !== null}
        onToggle={(e) => {
          const open = (e.currentTarget as HTMLDetailsElement).open;
          if (!open && demo) setDemo(null);
          if (open && !demo) setDemo("patients");
        }}
        className="rounded-2xl bg-surface-muted px-4 py-1"
      >
        <summary className="flex min-h-12 cursor-pointer items-center text-lg font-bold">{s.demoTitle}</summary>
        <div className="flex flex-col gap-4 pb-4">
          {(["patients", "family", "clinicians"] as DemoGroup[]).map((g) => (
            <section key={g} aria-label={s[g]} className={demo === g ? "rounded-2xl ring-2 ring-accent/40 p-2 -m-2" : ""}>
              <h3 className="mb-2 text-base font-bold text-ink-muted">{s[g]}</h3>
              <div className="flex flex-col gap-2">
                {DEMO[g].map((a) => {
                  const Icon = g === "patients" ? User : g === "family" ? HeartHandshake : Stethoscope;
                  return (
                    <button
                      key={a.email}
                      type="button"
                      disabled={busy}
                      onClick={() => emailSignIn(a.email, a.name)}
                      className="flex min-h-touch items-center gap-3 rounded-2xl border-[1.5px] border-line bg-surface px-4 text-left text-lg font-bold hover:border-accent"
                    >
                      <Icon aria-hidden="true" className="size-6 shrink-0 text-accent" />
                      <span>
                        {a.name}
                        <span className="block text-base font-normal text-ink-muted">{a.note}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      </details>

      <details open={emailOpen} onToggle={(e) => setEmailOpen((e.currentTarget as HTMLDetailsElement).open)} className="rounded-2xl px-1">
        <summary className="flex min-h-12 cursor-pointer items-center text-base font-bold text-accent">{s.emailOption}</summary>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void emailSignIn(email.trim(), name.trim());
          }}
          className="flex flex-col gap-3 pt-2"
        >
          <div>
            <label htmlFor="email" className={field.label}>{t.signin.email}</label>
            <input id="email" type="email" required autoComplete="email" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} className={field.input} />
          </div>
          <div>
            <label htmlFor="name" className={field.label}>{t.signin.name}</label>
            <input id="name" type="text" autoComplete="name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} className={field.input} />
          </div>
          <button type="submit" disabled={busy} className={`${btn.secondary} w-full`}>
            <LogIn aria-hidden="true" className="size-6" />
            {t.signin.submit}
          </button>
        </form>
      </details>
    </div>
  );
}
