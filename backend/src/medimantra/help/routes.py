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
from ..providers import calls, connect, twilio_calls
from ..ratelimit import client as redis_client
from ..ratelimit import limit

router = APIRouter(prefix="/v2/help", tags=["help"])


def calls_simulated() -> bool:
    """Calls are simulated unless a real call provider (Twilio or Amazon Connect) is configured."""
    return settings().providers_simulated and not calls.real()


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
        cur.execute("select * from help_contacts where patient_id = %s and removed_at is null order by created_at", (p["id"],))
        return {"contacts": [_contact_view(c) for c in cur.fetchall()], "simulated": calls_simulated(),
                "web_calling": calls.web_enabled()}


@router.post("/contacts", status_code=201)
def add_contact(body: ContactIn, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select count(*) as n from help_contacts where patient_id = %s and removed_at is null", (p["id"],))
        if cur.fetchone()["n"] >= 5:
            raise APIError(422, "too_many_contacts")
        if body.auto_contact:
            cur.execute("update help_contacts set auto_contact = false where patient_id = %s", (p["id"],))
        # In the simulated build, a contact counts as verified once the patient
        # confirms it. A connected pilot verifies by a provider check instead.
        cur.execute(
            "insert into help_contacts (patient_id, name, phone, auto_contact, verified) values (%s,%s,%s,%s,%s) returning *",
            (p["id"], body.name.strip(), body.phone.strip(), body.auto_contact, settings().providers_simulated or calls.real()),
        )
        c = cur.fetchone()
        audit(cur, actor.account_id, p["id"], "help_contact.create", "help_contact", c["id"])
    return {"contact": _contact_view(c)}


@router.delete("/contacts/{contact_id}")
def delete_contact(contact_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        # Contacts that past calls refer to are hidden, not deleted, so the call
        # history keeps its names; they can no longer be called.
        cur.execute("select exists (select 1 from help_attempts where contact_id = %s)"
                    " or exists (select 1 from help_relays where contact_id = %s) as used", (contact_id, contact_id))
        if cur.fetchone()["used"]:
            cur.execute("update help_contacts set auto_contact = false, removed_at = now()"
                        " where id = %s and patient_id = %s and removed_at is null returning id", (contact_id, p["id"]))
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
            "select * from help_contacts where patient_id = %s and auto_contact and verified and removed_at is null limit 1",
            (p["id"],)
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
            (p["id"], c["id"], deadline, calls_simulated()),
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


# ---------------------------------------------------------------------
# Web calls: the patient calls a help contact from the browser, with no
# phone, through Amazon Connect. The destination always comes from the
# patient's own saved contacts; the browser only names which contact.
# ---------------------------------------------------------------------

WEB_CALL_TTL = 2 * 3600


class WebCallIn(BaseModel):
    contact_id: UUID


@router.post("/web-calls", status_code=201)
def start_web_call(body: WebCallIn, actor: Actor = Depends(current_actor), idempotency_key: str | None = Header(default=None)):
    if not calls.web_enabled():
        raise APIError(503, "web_call_unavailable", detail={"native_call": True})
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select * from help_contacts where id = %s and patient_id = %s and removed_at is null",
                    (body.contact_id, p["id"]))
        c = cur.fetchone()
        if not c:
            raise not_found()
        key = RequestKey(cur, actor, idempotency_key, "help.web_call", {"contact_id": str(body.contact_id)})
        if key.existing:
            return key.existing
        limit(actor.account_id, "web_call", settings().web_calls_per_hour, 3600)
        if calls.provider() == "twilio":
            # The browser dials through Twilio; our webhook picks the number.
            return key.store({"provider": "twilio", "token": twilio_calls.access_token(actor.account_id),
                              "params": {"contact_id": str(c["id"])}, "recipient": {"name": c["name"]}})
        try:
            call = connect.start_web_call(key.key, p["display_name"], c["name"], c["phone"])
        except APIError:
            raise
        except Exception as e:
            raise APIError(503, "web_call_unavailable", retryable=True, detail={"native_call": True}) from e
        audit(cur, actor.account_id, p["id"], "help.web_call", "help_contact", c["id"])
        # Remember who owns the call, so only they can hang it up.
        redis_client().set(f"webcall:{call['contact_id']}", str(actor.account_id), ex=WEB_CALL_TTL)
        return key.store({"provider": "connect", "call": call, "recipient": {"name": c["name"]}})


@router.post("/web-calls/{contact_id}/end")
def end_web_call(contact_id: str, actor: Actor = Depends(current_actor)):
    owner = redis_client().get(f"webcall:{contact_id}")
    owner = owner.decode() if isinstance(owner, bytes) else owner
    if owner != str(actor.account_id):
        raise not_found()
    connect.end_contact(contact_id)
    redis_client().delete(f"webcall:{contact_id}")
    return {"ok": True}


# ---------------------------------------------------------------------
# Relay calls ("Call Ravi, I'm having a diabetes issue"), started by voice.
# ---------------------------------------------------------------------

RELAY_FIELDS = ("id", "state", "issue", "response_text", "response_status", "response_at", "simulated", "created_at",
                "updated_at")


def relay_view(r: dict, contact_name: str) -> dict:
    return {k: r[k] for k in RELAY_FIELDS} | {"contact": {"id": r["contact_id"], "name": contact_name}}


@router.get("/relays")
def list_relays(actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select r.*, c.name as contact_name from help_relays r join help_contacts c on c.id = r.contact_id"
                    " where r.patient_id = %s order by r.created_at desc limit 10", (p["id"],))
        return {"relays": [relay_view(r, r["contact_name"]) for r in cur.fetchall()]}


@router.get("/relays/{relay_id}")
def get_relay(relay_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select r.*, c.name as contact_name from help_relays r join help_contacts c on c.id = r.contact_id"
                    " where r.id = %s and r.patient_id = %s", (relay_id, p["id"]))
        r = cur.fetchone()
        if not r:
            raise not_found()
    return {"relay": relay_view(r, r["contact_name"])}



@router.post("/relays/{relay_id}/announce")
def announce_relay(relay_id: UUID, actor: Actor = Depends(current_actor)):
    """The finished call's outcome as a short spoken sentence for the patient
    ("Ravi is on the way. He said: …"), through the private speech path."""
    from ..voice import replies
    from ..voice.service import store_turn

    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select r.*, c.name as contact_name from help_relays r join help_contacts c on c.id = r.contact_id"
                    " where r.id = %s and r.patient_id = %s", (relay_id, p["id"]))
        r = cur.fetchone()
        if not r:
            raise not_found()
        if r["state"] not in ("responded", "no_answer", "failed", "answered"):
            raise conflict("relay_in_progress")
        name = r["contact_name"].split(" (")[0]
        text = replies.relay_text(p["locale"], r["state"], r["response_status"], name, r["response_text"])
        turn_id = store_turn(cur, actor.account_id, p["id"], p["locale"], text)
    return {"display_text": text, "speech_url": f"/v2/voice/turns/{turn_id}/speech"}
