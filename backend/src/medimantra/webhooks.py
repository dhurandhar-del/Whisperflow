"""Provider callbacks. The signature is checked over the raw body before
anything is parsed; events are deduplicated by provider event ID; status
never regresses when callbacks arrive out of order."""

from __future__ import annotations

import hashlib
import hmac
import json
import time

from fastapi import APIRouter, Request
from psycopg.types.json import Jsonb

from .config import settings
from .db import worker_tx
from .errors import APIError

router = APIRouter(prefix="/v2/webhooks", tags=["webhooks"])
PROVIDERS = {"sim-consult", "sim-call"}


def sign(body: bytes, ts: int) -> str:
    return hmac.new(settings().webhook_secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


def verify(request_body: bytes, ts_header: str | None, sig_header: str | None) -> None:
    if not ts_header or not sig_header or not ts_header.isdigit():
        raise APIError(401, "invalid_signature")
    if abs(time.time() - int(ts_header)) > 300:
        raise APIError(401, "stale_signature")
    if not hmac.compare_digest(sign(request_body, int(ts_header)), sig_header):
        raise APIError(401, "invalid_signature")


@router.post("/{provider}")
async def webhook(provider: str, request: Request):
    if provider not in PROVIDERS:
        raise APIError(404, "not_found")
    raw = await request.body()
    if len(raw) > 16384:
        raise APIError(413, "request_too_large")
    verify(raw, request.headers.get("x-mm-timestamp"), request.headers.get("x-mm-signature"))
    try:
        event = json.loads(raw)
        event_id, kind, ref, status = event["id"], event["type"], event["provider_ref"], event["status"]
    except (ValueError, KeyError) as e:
        raise APIError(422, "invalid_event") from e
    with worker_tx() as cur:
        cur.execute(
            "insert into delivery_receipts (provider, provider_event_id, kind, payload) values (%s,%s,%s,%s)"
            " on conflict do nothing returning id",
            (provider, str(event_id), kind, Jsonb(event)),
        )
        if cur.fetchone() is None:
            return {"ok": True, "duplicate": True}
        if provider == "sim-consult" and kind == "booking.status" and status in ("confirmed", "failed", "canceled"):
            # Only a requested booking can move; terminal states never regress.
            cur.execute(
                "update appointments set status = %s, status_rank = 1, updated_at = now()"
                " where provider_ref = %s and status = 'requested' returning id, patient_id",
                (status, ref),
            )
            row = cur.fetchone()
            if row:
                cur.execute("insert into audit_events (patient_id, action, resource_kind, resource_id) values (%s,%s,'appointment',%s)",
                            (row["patient_id"], f"visit.{status}", row["id"]))
        elif provider == "sim-call" and kind == "call.status" and status in ("connected", "failed"):
            cur.execute(
                "update help_attempts set state = %s, updated_at = now()"
                " where provider_ref = %s and state in ('dispatching', 'unknown') returning id",
                (status, ref),
            )
    return {"ok": True}
