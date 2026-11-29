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
from ..db import actor_tx, audit
from ..providers import twilio_calls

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
            " join patient_profiles p on p.id = c.patient_id where c.id = %s and p.account_id = %s",
            (contact_id, account_id),
        )
        row = cur.fetchone()
        if not row:
            return _xml(twilio_calls.reject_twiml())
        audit(cur, account_id, row["patient_id"], "help.web_call", "help_contact", row["id"])
    return _xml(twilio_calls.dial_twiml(row["name"], row["phone"]))
