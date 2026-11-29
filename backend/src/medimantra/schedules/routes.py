"""Prescriptions, schedules, Today, dose history and dose events."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Header, Query, UploadFile
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, field_validator

from ..common import RequestKey, own_profile, readable_profile, scopes_for
from ..config import settings
from ..db import actor_tx, audit, enqueue
from ..errors import APIError, conflict, not_found
from ..identity.service import Actor, current_actor
from ..ratelimit import limit
from . import logic

router = APIRouter(prefix="/v2", tags=["schedules"])

IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic"}


class DraftItem(BaseModel):
    medicine_name: str = Field(min_length=1, max_length=120)
    dose_text: str = Field(default="", max_length=120)
    instructions: str = Field(default="", max_length=300)
    times: list[str] = Field(min_length=1, max_length=6)
    start_date: date | None = None
    duration_days: int | None = Field(default=None, ge=1, le=3650)
    uncertain_fields: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("times")
    @classmethod
    def _times(cls, v: list[str]) -> list[str]:
        v = sorted(set(v))
        if not all(logic.valid_time(t) for t in v):
            raise ValueError("times must be HH:MM")
        return v


class ManualDraft(BaseModel):
    items: list[DraftItem] = Field(min_length=1, max_length=20)


def _draft_view(d: dict) -> dict:
    return {k: d[k] for k in ("id", "source", "status", "revision", "items", "warnings", "error_code", "created_at")}


@router.post("/prescriptions/drafts", status_code=202)
async def upload_draft(image: UploadFile = File(...), actor: Actor = Depends(current_actor)):
    s = settings()
    if (image.content_type or "") not in IMAGE_TYPES:
        raise APIError(415, "unsupported_image_type")
    data = await image.read(s.max_image_bytes + 1)
    if len(data) > s.max_image_bytes:
        raise APIError(413, "image_too_large")
    if len(data) < 100:
        raise APIError(422, "image_empty")
    limit(actor.account_id, "scan", s.scans_per_hour, 3600)
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute(
            "insert into prescription_drafts (patient_id, created_by, source) values (%s,%s,'photo') returning *",
            (p["id"], actor.account_id),
        )
        d = cur.fetchone()
        cur.execute("insert into draft_images (draft_id, patient_id, mime_type, bytes) values (%s,%s,%s,%s)",
                    (d["id"], p["id"], image.content_type, data))
        enqueue(cur, "prescription_extract", f"extract:{d['id']}", {"draft_id": str(d["id"])}, p["id"])
        audit(cur, actor.account_id, p["id"], "draft.create", "prescription_draft", d["id"])
    return {"job_id": d["id"], "draft": _draft_view(d)}


@router.post("/prescriptions/drafts/manual", status_code=201)
def manual_draft(body: ManualDraft, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        items = [i.model_dump(mode="json") for i in body.items]
        warnings = logic.duplicate_warnings([dict(i, _from_draft=True) for i in items], logic.open_items(cur, p["id"]))
        cur.execute(
            "insert into prescription_drafts (patient_id, created_by, source, status, items, warnings)"
            " values (%s,%s,'manual','ready',%s,%s) returning *",
            (p["id"], actor.account_id, Jsonb(items), Jsonb(warnings)),
        )
        d = cur.fetchone()
    return {"job_id": d["id"], "draft": _draft_view(d)}


@router.get("/jobs/{job_id}")
def get_job(job_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        cur.execute("select * from prescription_drafts where id = %s", (job_id,))
        d = cur.fetchone()
        if not d:
            raise not_found()
        if d["status"] == "ready":
            p = own_profile(cur, actor)
            current = logic.open_items(cur, p["id"])
            d["warnings"] = [w for w in d["warnings"] if w.get("kind") != "possible_duplicate"] + logic.duplicate_warnings(
                [dict(i, _from_draft=True) for i in d["items"]], current
            )
    return {"job_id": d["id"], "status": d["status"], "draft": _draft_view(d)}


class Publish(BaseModel):
    draft_revision: int
    items: list[DraftItem] = Field(max_length=20)
    keep_item_ids: list[UUID] = Field(default_factory=list, max_length=40)


@router.post("/prescriptions/{draft_id}/publish")
def publish(draft_id: UUID, body: Publish, actor: Actor = Depends(current_actor),
            idempotency_key: str | None = Header(default=None)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        key = RequestKey(cur, actor, idempotency_key, f"publish:{draft_id}", body.model_dump(mode="json"))
        if key.existing:
            return key.existing
        cur.execute("select * from prescription_drafts where id = %s for update", (draft_id,))
        d = cur.fetchone()
        if not d:
            raise not_found()
        if d["status"] != "ready":
            raise conflict("draft_not_ready", status=d["status"])
        if d["revision"] != body.draft_revision:
            raise conflict("stale_revision", current_revision=d["revision"])
        if not body.items and not body.keep_item_ids:
            raise APIError(422, "empty_schedule")
        tz = ZoneInfo(p["time_zone"])
        now = datetime.now(tz)
        cur.execute("select * from schedule_versions where patient_id = %s and valid_to is null for update", (p["id"],))
        prev = cur.fetchone()
        kept: list[dict] = []
        if prev:
            cur.execute("select * from schedule_items where schedule_version_id = %s", (prev["id"],))
            prev_items = {r["id"]: r for r in cur.fetchall()}
            missing = [i for i in body.keep_item_ids if i not in prev_items]
            if missing:
                raise conflict("stale_schedule")
            kept = [prev_items[i] for i in body.keep_item_ids]
            cur.execute("update schedule_versions set valid_to = now() where id = %s", (prev["id"],))
            # Future, unrecorded doses from the old version no longer apply.
            cur.execute(
                "update dose_occurrences set state = 'canceled', revision = revision + 1"
                " where schedule_item_id = any(%s) and state = 'pending' and due_at > now()",
                (list(prev_items),),
            )
        elif body.keep_item_ids:
            raise conflict("stale_schedule")
        cur.execute("select coalesce(max(version_no), 0) + 1 as n from schedule_versions where patient_id = %s", (p["id"],))
        version_no = cur.fetchone()["n"]
        cur.execute(
            "insert into schedule_versions (patient_id, version_no, draft_id, published_by) values (%s,%s,%s,%s) returning *",
            (p["id"], version_no, draft_id, actor.account_id),
        )
        version = cur.fetchone()
        new_items = []
        for k in kept:
            new_items.append((k["stable_key"], k["medicine_name"], k["dose_text"], k["instructions"], k["times"],
                              k["start_date"], k["end_date"], "carried"))
        for it in body.items:
            start = it.start_date or now.date()
            end = start + timedelta(days=it.duration_days - 1) if it.duration_days else None
            new_items.append((None, it.medicine_name.strip(), it.dose_text.strip(), it.instructions.strip(), it.times,
                              start, end, d["source"]))
        items = []
        for row in new_items:
            cur.execute(
                "insert into schedule_items (schedule_version_id, patient_id, stable_key, medicine_name, dose_text,"
                " instructions, times, start_date, end_date, provenance)"
                " values (%s,%s,coalesce(%s, gen_random_uuid()),%s,%s,%s,%s,%s,%s,%s) returning *",
                (version["id"], p["id"], *row),
            )
            items.append(cur.fetchone())
        # Doses due more than the grace period before publication are not shown as missed.
        logic.materialize(cur, p, items, not_before=now - timedelta(minutes=settings().overdue_grace_minutes))
        cur.execute(
            "update prescription_drafts set status = 'published', reviewed_by = %s, reviewed_at = now(),"
            " revision = revision + 1, items = %s where id = %s",
            (actor.account_id, Jsonb([i.model_dump(mode="json") for i in body.items]), draft_id),
        )
        enqueue(cur, "schedule_projection", f"project:{version['id']}", {"schedule_version_id": str(version["id"])}, p["id"])
        audit(cur, actor.account_id, p["id"], "schedule.publish", "schedule_version", version["id"])
        result = {"schedule_version": {"id": version["id"], "version_no": version_no, "item_count": len(items)}}
        return key.store(result)


@router.get("/schedule")
def current_schedule(patient_id: UUID | None = None, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p, owner = readable_profile(cur, actor, patient_id)
        if not owner and not scopes_for(cur, actor, p["id"]) & {"schedule", "doses"}:
            raise not_found()
        cur.execute("select id, version_no, valid_from from schedule_versions where patient_id = %s and valid_to is null", (p["id"],))
        version = cur.fetchone()
        items = logic.open_items(cur, p["id"])
    return {
        "version": version,
        "items": [
            {k: i[k] for k in ("id", "medicine_name", "dose_text", "instructions", "times", "start_date", "end_date", "provenance")}
            for i in items
        ],
    }


def _ensure_window(cur, p: dict) -> None:
    """Top up the occurrence window only when it runs short (the worker
    normally keeps it full); most reads write nothing."""
    today = datetime.now(ZoneInfo(p["time_zone"])).date()
    cur.execute(
        "select id, valid_from from schedule_versions where patient_id = %s and valid_to is null"
        " and coalesce(materialized_through, '-infinity'::date) < %s",
        (p["id"], today + timedelta(days=1)),
    )
    v = cur.fetchone()
    if v:
        items = logic.open_items(cur, p["id"])
        logic.materialize(cur, p, items, not_before=v["valid_from"] - timedelta(minutes=settings().overdue_grace_minutes))


@router.get("/today")
def today(patient_id: UUID | None = None, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p, owner = readable_profile(cur, actor, patient_id)
        if owner:
            _ensure_window(cur, p)
        elif "doses" not in scopes_for(cur, actor, p["id"]):
            raise not_found()
        tz = ZoneInfo(p["time_zone"])
        now = datetime.now(tz)
        cur.execute(
            "select * from dose_occurrences where patient_id = %s and local_date = %s and state <> 'canceled'"
            " order by due_at, label_name",
            (p["id"], now.date()),
        )
        items = [logic.occurrence_view(o, now) for o in cur.fetchall()]
        cur.execute(
            "select * from dose_occurrences where patient_id = %s and state = 'pending' and due_at > %s"
            " order by due_at limit 1",
            (p["id"], now - timedelta(minutes=settings().overdue_grace_minutes)),
        )
        nxt = cur.fetchone()
    counts = {s: sum(1 for i in items if i["status"] == s) for s in ("recorded", "skipped", "upcoming", "due", "overdue")}
    return {
        "patient": {"id": p["id"], "display_name": p["display_name"], "locale": p["locale"], "time_zone": p["time_zone"]},
        "is_owner": owner,
        "local_date": now.date(),
        "refreshed_at": datetime.now(tz),
        "items": items,
        "counts": counts,
        "next": logic.occurrence_view(nxt, now) if nxt else None,
    }


@router.get("/doses")
def dose_history(
    from_: date = Query(alias="from"), to: date = Query(), patient_id: UUID | None = None,
    actor: Actor = Depends(current_actor),
):
    if to < from_ or (to - from_).days > 31:
        raise APIError(422, "invalid_range")
    with actor_tx(actor.account_id) as cur:
        p, owner = readable_profile(cur, actor, patient_id)
        if not owner and "doses" not in scopes_for(cur, actor, p["id"]):
            raise not_found()
        now = datetime.now(ZoneInfo(p["time_zone"]))
        cur.execute(
            "select * from dose_occurrences where patient_id = %s and local_date between %s and %s"
            " and state <> 'canceled' order by due_at",
            (p["id"], from_, to),
        )
        rows = [logic.occurrence_view(o, now) for o in cur.fetchall()]
    days: dict[str, dict] = {}
    d = from_
    while d <= to:
        days[str(d)] = {"date": d, "recorded": 0, "skipped": 0, "overdue": 0, "upcoming": 0, "due": 0}
        d += timedelta(days=1)
    for r in rows:
        days[str(r["local_date"])][r["status"]] += 1
    return {"days": list(days.values()), "entries": rows}


class DoseEvent(BaseModel):
    kind: Literal["taken", "skipped", "undo"]
    expected_revision: int


@router.post("/doses/{occurrence_id}/events")
def dose_event(occurrence_id: UUID, body: DoseEvent, actor: Actor = Depends(current_actor),
               idempotency_key: str | None = Header(default=None)):
    with actor_tx(actor.account_id) as cur:
        key = RequestKey(cur, actor, idempotency_key, f"dose:{occurrence_id}", body.model_dump())
        if key.existing:
            return key.existing
        result = logic.apply_dose_event(cur, actor.account_id, occurrence_id, body.kind, body.expected_revision, "touch")
        return key.store(result)
