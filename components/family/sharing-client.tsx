"use client";

import { useState } from "react";
import { Copy, Mail, Share2, UserMinus, UserPlus, XCircle } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { errorText } from "@/lib/i18n";
import { LOCALES, dateIn, fmtDate } from "@/lib/format";
import type { Scope, Sharing } from "@/lib/types";
import { useLanguage, useT } from "@/components/i18n-provider";
import { Card, LiveRegion, Notice, Spinner, btn, field } from "@/components/ui";

const SCOPES: Scope[] = ["doses", "schedule", "notes"];

/**
 * The patient's sharing controls: recipient-bound, expiring invitations with
 * a plain-language preview of what the scopes allow, and revocation.
 */
export function SharingClient({ initial, timeZone }: { initial: Sharing; timeZone: string }) {
  const t = useT();
  const lang = useLanguage();
  const [sharing, setSharing] = useState(initial);
  const [email, setEmail] = useState("");
  const [relationship, setRelationship] = useState("");
  const [scopes, setScopes] = useState<Set<Scope>>(new Set(["doses", "schedule"]));
  const [created, setCreated] = useState<{ email: string; url: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  const list = new Intl.ListFormat(LOCALES[lang], { type: "conjunction" }).format(
    SCOPES.filter((s) => scopes.has(s)).map((s) => t.family.scope[s]),
  );
  const fail = (e: unknown) => setMsg({ kind: "error", text: errorText(t, e instanceof ApiError ? e.code : null) });
  const reload = async () => setSharing(await api<Sharing>("/v2/family/sharing"));

  async function invite(e: React.FormEvent) {
    e.preventDefault();
    if (!scopes.size) return setMsg({ kind: "error", text: t.family.scopeNone });
    setBusy("invite");
    setMsg(null);
    setCreated(null);
    try {
      const res = await api<{ accept_url: string; invite: { intended_email: string } }>("/v2/family/invites", {
        json: { email: email.trim(), relationship: relationship.trim(), scopes: [...scopes] },
      });
      setCreated({ email: res.invite.intended_email, url: res.accept_url });
      setEmail("");
      setRelationship("");
      await reload();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  }

  async function remove(kind: "grant" | "invite", id: string, who: string) {
    if (kind === "grant" && !window.confirm(t.family.revokeConfirm(who))) return;
    setBusy(id);
    setMsg(null);
    try {
      await api(`/v2/family/${kind === "grant" ? "grants" : "invites"}/${id}`, { method: "DELETE" });
      setMsg({ kind: "success", text: kind === "grant" ? t.family.revoked : t.family.inviteCanceled });
      await reload();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <LiveRegion message={msg?.kind === "success" ? msg.text : created ? t.family.created(created.email) : null} />
      <Card>
        <h2 className="mb-4 flex items-center gap-2 text-2xl font-bold">
          <UserPlus aria-hidden="true" className="size-7 text-accent" />
          {t.family.inviteTitle}
        </h2>
        <form onSubmit={invite} className="flex flex-col gap-4">
          <div>
            <label htmlFor="inv-email" className={field.label}>
              {t.family.email}
            </label>
            <input
              id="inv-email"
              type="email"
              required
              inputMode="email"
              autoComplete="off"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className={field.input}
            />
          </div>
          <div>
            <label htmlFor="inv-rel" className={field.label}>
              {t.family.relationship} <span className="font-normal text-ink-muted">({t.common.optional})</span>
            </label>
            <input
              id="inv-rel"
              maxLength={40}
              value={relationship}
              placeholder={t.family.relationshipPlaceholder}
              onChange={(e) => setRelationship(e.target.value)}
              className={field.input}
            />
          </div>
          <fieldset>
            <legend className={field.label}>{t.family.scopes}</legend>
            {SCOPES.map((s) => (
              <label key={s} className="flex min-h-touch cursor-pointer items-center gap-3">
                <input
                  type="checkbox"
                  checked={scopes.has(s)}
                  onChange={(e) =>
                    setScopes((cur) => {
                      const n = new Set(cur);
                      if (e.target.checked) n.add(s);
                      else n.delete(s);
                      return n;
                    })
                  }
                  className="size-7 accent-(--color-accent)"
                />
                <span className="text-lg font-semibold">{t.family.scope[s]}</span>
              </label>
            ))}
            <p aria-live="polite" className="mt-2 rounded-xl bg-surface px-4 py-3 text-lg">
              {scopes.size ? t.family.scopePreview(list) : t.family.scopeNone}
            </p>
          </fieldset>
          <button type="submit" className={`${btn.primary} self-start`} disabled={busy === "invite" || !scopes.size}>
            {busy === "invite" ? (
              <Spinner label={t.common.saving} />
            ) : (
              <>
                <Mail aria-hidden="true" className="size-6" />
                {t.family.send}
              </>
            )}
          </button>
        </form>
        {created ? <InviteLink email={created.email} url={created.url} /> : null}
      </Card>

      {msg ? <Notice kind={msg.kind}>{msg.text}</Notice> : null}

      <section aria-labelledby="grants-title">
        <h2 id="grants-title" className="mb-3 text-2xl font-bold">
          {t.family.grantsTitle}
        </h2>
        {sharing.grants.length === 0 ? (
          <p className="text-lg text-ink-muted">{t.family.noGrants}</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {sharing.grants.map((g) => (
              <li key={g.id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-line bg-surface-muted px-5 py-4">
                <div>
                  <p className="text-xl font-bold">{g.grantee}</p>
                  <p className="text-base text-ink-muted">
                    {[g.relationship, ...g.scopes.map((s) => t.family.scope[s])].filter(Boolean).join(" · ")}
                  </p>
                </div>
                <button type="button" className={btn.secondary} disabled={busy === g.id} onClick={() => remove("grant", g.id, g.grantee)}>
                  <UserMinus aria-hidden="true" className="size-5" />
                  {t.family.revoke}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {sharing.pending_invites.length ? (
        <section aria-labelledby="pending-title">
          <h2 id="pending-title" className="mb-3 text-2xl font-bold">
            {t.family.pendingTitle}
          </h2>
          <ul className="flex flex-col gap-3">
            {sharing.pending_invites.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-dashed border-line px-5 py-4">
                <div>
                  <p className="text-lg font-bold break-all">{i.intended_email}</p>
                  <p className="text-base text-ink-muted">
                    {[i.relationship, ...i.scopes.map((s) => t.family.scope[s])].filter(Boolean).join(" · ")}
                  </p>
                  <p className="text-base text-ink-muted">{t.family.expires(fmtDate(dateIn(i.expires_at, timeZone), lang))}</p>
                </div>
                <button type="button" className={btn.secondary} disabled={busy === i.id} onClick={() => remove("invite", i.id, i.intended_email)}>
                  <XCircle aria-hidden="true" className="size-5" />
                  {t.family.cancelInvite}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function InviteLink({ email, url }: { email: string; url: string }) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const canShare = typeof navigator !== "undefined" && "share" in navigator;
  return (
    <div className="saved-in mt-4 flex flex-col gap-3 rounded-2xl border-2 border-success bg-success-soft px-5 py-4">
      <p className="text-lg font-semibold text-success">{t.family.created(email)}</p>
      <label htmlFor="invite-url" className="sr-only">
        {t.family.copy}
      </label>
      <input id="invite-url" readOnly value={url} onFocus={(e) => e.target.select()} className={`${field.input} font-mono text-base`} />
      <div className="flex flex-wrap gap-2">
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
          <button
            type="button"
            className={btn.secondary}
            onClick={() => navigator.share({ title: "MediMantra", url }).catch(() => null)}
          >
            <Share2 aria-hidden="true" className="size-5" />
            {t.family.shareLink}
          </button>
        ) : null}
      </div>
      {copied ? (
        <p role="status" className="text-base font-semibold text-success">
          {t.family.copied}
        </p>
      ) : null}
    </div>
  );
}
