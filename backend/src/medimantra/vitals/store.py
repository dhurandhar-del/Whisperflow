"""Vital readings: storage, listing, targets, and readings found in notes."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from psycopg import Cursor

from ..errors import APIError
from .parse import Reading, parse_readings, plausible

FIELDS = ("id, kind, value::float as value, value2::float as value2, context, measured_at, local_date, source,"
          " note_id, revision, created_at")
KINDS = ("bp", "sugar", "pulse", "weight")


def insert_reading(cur: Cursor, actor_id, p: dict, r: Reading, source: str, measured_at: datetime,
                   note_id=None) -> dict:
    if not plausible(r):
        raise APIError(422, "vital_out_of_range", detail={"kind": r.kind})
    local = measured_at.astimezone(ZoneInfo(p["time_zone"])).date()
    cur.execute(
        f"insert into vital_readings (patient_id, kind, value, value2, context, measured_at, local_date, source,"
        f" note_id, created_by) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning {FIELDS}",
        (p["id"], r.kind, r.value, r.value2, r.context if r.kind == "sugar" else None, measured_at, local, source,
         note_id, actor_id),
    )
    return cur.fetchone()


def list_readings(cur: Cursor, patient_id, kind: str | None, frm: date, to: date, limit: int = 500) -> list[dict]:
    where, args = ["patient_id = %s", "deleted_at is null", "local_date between %s and %s"], [patient_id, frm, to]
    if kind:
        where.append("kind = %s")
        args.append(kind)
    cur.execute(f"select {FIELDS} from vital_readings where {' and '.join(where)}"
                " order by measured_at desc limit %s", (*args, limit))
    return cur.fetchall()


def latest_by_kind(cur: Cursor, patient_id) -> dict[str, dict]:
    cur.execute(
        f"select distinct on (kind) {FIELDS} from vital_readings where patient_id = %s and deleted_at is null"
        " order by kind, measured_at desc",
        (patient_id,),
    )
    return {r["kind"]: r for r in cur.fetchall()}


def targets(cur: Cursor, patient_id) -> dict[str, dict]:
    cur.execute(
        "select kind, low::float as low, high::float as high, low2::float as low2, high2::float as high2, set_by"
        " from vital_targets where patient_id = %s",
        (patient_id,),
    )
    return {r.pop("kind"): r for r in cur.fetchall()}


def sync_note_readings(cur: Cursor, actor_id, p: dict, note: dict) -> list[dict]:
    """Replace the readings linked to a note with those in its current text.
    The reading is dated to the note's day (noon local time when the note is
    for an earlier day; now for today)."""
    drop_note_readings(cur, note["id"])
    found = parse_readings(note["body"])
    if not found:
        return []
    when = note_time(p, note)
    return [insert_reading(cur, actor_id, p, r, "note", when, note["id"]) for r in found]


def note_time(p: dict, note: dict) -> datetime:
    """When a reading from a note was taken: now for today's note, else noon that day."""
    tz = ZoneInfo(p["time_zone"])
    now = datetime.now(tz)
    on = note["observed_on"] if isinstance(note["observed_on"], date) else date.fromisoformat(str(note["observed_on"]))
    return now if on >= now.date() else datetime(on.year, on.month, on.day, 12, 0, tzinfo=tz)


def drop_note_readings(cur: Cursor, note_id) -> None:
    cur.execute("update vital_readings set deleted_at = now(), revision = revision + 1"
                " where note_id = %s and deleted_at is null", (note_id,))


def readings_for_notes(cur: Cursor, note_ids: list) -> dict:
    if not note_ids:
        return {}
    cur.execute(f"select {FIELDS} from vital_readings where note_id = any(%s) and deleted_at is null", (note_ids,))
    out: dict = {}
    for r in cur.fetchall():
        out.setdefault(r["note_id"], []).append(
            {k: r[k] for k in ("id", "kind", "value", "value2", "context")})
    return out
