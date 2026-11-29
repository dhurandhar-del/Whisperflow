"""Twilio Voice webhook: Twilio asks what to do with a browser call.

POST /v2/webhooks/twilio/voice is the TwiML App's Voice URL. The request
must carry a valid X-Twilio-Signature. The caller identity comes from the
Access Token we issued (client:mm-<account>), and the number is read from
that patient's own help contacts; the browser only names the contact."""

from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import Response

from ..config import settings
from ..db import actor_tx, audit, worker_tx
from ..providers import twilio_calls
from . import relay

router = APIRouter(prefix="/v2/webhooks/twilio", tags=["webhooks"])
log = logging.getLogger("medimantra.twilio")


def _xml(body: str, status: int = 200) -> Response:
    return Response(body, status_code=status, media_type="application/xml", headers={"Cache-Control": "no-store"})


@router.post("/voice")
async def voice(request: Request):
    if not twilio_calls.web_enabled():
        return _xml(twilio_calls.reject_twiml(), 404)
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    url = settings().twilio_voice_url or str(request.url)
    if not twilio_calls.valid_signature(url, params, request.headers.get("x-twilio-signature", "")):
        log.warning("twilio voice webhook: bad signature")
        return _xml(twilio_calls.reject_twiml(), 403)
    account = twilio_calls.account_from_identity(params.get("From") or params.get("Caller") or "")
    try:
        account_id, contact_id = UUID(account or ""), UUID(params.get("contact_id", ""))
    except ValueError:
        return _xml(twilio_calls.reject_twiml())
    with actor_tx(account_id) as cur:
        cur.execute(
            "select c.id, c.name, c.phone, p.id as patient_id from help_contacts c"
            " join patient_profiles p on p.id = c.patient_id where c.id = %s and p.account_id = %s and c.removed_at is null",
            (contact_id, account_id),
        )
        row = cur.fetchone()
        if not row:
            return _xml(twilio_calls.reject_twiml())
        audit(cur, account_id, row["patient_id"], "help.web_call", "help_contact", row["id"])
    return _xml(twilio_calls.dial_twiml(row["name"], row["phone"]))


# ---------------------------------------------------------------------
# Relay calls: the contact's spoken answer and the call's status.
# Both URLs are exactly the ones we gave Twilio, so the signature check
# uses them as-is.
# ---------------------------------------------------------------------


def _relay_row(cur, relay_id: UUID) -> dict | None:
    cur.execute("select r.*, p.display_name from help_relays r join patient_profiles p on p.id = r.patient_id"
                " where r.id = %s", (relay_id,))
    return cur.fetchone()


def _candidate_urls(request: Request, configured: str) -> list[str]:
    """The URL Twilio signed: normally the one we gave it; also the URL as
    received (and as rebuilt from proxy headers), in case a proxy rewrote it."""
    seen = [configured, str(request.url), str(request.url.replace(scheme="https"))]
    host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    proto = request.headers.get("x-forwarded-proto", "https")
    if host:
        query = f"?{request.url.query}" if request.url.query else ""
        seen.append(f"{proto}://{host}{request.url.path}{query}")
    return list(dict.fromkeys(seen))


def _call_is_ours(params: dict, expected_sid: str | None, expected_to: str | None) -> bool:
    """For requests Twilio sends without a signature (trial accounts): genuine
    only if it names our account and the exact call we placed for this
    record. If that call id is not stored yet, ask Twilio's API whether the
    call is ours and goes to the expected number."""
    sid = params.get("CallSid", "")
    if not sid or params.get("AccountSid") != settings().twilio_account_sid:
        return False
    if expected_sid:
        return sid == expected_sid
    if not expected_to:
        return False
    try:
        call = twilio_calls.client().calls(sid).fetch()
    except Exception:  # noqa: BLE001 - unknown call or Twilio unreachable: refuse
        return False
    return call.account_sid == settings().twilio_account_sid and call.to == twilio_calls.e164(expected_to)


async def _verified_form(request: Request, url: str, expected_sid: str | None, expected_to: str | None) -> dict | None:
    """Signed requests must carry a valid signature. Unsigned ones (trial
    accounts) must match this exact call; see _call_is_ours."""
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    signature = request.headers.get("x-twilio-signature", "")
    if signature:
        if any(twilio_calls.valid_signature(u, params, signature) for u in _candidate_urls(request, url)):
            return params
    elif _call_is_ours(params, expected_sid, expected_to):
        return params
    # Diagnostics without values.
    log.warning("twilio webhook refused; signed=%s fields=%s", bool(signature), sorted(params))
    return None


