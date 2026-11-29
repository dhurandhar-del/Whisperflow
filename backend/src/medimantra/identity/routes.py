"""Sign-in, sign-out, the current actor and first-run preferences."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from ..config import settings
from ..db import actor_tx, audit
from ..errors import APIError
from .service import (
    COOKIE,
    Actor,
    current_actor,
    end_session,
    start_session,
    verify_id_token,
)

router = APIRouter(prefix="/v2", tags=["identity"])


class SessionRequest(BaseModel):
    id_token: str = Field(min_length=20, max_length=8000)


@router.post("/session")
def create_session(body: SessionRequest, request: Request, response: Response):
    from ..ratelimit import limit

    # Per-client ingress limit on sign-in attempts.
    limit(request.client.host if request.client else "unknown", "session", settings().sign_ins_per_minute, 60)
    claims = verify_id_token(body.id_token)
    raw, account_id = start_session(claims)
    s = settings()
    response.set_cookie(
        COOKIE, raw, max_age=s.session_ttl_seconds, httponly=True, secure=s.cookie_secure,
        samesite="lax", path="/",
    )
    return {"ok": True}


@router.delete("/session")
def delete_session(request: Request, response: Response):
    raw = request.cookies.get(COOKIE)
    if raw:
        end_session(raw)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


def _me(actor: Actor) -> dict:
    with actor_tx(actor.account_id) as cur:
        cur.execute("select * from patient_profiles where account_id = %s", (actor.account_id,))
        profile = cur.fetchone()
        cur.execute(
            "select g.id as grant_id, g.scopes, g.relationship, p.id as patient_id, p.display_name, p.locale"
            " from grants g join patient_profiles p on p.id = g.patient_id"
            " where g.grantee_account = %s and g.revoked_at is null order by p.display_name",
            (actor.account_id,),
        )
        shared = cur.fetchall()
        provider = None
        if actor.kind == "clinician":
            cur.execute("select id, display_name, specialty, verified, simulated from providers where account_id = %s", (actor.account_id,))
            provider = cur.fetchone()
    role = "clinician" if actor.kind == "clinician" else "patient" if profile else "family" if shared else "new"
    return {
        "account": {"id": actor.account_id, "email": actor.email, "display_name": actor.display_name},
        "role": role,
        "profile": profile and {
            k: profile[k]
            for k in ("id", "display_name", "locale", "time_zone", "text_size", "reduced_motion", "simplified",
                      "reminders_enabled", "voice_speed", "birth_year")
        },
        "shared_with_me": shared,
        "provider": provider,
    }


@router.get("/me")
def get_me(actor: Actor = Depends(current_actor)):
    return _me(actor)


class Onboarding(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    locale: Literal["en", "hi", "te"] = "en"
    time_zone: str = "Asia/Kolkata"
    text_size: Literal["normal", "large", "xlarge"] = "large"


@router.post("/me/patient-profile", status_code=201)
def create_profile(body: Onboarding, actor: Actor = Depends(current_actor)):
    _check_tz(body.time_zone)
    if actor.kind == "clinician":
        raise APIError(403, "forbidden")
    with actor_tx(actor.account_id) as cur:
        cur.execute(
            "insert into patient_profiles (account_id, display_name, locale, time_zone, text_size)"
            " values (%s,%s,%s,%s,%s) on conflict (account_id) do nothing returning id",
            (actor.account_id, body.display_name.strip(), body.locale, body.time_zone, body.text_size),
        )
        row = cur.fetchone()
        if not row:
            raise APIError(409, "profile_exists")
        audit(cur, actor.account_id, row["id"], "profile.create", "patient_profile", row["id"])
    return _me(actor)


class Preferences(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    locale: Literal["en", "hi", "te"] | None = None
    time_zone: str | None = None
    text_size: Literal["normal", "large", "xlarge"] | None = None
    reduced_motion: bool | None = None
    simplified: bool | None = None
    reminders_enabled: bool | None = None
    voice_speed: Literal["slow", "normal"] | None = None


def _check_tz(tz: str) -> None:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise APIError(422, "invalid_time_zone") from e


@router.patch("/me/preferences")
def update_preferences(body: Preferences, actor: Actor = Depends(current_actor)):
    fields = body.model_dump(exclude_none=True)
    if "time_zone" in fields:
        _check_tz(fields["time_zone"])
    if fields:
        from psycopg import sql

        with actor_tx(actor.account_id) as cur:
            q = sql.SQL("update patient_profiles set {} where account_id = %s returning id").format(
                sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in fields)
            )
            cur.execute(q, (*fields.values(), actor.account_id))
            if not cur.fetchone():
                raise APIError(403, "no_patient_profile")
    return _me(actor)


@router.get("/me/export")
def export(actor: Actor = Depends(current_actor)):
    """The patient's own records as JSON (no audio is ever stored)."""
    with actor_tx(actor.account_id) as cur:
        cur.execute("select * from patient_profiles where account_id = %s", (actor.account_id,))
        p = cur.fetchone()
        if not p:
            raise APIError(403, "no_patient_profile")
        out = {"profile": p}
        for name, q in {
            "schedule_versions": "select * from schedule_versions where patient_id = %s order by version_no",
            "schedule_items": "select * from schedule_items where patient_id = %s",
            "dose_occurrences": "select * from dose_occurrences where patient_id = %s and due_at < now() order by due_at",
            "dose_events": "select * from dose_events where patient_id = %s order by created_at",
            "health_notes": "select id, observed_on, body, source, revision, shared_with_family, created_at, updated_at"
                            " from health_notes where patient_id = %s and deleted_at is null order by observed_on",
            "vital_readings": "select id, kind, value, value2, context, measured_at, source, note_id, created_at"
                              " from vital_readings where patient_id = %s and deleted_at is null order by measured_at",
            "appointments": "select * from appointments where patient_id = %s",
            "help_contacts": "select id, name, phone, auto_contact, verified, removed_at from help_contacts where patient_id = %s",
            "grants": "select id, scopes, relationship, created_at, revoked_at from grants where patient_id = %s",
        }.items():
            cur.execute(q, (p["id"],))
            out[name] = cur.fetchall()
        audit(cur, actor.account_id, p["id"], "export", "patient_profile", p["id"])
    return out
