"use client";

import { useState } from "react";
import { Copy, Mail, Share2, UserMinus, UserPlus, X, XCircle } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorText, type Dictionary } from "@/lib/i18n";
import { LOCALES, dateIn, fmtDate } from "@/lib/format";
import type { Grant, Language, Scope, Sharing } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { Avatar, Card, CardTitle, Chip, LiveRegion, Notice, Spinner, btn, field } from "@/components/ui";

/** What a patient chooses, in the design's words. "Medicines" is doses plus the schedule. */
type Choice = "medicines" | "notes" | "vitals";
const CHOICES: Choice[] = ["medicines", "notes", "vitals"];
const toScopes = (c: Set<Choice>): Scope[] =>
  [...c].flatMap((x) => (x === "medicines" ? (["doses", "schedule"] as Scope[]) : [x as Scope]));
const fromScopes = (s: Scope[]): Set<Choice> => {
  const out = new Set<Choice>();
  if (s.includes("doses") || s.includes("schedule")) out.add("medicines");
  if (s.includes("notes")) out.add("notes");
  if (s.includes("vitals")) out.add("vitals");
  return out;
};

function choiceLabel(c: Choice, t: Dictionary) {
  return c === "medicines" ? t.v3.family.scope.medicines : c === "notes" ? t.family.scope.notes : t.v3.family.scopeVitals;
}

function canSee(scopes: Scope[], t: Dictionary, lang: Language) {
  const c = fromScopes(scopes);
  const words = CHOICES.filter((x) => c.has(x)).map((x) => t.v3.family.scope[x]);
  return new Intl.ListFormat(LOCALES[lang], { type: "conjunction" }).format(words);
}

/**
 * The patient's sharing controls: who can see what, a per-person "Change"
 * editor, recipient-bound expiring invitations, and revocation.
 */
