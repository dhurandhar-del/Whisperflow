"""Family invitations and grants. Recipient-bound, expiring, single-use
invitations; read-only scopes; prompt revocation."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field

from ..common import own_profile
from ..config import settings
from ..db import actor_tx, audit
from ..errors import APIError, conflict, not_found
from ..identity.service import Actor, current_actor, hash_token

router = APIRouter(prefix="/v2/family", tags=["access"])

Scope = Literal["doses", "schedule", "notes", "vitals"]
INVITE_TTL = timedelta(days=3)


class InviteIn(BaseModel):
    email: EmailStr
    relationship: str = Field(default="", max_length=40)
    scopes: list[Scope] = Field(min_length=1, max_length=4)


@router.post("/invites", status_code=201)
def create_invite(body: InviteIn, actor: Actor = Depends(current_actor)):
    raw = secrets.token_urlsafe(24)
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        if body.email.lower() == (actor.email or "").lower():
            raise APIError(422, "cannot_invite_self")
        cur.execute(
            "select count(*) as n from invite_tokens where patient_id = %s and created_at > now() - interval '1 day'",
            (p["id"],),
        )
        if cur.fetchone()["n"] >= 20:
            raise APIError(429, "rate_limited", retryable=True)
        cur.execute(
            "insert into invite_tokens (patient_id, token_hash, intended_email, relationship, scopes, expires_at)"
            " values (%s,%s,%s,%s,%s,%s) returning id, intended_email, relationship, scopes, expires_at",
            (p["id"], hash_token(raw), body.email.lower(), body.relationship.strip(), sorted(set(body.scopes)),
             datetime.now(UTC) + INVITE_TTL),
        )
        inv = cur.fetchone()
        audit(cur, actor.account_id, p["id"], "invite.create", "invite", inv["id"])
    # The raw token is returned once, for the patient to send. Only its hash is stored.
    return {"invite": inv, "accept_url": f"{settings().public_origin}/invite/{raw}"}


class AcceptIn(BaseModel):
    token: str = Field(min_length=10, max_length=100)


ACCEPT_ERRORS = {"not_found": 404, "used": 409, "revoked": 410, "expired": 410, "wrong_recipient": 403, "self": 422}


@router.post("/invites/accept")
def accept_invite(body: AcceptIn, actor: Actor = Depends(current_actor)):
    if actor.kind == "clinician":
        raise APIError(403, "forbidden")
    with actor_tx(actor.account_id) as cur:
        cur.execute("select * from mm.accept_invite(%s)", (hash_token(body.token),))
        r = cur.fetchone()
    if r["status"] in ACCEPT_ERRORS:
        raise APIError(ACCEPT_ERRORS[r["status"]], f"invite_{r['status']}")
    return {"status": r["status"], "grant_id": r["grant_id"], "patient_id": r["patient_id"]}


@router.get("/sharing")
def sharing(actor: Actor = Depends(current_actor)):
    """The patient's view: who can see what, and pending invitations."""
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute(
            "select g.id, g.scopes, g.relationship, g.created_at, mm.account_label(g.grantee_account) as grantee"
            " from grants g where g.patient_id = %s and g.revoked_at is null order by g.created_at",
            (p["id"],),
        )
        grants = cur.fetchall()
        cur.execute(
            "select id, intended_email, relationship, scopes, expires_at, created_at from invite_tokens"
            " where patient_id = %s and accepted_at is null and revoked_at is null and expires_at > now()"
            " order by created_at desc",
            (p["id"],),
        )
        invites = cur.fetchall()
    return {"grants": grants, "pending_invites": invites}


@router.delete("/grants/{grant_id}")
def revoke_grant(grant_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute(
            "update grants set revoked_at = now() where id = %s and patient_id = %s and revoked_at is null returning id",
            (grant_id, p["id"]),
        )
        if not cur.fetchone():
            raise not_found()
        audit(cur, actor.account_id, p["id"], "grant.revoke", "grant", grant_id)
    return {"ok": True}


class GrantPatch(BaseModel):
    scopes: list[Scope] = Field(min_length=1, max_length=4)


@router.patch("/grants/{grant_id}")
def change_grant(grant_id: UUID, body: GrantPatch, actor: Actor = Depends(current_actor)):
    """The patient changes what one person can see. Takes effect on the next read."""
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute(
            "update grants set scopes = %s where id = %s and patient_id = %s and revoked_at is null"
            " returning id, scopes, relationship, created_at, mm.account_label(grantee_account) as grantee",
            (sorted(set(body.scopes)), grant_id, p["id"]),
        )
        g = cur.fetchone()
        if not g:
            raise not_found()
        audit(cur, actor.account_id, p["id"], "grant.change", "grant", grant_id)
    return {"grant": g}


@router.delete("/invites/{invite_id}")
def revoke_invite(invite_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute(
            "update invite_tokens set revoked_at = now() where id = %s and patient_id = %s"
            " and revoked_at is null and accepted_at is null returning id",
            (invite_id, p["id"]),
        )
        if not cur.fetchone():
            raise conflict("invite_not_pending")
        audit(cur, actor.account_id, p["id"], "invite.revoke", "invite", invite_id)
    return {"ok": True}
