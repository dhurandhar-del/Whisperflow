"""Doctor preparation and teleconsultation (simulated providers).

Booking reserves the slot inside a transaction (one active reservation per
slot), captures the patient-approved packet snapshot in the same
transaction, then asks the provider through the outbox. Status only moves
forward: requested -> confirmed | declined | failed | canceled.

A doctor with an account approves or declines each request from their
calendar (with the patient's optional note). Providers without an account
are asked through the simulated consultation provider instead.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import psycopg
from fastapi import APIRouter, Depends, Header, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from ..common import RequestKey, own_profile, payload_hash
from ..db import actor_tx, audit, enqueue
from ..errors import APIError, conflict, not_found
from ..health.routes import dose_days
from ..identity.service import Actor, current_actor
from ..vitals import store as vitals_store

router = APIRouter(prefix="/v2/visits", tags=["visits"])

RANK = {"requested": 0, "canceled": 1, "failed": 1, "confirmed": 1, "declined": 1}
OPEN = ("s.starts_at > now() + interval '30 minutes' and s.starts_at < now() + interval '10 days'"
        " and pr.verified and not mm.slot_reserved(s.id)")


@router.get("/doctors")
def doctors(actor: Actor = Depends(current_actor)):
    """Every verified doctor, with how many times are free and the next one."""
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute(
            "select pr.id, pr.display_name, pr.specialty, pr.simulated,"
            f" count(s.id) filter (where {OPEN}) as open_slots,"
            f" min(s.starts_at) filter (where {OPEN}) as next_open"
            " from providers pr left join visit_slots s on s.provider_id = pr.id"
            " where pr.verified group by pr.id order by next_open nulls last, pr.display_name"
        )
        return {"time_zone": p["time_zone"], "doctors": cur.fetchall()}


@router.get("/slots")
def slots(actor: Actor = Depends(current_actor), provider_id: UUID | None = Query(default=None)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        if provider_id:
            # One doctor's free times for the next ten days.
            cur.execute(
                "select s.id, s.starts_at, s.ends_at, pr.id as provider_id, pr.display_name, pr.specialty, pr.simulated"
                f" from visit_slots s join providers pr on pr.id = s.provider_id where pr.id = %s and {OPEN}"
                " order by s.starts_at limit 300",
                (provider_id,),
            )
            return {"time_zone": p["time_zone"], "slots": cur.fetchall()}
        # Up to 24 open slots per doctor, so one busy calendar never hides another.
        cur.execute(
            "select id, starts_at, ends_at, provider_id, display_name, specialty, simulated from ("
            " select s.id, s.starts_at, s.ends_at, pr.id as provider_id, pr.display_name, pr.specialty, pr.simulated,"
            "  row_number() over (partition by pr.id order by s.starts_at) as rn"
            " from visit_slots s join providers pr on pr.id = s.provider_id"
            " where s.starts_at > now() + interval '30 minutes' and s.starts_at < now() + interval '10 days'"
            " and pr.verified"
            " and not mm.slot_reserved(s.id)"
            ") open_slots where rn <= 24 order by starts_at limit 96"
        )
        rows = cur.fetchall()
    return {"time_zone": p["time_zone"], "slots": rows}


def build_preview(cur, patient_id, note_ids: list[UUID], include_schedule: bool, include_doses: bool, tz: str,
                  include_vitals: bool = False) -> dict:
    """The exact records a clinician would see, with their revisions."""
    cur.execute("select id, display_name, time_zone, locale, birth_year from patient_profiles where id = %s", (patient_id,))
    prof = cur.fetchone()
    today = datetime.now(ZoneInfo(tz)).date()
    age = today.year - prof["birth_year"] if prof["birth_year"] else None
    snap: dict = {"patient": {k: prof[k] for k in ("display_name", "time_zone", "locale")} | {"age": age},
                  "notes": [], "schedule": [], "dose_summary": None, "dose_days": [], "vitals": []}
    if note_ids:
        cur.execute(
            "select id, observed_on, body, revision, source from health_notes"
            " where patient_id = %s and id = any(%s) and deleted_at is null order by observed_on desc",
            (patient_id, note_ids),
        )
        snap["notes"] = cur.fetchall()
        if len(snap["notes"]) != len(set(note_ids)):
            raise conflict("records_changed")
    if include_schedule:
        cur.execute(
            "select i.id, i.medicine_name, i.dose_text, i.instructions, i.times, i.provenance, v.version_no, v.valid_from"
            " from schedule_items i join schedule_versions v on v.id = i.schedule_version_id"
            " where v.patient_id = %s and v.valid_to is null order by i.medicine_name",
            (patient_id,),
        )
        snap["schedule"] = cur.fetchall()
    if include_doses:
        today = datetime.now(ZoneInfo(tz)).date()
        cur.execute(
            "select count(*) filter (where state = 'taken') as recorded, count(*) filter (where state = 'skipped') as skipped,"
            " count(*) filter (where state = 'pending' and due_at < now()) as no_entry"
            " from dose_occurrences where patient_id = %s and local_date between %s and %s and state <> 'canceled'",
            (patient_id, today - timedelta(days=13), today),
        )
        snap["dose_summary"] = {"from": today - timedelta(days=13), "to": today, **cur.fetchone(),
                                "note": "self_reported"}
        # Whole past days only, so the snapshot does not change hour by hour.
        snap["dose_days"] = dose_days(cur, prof, today - timedelta(days=7), today - timedelta(days=1))["days"]
    if include_vitals:
        snap["vitals"] = [
            {k: r[k] for k in ("id", "kind", "value", "value2", "context", "local_date", "source", "revision")}
            for r in vitals_store.list_readings(cur, patient_id, None, today - timedelta(days=13), today)
        ]
    return snap


class PreviewIn(BaseModel):
    note_ids: list[UUID] = Field(default_factory=list, max_length=30)
    include_schedule: bool = True
    include_doses: bool = True
    include_vitals: bool = True


@router.post("/preview")
def preview(body: PreviewIn, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        snap = build_preview(cur, p["id"], body.note_ids, body.include_schedule, body.include_doses, p["time_zone"],
                             body.include_vitals)
    import json

    snap_json = json.loads(json.dumps(snap, default=str))
    return {"preview": snap_json, "preview_hash": payload_hash(snap_json)}


class BookIn(PreviewIn):
    slot_id: UUID
    preview_hash: str = Field(min_length=10, max_length=100)
    note: str | None = Field(default=None, max_length=500)


@router.post("", status_code=201)
def book(body: BookIn, actor: Actor = Depends(current_actor), idempotency_key: str | None = Header(default=None)):
    import json

    try:
        with actor_tx(actor.account_id) as cur:
            p = own_profile(cur, actor)
            key = RequestKey(cur, actor, idempotency_key, "visit.book", body.model_dump(mode="json"))
            if key.existing:
                return key.existing
            snap = json.loads(json.dumps(
                build_preview(cur, p["id"], body.note_ids, body.include_schedule, body.include_doses, p["time_zone"],
                              body.include_vitals),
                default=str))
            if payload_hash(snap) != body.preview_hash:
                # Material change since the patient approved: require a fresh preview.
                raise conflict("preview_stale", preview=snap, preview_hash=payload_hash(snap))
            cur.execute(
                "select s.*, pr.account_id as clinician_account, pr.verified from visit_slots s"
                " join providers pr on pr.id = s.provider_id where s.id = %s",
                (body.slot_id,),
            )
            slot = cur.fetchone()
            if not slot or not slot["verified"] or slot["starts_at"] <= datetime.now(UTC):
                raise not_found("slot_not_found")
            cur.execute(
                "insert into appointments (patient_id, slot_id, provider_id, patient_note) values (%s,%s,%s,%s)"
                " returning *",
                (p["id"], slot["id"], slot["provider_id"], (body.note or "").strip() or None),
            )
            appt = cur.fetchone()
            cur.execute(
                "insert into visit_packets (appointment_id, patient_id, audience_account, expires_at, snapshot)"
                " values (%s,%s,%s,%s,%s) returning id, expires_at",
                (appt["id"], p["id"], slot["clinician_account"], slot["ends_at"] + timedelta(days=2), Jsonb(snap)),
            )
            packet = cur.fetchone()
            for n in snap["notes"]:
                cur.execute("insert into packet_items (packet_id, kind, record_id, revision) values (%s,'note',%s,%s)",
                            (packet["id"], n["id"], n["revision"]))
            for i in snap["schedule"]:
                cur.execute("insert into packet_items (packet_id, kind, record_id, revision) values (%s,'schedule_item',%s,null)",
                            (packet["id"], i["id"]))
            for v in snap["vitals"]:
                cur.execute("insert into packet_items (packet_id, kind, record_id, revision) values (%s,'vital',%s,%s)",
                            (packet["id"], v["id"], v["revision"]))
            if not slot["clinician_account"]:
                # No doctor login to approve it: ask the consultation provider.
                enqueue(cur, "visit_book", f"book:{appt['id']}", {"appointment_id": str(appt["id"])}, p["id"])
            audit(cur, actor.account_id, p["id"], "visit.request", "appointment", appt["id"])
            return key.store({"appointment": _view(appt, slot), "packet_id": packet["id"]})
    except psycopg.errors.UniqueViolation as e:
        if "appointments_one_active_per_slot" in str(e):
            with actor_tx(actor.account_id) as cur:
                cur.execute("select provider_id from visit_slots where id = %s", (body.slot_id,))
                prov = cur.fetchone()
            # The same doctor's other free times first.
            raise conflict("slot_taken", slots=slots(actor, prov["provider_id"] if prov else None)["slots"][:6])
        raise


def _view(a: dict, slot: dict | None = None) -> dict:
    v = {k: a[k] for k in ("id", "status", "slot_id", "provider_id", "patient_note", "created_at", "updated_at")}
    if slot:
        v["starts_at"] = slot["starts_at"]
    return v


@router.get("")
def list_visits(actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute(
            "select a.id, a.status, a.created_at, a.updated_at, a.patient_note, a.doctor_note, a.decided_at,"
            " s.starts_at, s.ends_at, a.provider_id, pr.display_name, pr.specialty,"
            " pr.simulated, vp.id as packet_id, vp.revoked_at as packet_revoked_at"
            " from appointments a join visit_slots s on s.id = a.slot_id join providers pr on pr.id = a.provider_id"
            " left join visit_packets vp on vp.appointment_id = a.id"
            " where a.patient_id = %s order by s.starts_at desc limit 50",
            (p["id"],),
        )
        return {"time_zone": p["time_zone"], "visits": cur.fetchall()}


@router.post("/{appointment_id}/cancel")
def cancel(appointment_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute(
            "update appointments set status = 'canceled', status_rank = 1, updated_at = now()"
            " where id = %s and patient_id = %s and status in ('requested', 'confirmed') returning *",
            (appointment_id, p["id"]),
        )
        a = cur.fetchone()
        if not a:
            raise conflict("not_cancelable")
        cur.execute("update visit_packets set revoked_at = now() where appointment_id = %s and revoked_at is null", (appointment_id,))
        audit(cur, actor.account_id, p["id"], "visit.cancel", "appointment", appointment_id)
    return {"appointment": _view(a)}


@router.post("/{appointment_id}/packet/revoke")
def revoke_packet(appointment_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("update visit_packets set revoked_at = now() where appointment_id = %s and patient_id = %s"
                    " and revoked_at is null returning id", (appointment_id, p["id"]))
        if not cur.fetchone():
            raise not_found()
        audit(cur, actor.account_id, p["id"], "packet.revoke", "appointment", appointment_id)
    return {"ok": True}


@router.get("/{appointment_id}/packet")
def get_packet(appointment_id: UUID, actor: Actor = Depends(current_actor)):
    """Patient, or the assigned verified clinician on a confirmed visit while
    the packet is live and unrevoked. RLS enforces the same rule."""
    with actor_tx(actor.account_id) as cur:
        cur.execute(
            "select vp.id, vp.snapshot, vp.consent_at, vp.expires_at, vp.revoked_at, a.status, s.starts_at, s.ends_at,"
            " vp.patient_id from visit_packets vp join appointments a on a.id = vp.appointment_id"
            " join visit_slots s on s.id = a.slot_id"
            " where vp.appointment_id = %s",
            (appointment_id,),
        )
        row = cur.fetchone()
        if not row:
            raise not_found()
        audit(cur, actor.account_id, row["patient_id"], "packet.view", "appointment", appointment_id)
    if row["revoked_at"]:
        raise not_found()
    return {
        "appointment": {"id": appointment_id, "status": row["status"], "starts_at": row["starts_at"], "ends_at": row["ends_at"]},
        "patient": row["snapshot"].get("patient"),
        "consent_at": row["consent_at"],
        "expires_at": row["expires_at"],
        "records": row["snapshot"],
    }


clinician = APIRouter(prefix="/v2/clinician", tags=["visits"])


@clinician.get("/visits")
def clinician_visits(actor: Actor = Depends(current_actor)):
    if actor.kind != "clinician":
        raise APIError(403, "forbidden")
    with actor_tx(actor.account_id) as cur:
        # Requested and confirmed visits for this clinician's own provider,
        # without health content; the packet needs a confirmed visit (RLS).
        cur.execute("select * from mm.clinician_visits()")
        return {"visits": cur.fetchall()}


@clinician.get("/calendar")
def clinician_calendar(actor: Actor = Depends(current_actor), days: int = Query(default=7, ge=1, le=14)):
    """The doctor's own slots from today, each free, requested or booked."""
    if actor.kind != "clinician":
        raise APIError(403, "forbidden")
    tz = ZoneInfo("Asia/Kolkata")
    start = datetime.combine(datetime.now(tz).date(), datetime.min.time(), tz)
    with actor_tx(actor.account_id) as cur:
        cur.execute("select * from mm.clinician_calendar(%s, %s)", (start, start + timedelta(days=days)))
        rows = cur.fetchall()
    return {"time_zone": "Asia/Kolkata", "slots": rows,
            "requests": [r for r in rows if r["status"] == "requested" and r["starts_at"] > datetime.now(UTC)]}


class DecisionIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=300)


@clinician.post("/visits/{appointment_id}/decision")
def decide(appointment_id: UUID, body: DecisionIn, actor: Actor = Depends(current_actor)):
    if actor.kind != "clinician":
        raise APIError(403, "forbidden")
    with actor_tx(actor.account_id) as cur:
        cur.execute("select * from mm.clinician_decide(%s, %s, %s)", (appointment_id, body.approve, body.note))
        row = cur.fetchone()
        if not row:
            raise conflict("not_pending")
        audit(cur, actor.account_id, row["patient_id"], f"visit.{row['status']}", "appointment", appointment_id)
    return {"appointment": {"id": row["id"], "status": row["status"]}}
