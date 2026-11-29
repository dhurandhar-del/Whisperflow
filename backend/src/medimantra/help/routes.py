"""Urgent help. Touch entry is always available; a direct native call is
always offered. A configured automatic contact goes through a cancel
window, then an atomic claim, then the relay (simulated in demo). Only a
verified provider receipt can show 'connected'."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field

from ..common import RequestKey, own_profile
from ..config import settings
from ..db import actor_tx, audit, enqueue
from ..errors import APIError, conflict, not_found
from ..identity.service import Actor, current_actor

router = APIRouter(prefix="/v2/help", tags=["help"])


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    phone: str = Field(pattern=r"^\+?[0-9][0-9 ()-]{6,19}$")
    auto_contact: bool = False


def _contact_view(c: dict) -> dict:
    return {k: c[k] for k in ("id", "name", "phone", "auto_contact", "verified")}


@router.get("/contacts")
def list_contacts(actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select * from help_contacts where patient_id = %s order by created_at", (p["id"],))
        return {"contacts": [_contact_view(c) for c in cur.fetchall()], "simulated": settings().providers_simulated}


@router.post("/contacts", status_code=201)
def add_contact(body: ContactIn, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select count(*) as n from help_contacts where patient_id = %s", (p["id"],))
        if cur.fetchone()["n"] >= 5:
            raise APIError(422, "too_many_contacts")
        if body.auto_contact:
            cur.execute("update help_contacts set auto_contact = false where patient_id = %s", (p["id"],))
        # In the simulated build, a contact counts as verified once the patient
        # confirms it. A connected pilot verifies by a provider check instead.
        cur.execute(
            "insert into help_contacts (patient_id, name, phone, auto_contact, verified) values (%s,%s,%s,%s,%s) returning *",
            (p["id"], body.name.strip(), body.phone.strip(), body.auto_contact, settings().providers_simulated),
        )
        c = cur.fetchone()
        audit(cur, actor.account_id, p["id"], "help_contact.create", "help_contact", c["id"])
    return {"contact": _contact_view(c)}


@router.delete("/contacts/{contact_id}")
def delete_contact(contact_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select 1 from help_attempts where contact_id = %s limit 1", (contact_id,))
        if cur.fetchone():
            cur.execute("update help_contacts set auto_contact = false where id = %s and patient_id = %s returning id",
                        (contact_id, p["id"]))
        else:
            cur.execute("delete from help_contacts where id = %s and patient_id = %s returning id", (contact_id, p["id"]))
        if not cur.fetchone():
            raise not_found()
    return {"ok": True}


def _attempt_view(a: dict, c: dict | None = None) -> dict:
    v = {k: a[k] for k in ("id", "state", "cancel_deadline", "simulated", "created_at", "updated_at")}
    if c:
        v["recipient"] = {"name": c["name"], "phone": c["phone"]}
    return v


@router.post("/attempts", status_code=201)
def start_attempt(actor: Actor = Depends(current_actor), idempotency_key: str | None = Header(default=None)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        key = RequestKey(cur, actor, idempotency_key, "help.start", {})
        if key.existing:
            return key.existing
        cur.execute(
            "select * from help_contacts where patient_id = %s and auto_contact and verified limit 1", (p["id"],)
        )
        c = cur.fetchone()
        if not c:
            raise APIError(409, "no_auto_contact", detail={"native_call": True})
        cur.execute(
            "select * from help_attempts where contact_id = %s and state in ('scheduled','dispatching')"
            " and created_at > now() - make_interval(secs => %s) order by created_at desc limit 1",
            (c["id"], c["cooldown_seconds"]),
        )
        active = cur.fetchone()
        if active:
            return key.store({"attempt": _attempt_view(active, c), "native_call": {"phone": c["phone"]}})
        deadline = datetime.now(UTC) + timedelta(seconds=settings().help_cancel_seconds)
        cur.execute(
            "insert into help_attempts (patient_id, contact_id, cancel_deadline, simulated) values (%s,%s,%s,%s) returning *",
            (p["id"], c["id"], deadline, settings().providers_simulated),
        )
        a = cur.fetchone()
        enqueue(cur, "help_dispatch", f"help:{a['id']}", {"attempt_id": str(a["id"])}, p["id"],
                delay_seconds=settings().help_cancel_seconds)
        audit(cur, actor.account_id, p["id"], "help.schedule", "help_attempt", a["id"])
        return key.store({"attempt": _attempt_view(a, c), "native_call": {"phone": c["phone"]}})


@router.post("/attempts/{attempt_id}/cancel")
def cancel_attempt(attempt_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        # Cancellation wins only if it commits before the worker's dispatch claim.
        cur.execute(
            "update help_attempts set state = 'canceled', updated_at = now()"
            " where id = %s and patient_id = %s and state = 'scheduled' returning *",
            (attempt_id, p["id"]),
        )
        a = cur.fetchone()
        if not a:
            cur.execute("select * from help_attempts where id = %s and patient_id = %s", (attempt_id, p["id"]))
            cur_a = cur.fetchone()
            if not cur_a:
                raise not_found()
            raise conflict("already_dispatched", attempt=_attempt_view(cur_a))
        audit(cur, actor.account_id, p["id"], "help.cancel", "help_attempt", attempt_id)
    return {"attempt": _attempt_view(a)}


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute(
            "select a.*, c.name, c.phone from help_attempts a join help_contacts c on c.id = a.contact_id"
            " where a.id = %s and a.patient_id = %s",
            (attempt_id, p["id"]),
        )
        a = cur.fetchone()
        if not a:
            raise not_found()
    return {"attempt": _attempt_view(a, a), "native_call": {"phone": a["phone"]}}
