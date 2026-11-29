"""Schedule rules: occurrence materialization, dose state and duplicates."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from psycopg import Cursor

from ..config import settings

EARLY_MINUTES = 60  # a dose can be confirmed up to an hour early
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# A small, conservative ingredient map for duplicate prompts. It never
# blocks anything; it only asks the patient to check with a clinician.
INGREDIENTS = {
    "dolo": "paracetamol", "crocin": "paracetamol", "calpol": "paracetamol", "paracetamol": "paracetamol",
    "telma": "telmisartan", "telmisartan": "telmisartan", "telmikind": "telmisartan",
    "glycomet": "metformin", "metformin": "metformin", "glucophage": "metformin",
    "ecosprin": "aspirin", "aspirin": "aspirin", "disprin": "aspirin",
    "amlong": "amlodipine", "amlodipine": "amlodipine", "stamlo": "amlodipine",
    "atorva": "atorvastatin", "atorvastatin": "atorvastatin", "lipitor": "atorvastatin",
    "pan": "pantoprazole", "pantoprazole": "pantoprazole", "pantocid": "pantoprazole",
    "thyronorm": "levothyroxine", "eltroxin": "levothyroxine", "levothyroxine": "levothyroxine",
}


FORM_WORDS = {"tab", "tabs", "tablet", "tablets", "cap", "caps", "capsule", "capsules", "syp", "syrup", "inj", "injection",
              "t", "c", "susp", "drops", "oint", "gel", "sr", "er", "xr", "od"}


def ingredient(name: str) -> str:
    words = [w for w in re.sub(r"[^a-z]", " ", name.lower()).split() if w not in FORM_WORDS]
    return INGREDIENTS.get(words[0], words[0]) if words else name.lower()


def duplicate_warnings(new_items: list[dict], current_items: list[dict]) -> list[dict]:
    """Same ingredient twice, across the current schedule and the draft."""
    seen: dict[str, str] = {ingredient(it["medicine_name"]): it["medicine_name"] for it in current_items}
    warnings = []
    for it in new_items:
        ing = ingredient(it["medicine_name"])
        if ing in seen:
            warnings.append({"kind": "possible_duplicate", "medicines": [seen[ing], it["medicine_name"]], "ingredient": ing})
        else:
            seen[ing] = it["medicine_name"]
    return warnings


def local_due(day: date, hhmm: str, tz: ZoneInfo) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime.combine(day, time(h, m), tz)


def materialize(cur: Cursor, patient: dict, items: list[dict], *, not_before: datetime, days: int | None = None) -> int:
    """Upsert occurrences for the rolling window. Unique (item, due_at)
    makes this safe to repeat from the API and the worker."""
    tz = ZoneInfo(patient["time_zone"])
    days = days or settings().occurrence_window_days
    today = datetime.now(tz).date()
    rows = []
    for it in items:
        start = max(it["start_date"], today - timedelta(days=1))
        end = today + timedelta(days=days)
        if it["end_date"]:
            end = min(end, it["end_date"])
        d = start
        while d <= end:
            for t in it["times"]:
                due = local_due(d, t, tz)
                if due >= not_before:
                    rows.append((patient["id"], it["id"], due, d, t, it["medicine_name"], it["dose_text"], it["instructions"]))
            d += timedelta(days=1)
    if items:
        cur.execute(
            "update schedule_versions set materialized_through = greatest(coalesce(materialized_through, %s), %s)"
            " where id = %s and valid_to is null",
            (today + timedelta(days=days), today + timedelta(days=days), items[0]["schedule_version_id"]),
        )
    if not rows:
        return 0
    cur.executemany(
        "insert into dose_occurrences (patient_id, schedule_item_id, due_at, local_date, local_time,"
        " label_name, label_dose, label_instructions) values (%s,%s,%s,%s,%s,%s,%s,%s)"
        " on conflict (schedule_item_id, due_at) do nothing",
        rows,
    )
    return len(rows)


def display_status(occ: dict, now: datetime) -> str:
    """recorded | skipped | upcoming | due | overdue. 'overdue' means no entry
    yet, which is different from a confirmed skip."""
    if occ["state"] == "taken":
        return "recorded"
    if occ["state"] == "skipped":
        return "skipped"
    due = occ["due_at"]
    if now < due - timedelta(minutes=30):
        return "upcoming"
    if now <= due + timedelta(minutes=settings().overdue_grace_minutes):
        return "due"
    return "overdue"


def can_confirm(occ: dict, now: datetime) -> bool:
    return occ["state"] != "canceled" and occ["due_at"] - timedelta(minutes=EARLY_MINUTES) <= now <= occ["due_at"] + timedelta(days=2)


def open_items(cur: Cursor, patient_id) -> list[dict]:
    cur.execute(
        "select i.* from schedule_items i join schedule_versions v on v.id = i.schedule_version_id"
        " where v.patient_id = %s and v.valid_to is null order by i.medicine_name",
        (patient_id,),
    )
    return cur.fetchall()


def occurrence_view(occ: dict, now: datetime) -> dict:
    return {
        "id": occ["id"],
        "medicine_name": occ["label_name"],
        "dose_text": occ["label_dose"],
        "instructions": occ["label_instructions"],
        "local_date": occ["local_date"],
        "local_time": occ["local_time"],
        "due_at": occ["due_at"],
        "state": occ["state"],
        "status": display_status(occ, now),
        "revision": occ["revision"],
        "can_confirm": can_confirm(occ, now) and occ["state"] == "pending",
        "state_at": occ["state_at"],
    }


def apply_dose_event(cur: Cursor, actor_id, occ_id, kind: str, expected_revision: int | None, source: str) -> dict:
    """Lock, re-check and write one dose event. Raises APIError on a
    stale revision or a dose that cannot change now."""
    from ..db import audit
    from ..errors import APIError, conflict, not_found

    cur.execute("select o.*, p.time_zone, p.account_id from dose_occurrences o join patient_profiles p on p.id = o.patient_id"
                " where o.id = %s for update of o", (occ_id,))
    occ = cur.fetchone()
    if not occ or occ["account_id"] != actor_id:
        raise not_found()
    if expected_revision is not None and occ["revision"] != expected_revision:
        raise conflict("stale_revision", current_revision=occ["revision"])
    now = datetime.now(ZoneInfo(occ["time_zone"]))
    if kind in ("taken", "skipped"):
        if occ["state"] != "pending":
            raise conflict("already_recorded", state=occ["state"])
        if not can_confirm(occ, now):
            raise APIError(422, "not_due_yet" if occ["due_at"] > now else "too_old")
        new_state = kind
    elif kind == "undo":
        if occ["state"] not in ("taken", "skipped"):
            raise conflict("nothing_to_undo")
        new_state = "pending"
    else:
        raise APIError(422, "invalid_kind")
    cur.execute(
        "update dose_occurrences set state = %s, state_at = case when %s = 'pending' then null else now() end,"
        " revision = revision + 1 where id = %s returning *",
        (new_state, new_state, occ_id),
    )
    updated = cur.fetchone()
    cur.execute(
        "insert into dose_events (occurrence_id, patient_id, kind, source, actor_account, revision_after)"
        " values (%s,%s,%s,%s,%s,%s) returning id",
        (occ_id, occ["patient_id"], kind, source, actor_id, updated["revision"]),
    )
    event_id = cur.fetchone()["id"]
    audit(cur, actor_id, occ["patient_id"], f"dose.{kind}", "dose_occurrence", occ_id)
    return {"event_id": event_id, "occurrence": occurrence_view(updated, now)}


def valid_time(t: str) -> bool:
    return bool(TIME_RE.match(t))