async def _signed_form(request: Request, relay_id: UUID, kind: str) -> dict | None:
    with worker_tx() as cur:
        cur.execute("select r.provider_ref, c.phone from help_relays r join help_contacts c on c.id = r.contact_id"
                    " where r.id = %s", (relay_id,))
        row = cur.fetchone() or {}
    return await _verified_form(request, twilio_calls.relay_url(relay_id, kind), row.get("provider_ref"), row.get("phone"))


@router.post("/relay/{relay_id}/twiml")
async def relay_script(relay_id: UUID, request: Request):
    """Twilio fetches what to say on a relay call: the patient's message,
    then listen for the contact's spoken answer."""
    params = await _signed_form(request, relay_id, "twiml")
    if params is None:
        return _xml(twilio_calls.reject_twiml(), 403)
    with worker_tx() as cur:
        r = _relay_row(cur, relay_id)
        if r:
            cur.execute("select name from help_contacts where id = %s", (r["contact_id"],))
            contact = cur.fetchone()
    if not r:
        return _xml(twilio_calls.reject_twiml())
    first = r["display_name"].split(" ")[0]
    lines = relay.spoken_message(r["locale"], r["display_name"], contact["name"], r["issue"])
    return _xml(twilio_calls.relay_twiml(relay_id, r["locale"], lines, relay.script(r["locale"], "no_reply", patient=first)))


@router.post("/alert/{attempt_id}/twiml")
async def alert_script(attempt_id: UUID, request: Request):
    """Twilio fetches the Get help alert message."""
    with worker_tx() as cur:
        cur.execute("select a.provider_ref, c.phone from help_attempts a join help_contacts c on c.id = a.contact_id"
                    " where a.id = %s", (attempt_id,))
        row = cur.fetchone() or {}
    if await _verified_form(request, twilio_calls.alert_url(attempt_id), row.get("provider_ref"), row.get("phone")) is None:
        return _xml(twilio_calls.reject_twiml(), 403)
    with worker_tx() as cur:
        cur.execute("select p.display_name from help_attempts a join patient_profiles p on p.id = a.patient_id"
                    " where a.id = %s", (attempt_id,))
        row = cur.fetchone()
    if not row:
        return _xml(twilio_calls.reject_twiml())
    return _xml(twilio_calls.alert_twiml(row["display_name"]))


@router.post("/relay/{relay_id}/reply")
async def relay_reply(relay_id: UUID, request: Request):
    params = await _signed_form(request, relay_id, "reply")
    if params is None:
        return _xml(twilio_calls.reject_twiml(), 403)
    said = (params.get("SpeechResult") or "").strip()[:1000]
    with worker_tx() as cur:
        r = _relay_row(cur, relay_id)
        if not r:
            return _xml(twilio_calls.reject_twiml())
        first = r["display_name"].split(" ")[0]
        if not said:
            cur.execute("update help_relays set state = 'answered', updated_at = now() where id = %s and state = 'calling'",
                        (relay_id,))
            return _xml(twilio_calls.say_twiml(r["locale"], relay.script(r["locale"], "no_reply", patient=first)))
        cur.execute(
            "update help_relays set state = 'responded', response_text = %s, response_status = %s, response_at = now(),"
            " updated_at = now() where id = %s",
            (said, relay.classify_reply_smart(said), relay_id),
        )
        cur.execute("insert into audit_events (patient_id, action, resource_kind, resource_id) values (%s, 'relay.responded',"
                    " 'help_relay', %s)", (r["patient_id"], relay_id))
    return _xml(twilio_calls.say_twiml(r["locale"], relay.script(r["locale"], "thanks", patient=first)))


@router.post("/relay/{relay_id}/status")
async def relay_status(relay_id: UUID, request: Request):
    params = await _signed_form(request, relay_id, "status")
    if params is None:
        return Response(status_code=403)
    status = params.get("CallStatus", "")
    new = {"in-progress": "answered", "completed": "answered", "busy": "no_answer", "no-answer": "no_answer",
           "failed": "failed", "canceled": "failed"}.get(status)
    if new:
        with worker_tx() as cur:
            # Never move backwards: a recorded reply stays recorded.
            cur.execute("update help_relays set state = %s, updated_at = now() where id = %s and state = 'calling'",
                        (new, relay_id))
    return Response(status_code=204)
