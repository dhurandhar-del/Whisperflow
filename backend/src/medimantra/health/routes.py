"""GET /v2/health/summary: one read model for the Health dashboard, the
Home tiles, the family person screen and the clinician packet."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from psycopg import Cursor

from ..common import readable_profile, scopes_for
from ..db import actor_tx
from ..errors import not_found
from ..identity.service import Actor, current_actor
from ..memory.routes import search_notes
from ..memory.sharing import decorate
from ..schedules import logic
from ..vitals import store as vitals_store

router = APIRouter(prefix="/v2/health", tags=["health"])

STATUS_TO_BUCKET = {"recorded": "taken", "skipped": "skipped", "overdue": "no_entry", "due": "due", "upcoming": "upcoming"}


def dose_days(cur: Cursor, p: dict, frm: date, to: date) -> dict:
    """Per-day counts and adherence. `due` = doses whose time has passed
    (taken, skipped or no entry); upcoming and due-now are not counted."""
    now = datetime.now(ZoneInfo(p["time_zone"]))
    cur.execute(
        "select * from dose_occurrences where patient_id = %s and local_date between %s and %s and state <> 'canceled'",
        (p["id"], frm, to),
    )
    days = {frm + timedelta(days=i): {"taken": 0, "skipped": 0, "no_entry": 0, "due": 0, "upcoming": 0}
            for i in range((to - frm).days + 1)}
    for o in cur.fetchall():
        days[o["local_date"]][STATUS_TO_BUCKET[logic.display_status(o, now)]] += 1
    out = [{"date": d, **c} for d, c in days.items()]
    taken = sum(d["taken"] for d in out)
    passed = sum(d["taken"] + d["skipped"] + d["no_entry"] for d in out)
    past = [d for d in out if d["date"] < now.date()]
    full = [d["date"] for d in past if d["taken"] and not (d["skipped"] or d["no_entry"] or d["due"] or d["upcoming"])]
    return {
        "days": out,
        "taken": taken,
        "due": passed,
        "pct": round(100 * taken / passed) if passed else None,
        "full_days": full,
        "past_days": sum(1 for d in past if any(d[k] for k in ("taken", "skipped", "no_entry", "due", "upcoming"))),
    }


def vitals_section(cur: Cursor, patient_id, frm: date, to: date) -> dict:
    readings = vitals_store.list_readings(cur, patient_id, None, frm, to)
    series: dict[str, list] = {k: [] for k in vitals_store.KINDS}
    for r in sorted(readings, key=lambda r: r["measured_at"]):
        series[r["kind"]].append({k: r[k] for k in ("local_date", "measured_at", "value", "value2", "context", "source")})
    return {
        "latest": vitals_store.latest_by_kind(cur, patient_id),
        "series": series,
        "targets": vitals_store.targets(cur, patient_id),
    }


def summary(cur: Cursor, actor: Actor, patient_id: UUID | None, days: int) -> dict:
    p, owner = readable_profile(cur, actor, patient_id)
    scopes = {"doses", "notes", "vitals"} if owner else scopes_for(cur, actor, p["id"])
    if not owner and not scopes & {"doses", "notes", "vitals"}:
        raise not_found()
    today = datetime.now(ZoneInfo(p["time_zone"])).date()
    frm = today - timedelta(days=days - 1)
    notes = None
    if "notes" in scopes:
        rows = search_notes(cur, p["id"], None, None, frm, today, limit=50)  # RLS: family sees shared only
        notes = {"count": len(rows), "recent": decorate(cur, p["id"], rows[:3], owner)}
    return {
        "patient": {"id": p["id"], "display_name": p["display_name"], "time_zone": p["time_zone"], "locale": p["locale"]},
        "is_owner": owner,
        "range": {"from": frm, "to": today},
        "doses": dose_days(cur, p, frm, today) if "doses" in scopes else None,
        "notes": notes,
        "vitals": vitals_section(cur, p["id"], frm, today) if "vitals" in scopes else None,
    }


@router.get("/summary")
def get_summary(patient_id: UUID | None = None, days: int = Query(default=7, ge=1, le=31),
                actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        return summary(cur, actor, patient_id, days)
