"""Helpers shared by the domain modules."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from psycopg import Cursor
from psycopg.types.json import Jsonb

from .errors import APIError, conflict, not_found
from .identity.service import Actor


def own_profile(cur: Cursor, actor: Actor) -> dict:
    cur.execute("select * from patient_profiles where account_id = %s", (actor.account_id,))
    row = cur.fetchone()
    if not row:
        raise APIError(403, "no_patient_profile")
    return row


def readable_profile(cur: Cursor, actor: Actor, patient_id: UUID | None) -> tuple[dict, bool]:
    """Profile the actor may read: their own, or one shared with them.
    Returns (profile, is_owner). Existence is never disclosed."""
    if patient_id is None:
        return own_profile(cur, actor), True
    cur.execute("select * from patient_profiles where id = %s", (patient_id,))
    row = cur.fetchone()
    if not row:
        raise not_found()
    return row, row["account_id"] == actor.account_id


def scopes_for(cur: Cursor, actor: Actor, patient_id: UUID) -> set[str]:
    cur.execute(
        "select scopes from grants where patient_id = %s and grantee_account = %s and revoked_at is null",
        (patient_id, actor.account_id),
    )
    row = cur.fetchone()
    return set(row["scopes"]) if row else set()


def now_local(tz: str) -> datetime:
    return datetime.now(ZoneInfo(tz))


def payload_hash(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


class RequestKey:
    """Idempotency: the first call claims the key; a retry with the same
    payload gets the stored result; a different payload is a conflict."""

    def __init__(self, cur: Cursor, actor: Actor, key: str | None, operation: str, payload):
        if not key or not (8 <= len(key) <= 100):
            raise APIError(400, "request_key_required")
        self.cur, self.actor, self.key, self.operation = cur, actor, key, operation
        self.hash = payload_hash({"op": operation, "p": payload})
        self.existing = None
        cur.execute(
            "insert into request_keys (actor_account, key, operation, payload_hash) values (%s,%s,%s,%s)"
            " on conflict do nothing returning key",
            (actor.account_id, key, operation, self.hash),
        )
        if cur.fetchone() is None:
            cur.execute(
                "select operation, payload_hash, result from request_keys where actor_account = %s and key = %s",
                (actor.account_id, key),
            )
            row = cur.fetchone()
            if row["payload_hash"] != self.hash or row["operation"] != operation:
                raise conflict("request_key_reused")
            self.existing = row["result"]

    def store(self, result: dict) -> dict:
        from fastapi.encoders import jsonable_encoder

        encoded = jsonable_encoder(result)
        self.cur.execute(
            "update request_keys set result = %s where actor_account = %s and key = %s",
            (Jsonb(encoded), self.actor.account_id, self.key),
        )
        return encoded