export function SharingClient({ initial, timeZone, helpNames }: { initial: Sharing; timeZone: string; helpNames: string[] }) {
  const t = useT();
  const lang = useLanguage();
  const [sharing, setSharing] = useState(initial);
  const [inviting, setInviting] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  const fail = (e: unknown) => setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
  const reload = async () => setSharing(await api<Sharing>("/v2/family/sharing"));
  const isHelp = (g: Grant) => helpNames.some((n) => n.toLowerCase().startsWith(g.grantee.split(" ")[0].toLowerCase()));

  async function remove(kind: "grant" | "invite", id: string, who: string) {
    if (kind === "grant" && !window.confirm(t.family.revokeConfirm(who))) return;
    setBusy(id);
    setMsg(null);
    try {
      await api(`/v2/family/${kind === "grant" ? "grants" : "invites"}/${id}`, { method: "DELETE" });
      setMsg({ kind: "success", text: kind === "grant" ? t.family.revoked : t.family.inviteCanceled });
      setEditing(null);
      await reload();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  }

  async function change(g: Grant, choices: Set<Choice>) {
    setBusy(g.id);
    setMsg(null);
    try {
      await api(`/v2/family/grants/${g.id}`, { method: "PATCH", json: { scopes: toScopes(choices) } });
      setMsg({ kind: "success", text: t.v3.family.saved });
      setEditing(null);
      await reload();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={msg?.kind === "success" ? msg.text : null} />
      <Card delay={1}>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <CardTitle id="grants-title">{t.v3.family.peopleTitle}</CardTitle>
          <button type="button" aria-expanded={inviting} onClick={() => setInviting((v) => !v)} className={btn.primary}>
            {inviting ? <X aria-hidden="true" className="size-6" /> : <UserPlus aria-hidden="true" className="size-6" />}
            {inviting ? t.common.close : t.v3.family.invite}
          </button>
        </div>
        {inviting ? <InviteForm onCreated={reload} /> : null}
        {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}
        {sharing.grants.length === 0 ? (
          <p className="border-t-[1.5px] border-line pt-5 text-lg text-ink-muted">{t.family.noGrants}</p>
        ) : (
          <ul aria-labelledby="grants-title">
            {sharing.grants.map((g) => (
              <li key={g.id} className="border-t-[1.5px] border-line py-5">
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div className="flex min-w-0 items-center gap-4">
                    <Avatar name={g.grantee} />
                    <div className="min-w-0">
                      <p className="text-[1.222rem] font-bold">
                        {g.grantee}
                        {g.relationship ? <span className="font-normal text-ink-muted"> · {g.relationship}</span> : null}
                      </p>
                      <p className="text-lg text-ink-muted">
                        {t.v3.family.canSee(canSee(g.scopes, t, lang))}
                        {isHelp(g) ? ` · ${t.v3.family.helpTag}` : ""}
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-expanded={editing === g.id}
                    onClick={() => setEditing(editing === g.id ? null : g.id)}
                    className={`${btn.secondary} min-h-[3.25rem] text-lg`}
                  >
                    {editing === g.id ? t.common.close : t.v3.family.change}
                  </button>
                </div>
                {editing === g.id ? (
                  <GrantEditor
                    grant={g}
                    busy={busy === g.id}
                    onSave={(c) => change(g, c)}
                    onRevoke={() => remove("grant", g.id, g.grantee)}
                  />
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </Card>

      {sharing.pending_invites.length ? (
        <Card delay={2}>
          <CardTitle id="pending-title">{t.family.pendingTitle}</CardTitle>
          <ul aria-labelledby="pending-title">
            {sharing.pending_invites.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center justify-between gap-3 border-t-[1.5px] border-line py-4">
                <div className="min-w-0">
                  <p className="text-lg font-bold break-all">{i.intended_email}</p>
                  <p className="text-base text-ink-muted">
                    {[i.relationship, t.v3.family.canSee(canSee(i.scopes, t, lang))].filter(Boolean).join(" · ")}
                  </p>
                  <p className="text-base text-ink-muted">{t.family.expires(fmtDate(dateIn(i.expires_at, timeZone), lang))}</p>
                </div>
                <button type="button" className={`${btn.secondary} min-h-[3.25rem] text-lg`} disabled={busy === i.id} onClick={() => remove("invite", i.id, i.intended_email)}>
                  <XCircle aria-hidden="true" className="size-5" />
                  {t.family.cancelInvite}
                </button>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <p className="text-lg text-ink-muted">{t.v3.family.onlyLook}</p>
    </div>
  );
}

function ChoiceBoxes({ value, onChange, idPrefix }: { value: Set<Choice>; onChange: (v: Set<Choice>) => void; idPrefix: string }) {
  const t = useT();
  return (
    <div className="flex flex-col">
      {CHOICES.map((c) => (
        <label key={c} htmlFor={`${idPrefix}-${c}`} className="flex min-h-touch cursor-pointer items-center gap-3.5 text-xl">
          <input
            id={`${idPrefix}-${c}`}
            type="checkbox"
            checked={value.has(c)}
            onChange={(e) => {
              const n = new Set(value);
              if (e.target.checked) n.add(c);
              else n.delete(c);
              onChange(n);
            }}
            className="size-7 accent-(--color-leaf)"
          />
          {choiceLabel(c, t)}
        </label>
      ))}
    </div>
  );
}

function GrantEditor({ grant, busy, onSave, onRevoke }: {
  grant: Grant;
  busy: boolean;
  onSave: (c: Set<Choice>) => void;
  onRevoke: () => void;
}) {
  const t = useT();
  const [choices, setChoices] = useState(() => fromScopes(grant.scopes));
  return (
    <div className="saved-in mt-4 flex flex-col gap-4 rounded-2xl bg-surface-muted p-5">
      <fieldset>
        <legend className={field.label}>{t.family.scopes}</legend>
        <ChoiceBoxes value={choices} onChange={setChoices} idPrefix={`g-${grant.id}`} />
      </fieldset>
      <div className="flex flex-wrap gap-3">
        <button type="button" disabled={busy || choices.size === 0} onClick={() => onSave(choices)} className={btn.primary}>
          {busy ? <Spinner label={t.common.saving} /> : t.v3.family.save}
        </button>
        <button type="button" disabled={busy} onClick={onRevoke} className={btn.help}>
          <UserMinus aria-hidden="true" className="size-5" />
          {t.family.revoke}
        </button>
      </div>
      {choices.size === 0 ? <p className="text-base text-ink-muted">{t.family.scopeNone}</p> : null}
    </div>
  );
}

function InviteForm({ onCreated }: { onCreated: () => Promise<void> }) {
  const t = useT();
  const lang = useLanguage();
  const [email, setEmail] = useState("");
  const [relationship, setRelationship] = useState("");
  const [choices, setChoices] = useState<Set<Choice>>(new Set(["medicines"]));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<{ email: string; url: string } | null>(null);
  const list = new Intl.ListFormat(LOCALES[lang], { type: "conjunction" }).format(
    CHOICES.filter((c) => choices.has(c)).map((c) => choiceLabel(c, t)),
  );

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!choices.size) return setError(t.family.scopeNone);
    setBusy(true);
    setError(null);
    setCreated(null);
    try {
      const res = await api<{ accept_url: string; invite: { intended_email: string } }>("/v2/family/invites", {
        json: { email: email.trim(), relationship: relationship.trim(), scopes: toScopes(choices) },
      });
      setCreated({ email: res.invite.intended_email, url: res.accept_url });
      setEmail("");
      setRelationship("");
      await onCreated();
    } catch (err) {
      setError(errorText(t, err instanceof ApiError ? err.code : null));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="saved-in flex flex-col gap-4 rounded-2xl bg-surface-muted p-5">
      <h3 className="text-xl font-bold">{t.family.inviteTitle}</h3>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <label htmlFor="inv-email" className={field.label}>{t.family.email}</label>
            <input id="inv-email" type="email" required inputMode="email" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} className={field.input} />
          </div>
          <div>
            <label htmlFor="inv-rel" className={field.label}>
              {t.family.relationship} <span className="font-normal text-ink-muted">({t.common.optional})</span>
            </label>
            <input id="inv-rel" maxLength={40} value={relationship} placeholder={t.family.relationshipPlaceholder} onChange={(e) => setRelationship(e.target.value)} className={field.input} />
          </div>
        </div>
        <fieldset>
          <legend className={field.label}>{t.family.scopes}</legend>
          <ChoiceBoxes value={choices} onChange={setChoices} idPrefix="inv" />
          <p aria-live="polite" className="mt-2 rounded-2xl bg-surface px-4 py-3 text-lg">
            {choices.size ? t.family.scopePreview(list) : t.family.scopeNone}
          </p>
        </fieldset>
        {error ? <Notice kind="error">{error}</Notice> : null}
        <button type="submit" className={`${btn.primary} self-start`} disabled={busy || !choices.size}>
          {busy ? <Spinner label={t.common.saving} /> : (<><Mail aria-hidden="true" className="size-6" />{t.family.send}</>)}
        </button>
      </form>
      {created ? <InviteLink email={created.email} url={created.url} /> : null}
    </div>
  );
}

function InviteLink({ email, url }: { email: string; url: string }) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const canShare = typeof navigator !== "undefined" && "share" in navigator;
  return (
    <div className="saved-in flex flex-col gap-3 rounded-2xl border-[1.5px] border-success/40 bg-success-soft px-5 py-4">
      <p role="status" className="text-lg font-bold text-success">{t.family.created(email)}</p>
      <label htmlFor="invite-url" className="sr-only">{t.family.copy}</label>
      <input id="invite-url" readOnly value={url} onFocus={(e) => e.target.select()} className={`${field.input} font-mono text-base`} />
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          className={btn.secondary}
          onClick={async () => {
            await navigator.clipboard?.writeText(url).catch(() => null);
            setCopied(true);
          }}
        >
          <Copy aria-hidden="true" className="size-5" />
          {t.family.copy}
        </button>
        {canShare ? (
          <button type="button" className={btn.secondary} onClick={() => navigator.share({ title: "MediMantra", url }).catch(() => null)}>
            <Share2 aria-hidden="true" className="size-5" />
            {t.family.shareLink}
          </button>
        ) : null}
      </div>
      {copied ? <Chip tone="leaf">{t.family.copied}</Chip> : null}
    </div>
  );
}
