"""Persistent health notes: dated, editable, deletable and shareable."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, Field

from ..common import RequestKey, own_profile, readable_profile, scopes_for
from ..db import actor_tx, audit, enqueue
from ..errors import APIError, conflict, not_found
from ..identity.service import Actor, current_actor
from ..vitals import store as vitals_store
from .sharing import decorate

router = APIRouter(prefix="/v2/notes", tags=["memory"])

FIELDS = "id, observed_on, body, source, revision, shared_with_family, created_at, updated_at, facts"


def queue_extraction(cur, note: dict) -> None:
    """Pull out symptoms, events, medicines and readings in the background."""
    enqueue(cur, "note_extract", f"note-extract:{note['id']}:{note['revision']}",
            {"note_id": str(note["id"]), "revision": note["revision"]}, note.get("patient_id"))


def search_notes(cur, patient_id, q: str | None, on: date | None, frm: date | None, to: date | None, limit: int = 50):
    where, args = ["patient_id = %s", "deleted_at is null"], [patient_id]
    if on:
        where.append("observed_on = %s")
        args.append(on)
    if frm:
        where.append("observed_on >= %s")
        args.append(frm)
    if to:
        where.append("observed_on <= %s")
        args.append(to)
    order = "observed_on desc, created_at desc"
    if q:
        # Lexical search: full-text plus a substring match for short words
        # and scripts the simple parser splits differently.
        where.append("(search @@ plainto_tsquery('simple', %s) or body ilike %s)")
        args += [q, f"%{q.strip()[:60]}%"]
    cur.execute(f"select {FIELDS} from health_notes where {' and '.join(where)} order by {order} limit %s", (*args, limit))
    return cur.fetchall()


@router.get("")
def list_notes(
    patient_id: UUID | None = None, q: str | None = Query(default=None, max_length=100),
    on: date | None = None, from_: date | None = Query(default=None, alias="from"), to: date | None = None,
    actor: Actor = Depends(current_actor),
):
    with actor_tx(actor.account_id) as cur:
        p, owner = readable_profile(cur, actor, patient_id)
        if not owner and "notes" not in scopes_for(cur, actor, p["id"]):
            raise not_found()
        # RLS already limits family to shared, undeleted notes.
        notes = decorate(cur, p["id"], search_notes(cur, p["id"], q, on, from_, to), owner)
        return {"notes": notes, "is_owner": owner}


class NoteIn(BaseModel):
    observed_on: date
    body: str = Field(min_length=1, max_length=2000)
    shared_with_family: bool = False
    source: str = Field(default="typed", pattern="^(typed|voice)$")


@router.post("", status_code=201)
def create_note(body: NoteIn, actor: Actor = Depends(current_actor), idempotency_key: str | None = Header(default=None)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        key = RequestKey(cur, actor, idempotency_key, "note.create", body.model_dump(mode="json"))
        if key.existing:
            return key.existing
        if body.observed_on > datetime.now(ZoneInfo(p["time_zone"])).date():
            raise APIError(422, "date_in_future")
        cur.execute(
            f"insert into health_notes (patient_id, observed_on, body, source, shared_with_family)"
            f" values (%s,%s,%s,%s,%s) returning {FIELDS}",
            (p["id"], body.observed_on, body.body.strip(), body.source, body.shared_with_family),
        )
        note = cur.fetchone()
        audit(cur, actor.account_id, p["id"], "note.create", "health_note", note["id"])
        vitals_store.sync_note_readings(cur, actor.account_id, p, note)
        queue_extraction(cur, note | {"patient_id": p["id"]})
        return key.store({"note": decorate(cur, p["id"], [note], True)[0]})


class NotePatch(BaseModel):
    expected_revision: int
    observed_on: date | None = None
    body: str | None = Field(default=None, min_length=1, max_length=2000)
    shared_with_family: bool | None = None


@router.patch("/{note_id}")
def update_note(note_id: UUID, body: NotePatch, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select * from health_notes where id = %s and patient_id = %s and deleted_at is null for update",
                    (note_id, p["id"]))
        n = cur.fetchone()
        if not n:
            raise not_found()
        if n["revision"] != body.expected_revision:
            raise conflict("stale_revision", current_revision=n["revision"])
        cur.execute(
            f"update health_notes set observed_on = coalesce(%s, observed_on), body = coalesce(%s, body),"
            f" shared_with_family = coalesce(%s, shared_with_family), revision = revision + 1, updated_at = now()"
            f" where id = %s returning {FIELDS}",
            (body.observed_on, body.body.strip() if body.body else None, body.shared_with_family, note_id),
        )
        note = cur.fetchone()
        audit(cur, actor.account_id, p["id"], "note.update", "health_note", note_id)
        if body.body is not None or body.observed_on is not None:
            vitals_store.sync_note_readings(cur, actor.account_id, p, note)
            queue_extraction(cur, note | {"patient_id": p["id"]})
        return {"note": decorate(cur, p["id"], [note], True)[0]}


@router.delete("/{note_id}")
def delete_note(note_id: UUID, expected_revision: int, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        cur.execute("select revision from health_notes where id = %s and patient_id = %s and deleted_at is null for update",
                    (note_id, p["id"]))
        n = cur.fetchone()
        if not n:
            raise not_found()
        if n["revision"] != expected_revision:
            raise conflict("stale_revision", current_revision=n["revision"])
        # Deleting removes the text and every share immediately.
        cur.execute(
            "update health_notes set deleted_at = now(), body = '[deleted]', shared_with_family = false,"
            " revision = revision + 1 where id = %s", (note_id,),
        )
        vitals_store.drop_note_readings(cur, note_id)
        # Remove the note from any consultation packet that still carries it.
        cur.execute(
            "update visit_packets set snapshot = jsonb_set(snapshot, '{notes}', coalesce(("
            "  select jsonb_agg(n) from jsonb_array_elements(snapshot->'notes') n where n->>'id' <> %s), '[]'::jsonb))"
            " where patient_id = %s and snapshot->'notes' @> jsonb_build_array(jsonb_build_object('id', %s::text))",
            (str(note_id), p["id"], str(note_id)),
        )
        audit(cur, actor.account_id, p["id"], "note.delete", "health_note", note_id)
    return {"ok": True}
