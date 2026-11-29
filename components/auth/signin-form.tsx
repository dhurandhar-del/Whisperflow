"use client";

import { useState } from "react";
import { FlaskConical, HeartHandshake, LogIn, Stethoscope, User } from "lucide-react";
import { api, ApiError, hardNavigate } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { useT } from "@/components/i18n-provider";
import { LanguagePicker } from "@/components/auth/language-picker";
import { Notice, Spinner, btn, field } from "@/components/ui";

/** Fictional demo accounts seeded by `python -m medimantra.demo`. */
const DEMO_ACCOUNTS = [
  { email: "kamala.demo@example.com", name: "Kamala Devi", label: "demoPatient", Icon: User },
  { email: "sunita.demo@example.com", name: "Sunita Sharma", label: "demoPatientHi", Icon: User },
  { email: "ravi.demo@example.com", name: "Ravi Kumar", label: "demoFamily", Icon: HeartHandshake },
  { email: "asha.rao@clinic.example.com", name: "Dr. Asha Rao", label: "demoDoctor", Icon: Stethoscope },
] as const;

/**
 * Sign-in through the local identity emulator: get an ID token for a
 * fictional user, exchange it for the API's HTTP-only session cookie, then
 * reload so the server renders the signed-in app.
 */
export function SignInForm({ next, invite }: { next: string | null; invite: boolean }) {
  const t = useT();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    await signIn(email.trim(), name.trim());
  }

  async function signIn(emailValue: string, nameValue: string) {
    setBusy(true);
    setError(null);
    try {
      const { id_token } = await api<{ id_token: string }>("/dev-idp/token", {
        json: { email: emailValue, name: nameValue },
      });
      await api("/v2/session", { json: { id_token } });
      hardNavigate(next ?? "/");
    } catch (err) {
      setBusy(false);
      setError(errorText(t, err instanceof ApiError ? (err.code === "invalid_request" ? "invalid_request" : err.code) : null));
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <LanguagePicker />
      <div className="rounded-2xl border-2 border-warning bg-warning-soft px-5 py-4 text-warning">
        <p className="flex items-center gap-2 text-lg font-bold">
          <FlaskConical aria-hidden="true" className="size-6 shrink-0" />
          {t.signin.testLabel}
        </p>
        <p className="mt-1 text-base">{t.signin.testHint}</p>
      </div>
      {invite ? (
        <Notice kind="info">{t.signin.inviteNote}</Notice>
      ) : (
        <section aria-labelledby="demo-title" className="flex flex-col gap-3">
          <div>
            <h2 id="demo-title" className="text-xl font-bold">
              {t.signin.demoTitle}
            </h2>
            <p className="text-base text-ink-muted">{t.signin.demoHint}</p>
          </div>
          {DEMO_ACCOUNTS.map(({ email: demoEmail, name: demoName, label, Icon }) => (
            <button
              key={demoEmail}
              type="button"
              disabled={busy}
              onClick={() => signIn(demoEmail, demoName)}
              className={btn.secondary}
            >
              <Icon aria-hidden="true" className="size-6 shrink-0" />
              {t.signin[label]}
            </button>
          ))}
          <p className="mt-2 text-base font-semibold text-ink-muted">{t.signin.orManual}</p>
        </section>
      )}
      <div>
        <label htmlFor="email" className={field.label}>
          {t.signin.email}
        </label>
        <input
          id="email"
          type="email"
          required
          autoComplete="email"
          inputMode="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className={field.input}
          placeholder="kamala@example.com"
        />
      </div>
      <div>
        <label htmlFor="name" className={field.label}>
          {t.signin.name}
        </label>
        <input
          id="name"
          type="text"
          autoComplete="name"
          maxLength={80}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className={field.input}
        />
      </div>
      {error ? <Notice kind="error">{error}</Notice> : null}
      <button type="submit" disabled={busy} aria-busy={busy} className={btn.primary}>
        {busy ? (
          <Spinner label={t.common.loading} />
        ) : (
          <>
            <LogIn aria-hidden="true" className="size-6" />
            {t.signin.submit}
          </>
        )}
      </button>
    </form>
  );
}
