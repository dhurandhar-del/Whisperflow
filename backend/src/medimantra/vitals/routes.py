"""GET/POST /v2/vitals and DELETE /v2/vitals/{id}."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel

from ..common import RequestKey, own_profile, readable_profile, scopes_for
from ..db import actor_tx, audit
from ..errors import APIError, conflict, not_found
from ..identity.service import Actor, current_actor
from . import store
from .parse import Reading

router = APIRouter(prefix="/v2/vitals", tags=["vitals"])

MAX_AGE_DAYS = 30


@router.get("")
def list_vitals(
    patient_id: UUID | None = None, kind: Literal["bp", "sugar", "pulse", "weight"] | None = None,
    from_: date | None = Query(default=None, alias="from"), to: date | None = None,
    actor: Actor = Depends(current_actor),
):
    with actor_tx(actor.account_id) as cur:
        p, owner = readable_profile(cur, actor, patient_id)
        if not owner and "vitals" not in scopes_for(cur, actor, p["id"]):
            raise not_found()
        today = datetime.now(ZoneInfo(p["time_zone"])).date()
        to = to or today
        frm = from_ or to - timedelta(days=29)
        if frm > to or (to - frm).days > 92:
            raise APIError(422, "invalid_range")
        return {
            "readings": store.list_readings(cur, p["id"], kind, frm, to),
            "targets": store.targets(cur, p["id"]),
            "is_owner": owner,
            "range": {"from": frm, "to": to},
        }


class VitalIn(BaseModel):
    kind: Literal["bp", "sugar", "pulse", "weight"]
    value: float
    value2: float | None = None
    context: Literal["fasting", "after_food", "random"] | None = None
    measured_at: datetime | None = None
    source: Literal["typed", "voice"] = "typed"


@router.post("", status_code=201)
def add_vital(body: VitalIn, actor: Actor = Depends(current_actor), idempotency_key: str | None = Header(default=None)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        key = RequestKey(cur, actor, idempotency_key, "vital.create", body.model_dump(mode="json"))
        if key.existing:
            return key.existing
        now = datetime.now(ZoneInfo(p["time_zone"]))
        when = body.measured_at or now
        if when.tzinfo is None:
            when = when.replace(tzinfo=ZoneInfo(p["time_zone"]))
        if when > now + timedelta(minutes=5):
            raise APIError(422, "measured_in_future")
        if when < now - timedelta(days=MAX_AGE_DAYS):
            raise APIError(422, "measured_too_old")
        context = (body.context or "random") if body.kind == "sugar" else None
        reading = store.insert_reading(cur, actor.account_id, p, Reading(body.kind, body.value, body.value2, context),
                                       body.source, when)
        audit(cur, actor.account_id, p["id"], "vital.create", "vital_reading", reading["id"])
        return key.store({"reading": reading})


@router.delete("/{reading_id}")
def delete_vital(reading_id: UUID, expected_revision: int, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select revision, source from vital_readings where id = %s and patient_id = %s and deleted_at is null"
                    " for update", (reading_id, p["id"]))
        r = cur.fetchone()
        if not r:
            raise not_found()
        if r["source"] == "note":
            # Edit or delete the note instead; the reading follows its text.
            raise conflict("reading_from_note")
        if r["revision"] != expected_revision:
            raise conflict("stale_revision", current_revision=r["revision"])
        cur.execute("update vital_readings set deleted_at = now(), revision = revision + 1 where id = %s", (reading_id,))
        audit(cur, actor.account_id, p["id"], "vital.delete", "vital_reading", reading_id)
    return {"ok": True}
