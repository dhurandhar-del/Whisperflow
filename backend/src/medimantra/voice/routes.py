"""POST /v2/voice/turns, speech, and proposal confirmation."""

from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..common import RequestKey, own_profile
from ..config import settings
from ..db import actor_tx, audit, enqueue
from ..errors import APIError, conflict, not_found
from ..help.routes import relay_view
from ..identity.service import Actor, current_actor
from ..providers.models import model_provider
from ..ratelimit import client as redis_client
from ..ratelimit import limit, voice_lease
from ..retrieval.search import guide_answer
from ..schedules import logic
from ..vitals import store as vitals_store
from ..vitals.parse import Reading
from . import replies, service

router = APIRouter(prefix="/v2/voice", tags=["voice"])
log = logging.getLogger("medimantra.voice")

AUDIO_TYPES = {"audio/webm", "audio/mp4", "audio/mpeg", "audio/wav", "audio/ogg", "audio/x-m4a", "audio/aac"}
REPLY_CONTENT_VERSION = "replies-v1"


class TextTurn(BaseModel):
    text: str | None = Field(default=None, max_length=500)
    locale: Literal["en", "hi", "te"] | None = None
    choice_occurrence_id: UUID | None = None
    dose_action: Literal["taken", "skipped"] | None = None


async def _read_turn(request: Request) -> tuple[TextTurn, bytes | None, str | None]:
    ctype = request.headers.get("content-type", "")
    s = settings()
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        audio = form.get("audio")
        if audio is None or not hasattr(audio, "read"):
            raise APIError(422, "audio_required")
        mime = (audio.content_type or "").split(";")[0]
        if mime not in AUDIO_TYPES:
            raise APIError(415, "unsupported_audio_type")
        data = await audio.read(s.max_audio_bytes + 1)
        if len(data) > s.max_audio_bytes:
            raise APIError(413, "audio_too_large")
        locale = form.get("locale")
        return TextTurn(locale=locale if locale in ("en", "hi", "te") else None), data, mime
    if int(request.headers.get("content-length") or 0) > 8192:
        raise APIError(413, "request_too_large")
    try:
        return TextTurn.model_validate(await request.json()), None, None
    except Exception as e:
        raise APIError(422, "invalid_request") from e


@router.post("/turns")
async def voice_turn(request: Request, actor: Actor = Depends(current_actor)):
    s = settings()
    if not s.voice_enabled:
        raise APIError(503, "voice_disabled", retryable=True)
    body, audio, mime = await _read_turn(request)
    limit(actor.account_id, "voice", s.voice_turns_per_minute, 60)
    with voice_lease(actor.account_id):
        return _run_turn(actor, body, audio, mime)


def _run_turn(actor: Actor, body: TextTurn, audio: bytes | None, mime: str | None) -> dict:
    # 1. Read scope and medicine names (authorization before any provider call).
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        medicines = [i["medicine_name"] for i in logic.open_items(cur, p["id"])]
        cur.execute("select id, name from help_contacts where patient_id = %s and removed_at is null", (p["id"],))
        contacts = cur.fetchall()
    loc = body.locale or p["locale"]
    transcript = body.text
    if audio is not None:
        if len(audio) < 200 and model_provider().name != "fake":
            transcript = ""
        else:
            try:
                transcript = model_provider().transcribe(audio, mime or "audio/webm", loc, ", ".join(medicines))
            except APIError:
                raise
            except Exception as e:
                log.warning("transcription failed: %s", type(e).__name__)
                raise APIError(503, "transcription_unavailable", retryable=True)
    transcript = (transcript or "").strip()
    if body.choice_occurrence_id:
        decision, via = {"intent": "dose_report", "dose_action": body.dose_action or "taken"}, "choice"
    elif not transcript:
        return _finish(actor, p, loc, transcript, {"intent": "unclear", "display_text": replies.say(loc, "no_audio"),
                                             "static_key": "no_audio"}, "none")
    else:
        loc = service.reply_locale(transcript, loc)
        decision, via = service.decide(transcript, loc, medicines, contacts)
    intent = decision.get("intent", "unclear")

    # 2. Resolve inside the patient's scope.
    with actor_tx(actor.account_id) as cur:
        p = own_profile(cur, actor)
        if intent == "dose_report":
            out = service.resolve_dose(cur, actor.account_id, p, decision, loc, body.choice_occurrence_id)
        elif intent == "schedule_question":
            out = service.answer_schedule(cur, p, loc)
        elif intent == "save_note":
            out = service.propose_note(cur, actor.account_id, p, decision, transcript, loc)
        elif intent == "find_note":
            out = service.find_notes(cur, p, decision, transcript, loc)
        elif intent == "call_contact":
            out = service.propose_call(cur, actor.account_id, p, decision, transcript, loc)
        elif intent == "log_vital":
            out = service.propose_vital(cur, actor.account_id, p, transcript, loc)
        elif intent == "help":
            out = {"intent": "help", "display_text": replies.say(loc, "help"), "navigate": "/help", "static_key": "help"}
        elif intent == "visit":
            out = {"intent": "visit", "display_text": replies.say(loc, "visit"), "navigate": "/doctor", "static_key": "visit"}
        elif intent == "guide":
            out = guide_answer(decision.get("query") or transcript, loc)
        else:
            out = {"intent": "unclear", "display_text": replies.say(loc, "unclear"), "static_key": "unclear"}
    return _finish(actor, p, loc, transcript, out, via)


def _finish(actor: Actor, p: dict, loc: str, transcript: str | None, out: dict, via: str) -> dict:
    with actor_tx(actor.account_id) as cur:
        turn_id = service.store_turn(cur, actor.account_id, p["id"], loc, out["display_text"])
    out.pop("static_key", None)
    return {
        "turn_id": turn_id,
        "transcript": transcript,
        "locale": loc,
        "decided_by": via,
        "speech_url": f"/v2/voice/turns/{turn_id}/speech",
        **out,
    }


@router.get("/turns/{turn_id}/speech")
def speech(turn_id: UUID, actor: Actor = Depends(current_actor)):
    with actor_tx(actor.account_id) as cur:
        cur.execute("select locale, reply_text from voice_turns where id = %s and expires_at > now()", (turn_id,))
        t = cur.fetchone()
        cur.execute("select voice_speed from patient_profiles where account_id = %s", (actor.account_id,))
        prof = cur.fetchone()
    speed = (prof or {}).get("voice_speed") or "slow"
    if not t:
        raise not_found("speech_expired")
    s = settings()
    text, loc = t["reply_text"], t["locale"]
    static = text in {replies.say(loc, k) for k in service.STATIC_KEYS}
    cache_key = None
    if static:
        h = hashlib.sha256(text.encode()).hexdigest()[:24]
        cache_key = f"tts:{loc}:{s.tts_voice}:{s.tts_model}:{speed}:{REPLY_CONTENT_VERSION}:{h}"
        try:
            cached = redis_client().get(cache_key)
            if cached:
                return StreamingResponse(iter([cached]), media_type="audio/mpeg",
                                         headers={"Cache-Control": "no-store", "X-Speech-Cache": "hit"})
        except Exception:
            pass

    # Pull the first chunk before answering, so a provider failure is a
    # real 503 and the client keeps the text reply.
    try:
        chunks = model_provider().speak(text, loc, speed)
        first = next(chunks)
    except Exception as e:
        log.warning("speech failed: %s", type(e).__name__)
        raise APIError(503, "speech_unavailable", retryable=True)

    def stream():
        buf = bytearray(first if cache_key else b"")
        yield first
        try:
            for chunk in chunks:
                if cache_key:
                    buf.extend(chunk)
                yield chunk
        except Exception as e:
            log.warning("speech interrupted: %s", type(e).__name__)
            return
        if cache_key and buf:
            try:
                redis_client().set(cache_key, bytes(buf), ex=7 * 24 * 3600)
            except Exception:
                pass

    return StreamingResponse(stream(), media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@router.post("/proposals/{proposal_id}/confirm")
def confirm(proposal_id: UUID, actor: Actor = Depends(current_actor), idempotency_key: str | None = Header(default=None)):
    with actor_tx(actor.account_id) as cur:
        key = RequestKey(cur, actor, idempotency_key, f"proposal:{proposal_id}", {})
        if key.existing:
            return key.existing
        cur.execute("select * from voice_proposals where id = %s for update", (proposal_id,))
        prop = cur.fetchone()
        if not prop:
            raise not_found()
        if prop["consumed_at"]:
            raise conflict("proposal_used")
        p = own_profile(cur, actor)
        if prop["patient_id"] != p["id"]:
            raise not_found()
        cur.execute("select now() > %s as expired", (prop["expires_at"],))
        if cur.fetchone()["expired"]:
            raise APIError(410, "proposal_expired")
        loc = p["locale"]
        cur.execute("update voice_proposals set consumed_at = now() where id = %s", (proposal_id,))
        if prop["action"] in ("dose_taken", "dose_skipped"):
            kind = prop["action"].removeprefix("dose_")
            try:
                result = logic.apply_dose_event(cur, actor.account_id, prop["target_id"], kind, prop["target_revision"], "voice")
            except APIError as e:
                if e.code in ("stale_revision", "already_recorded"):
                    # Nothing written; the caller must re-preview the current state.
                    raise APIError(409, "proposal_stale", detail={"reason": e.code})
                raise
            occ = result["occurrence"]
            text = replies.say(loc, f"saved_{kind}", name=occ["medicine_name"], time=replies.fmt_time(occ["local_time"], loc))
            out = {"result": "dose_recorded", "occurrence": occ, "event_id": result["event_id"],
                   "undo": {"occurrence_id": occ["id"], "expected_revision": occ["revision"]}}
        elif prop["action"] == "call_contact":
            pl = prop["payload"]
            cur.execute("select id, name from help_contacts where id = %s and patient_id = %s and removed_at is null",
                        (pl["contact_id"], p["id"]))
            contact = cur.fetchone()
            if not contact:
                raise APIError(409, "proposal_stale", detail={"reason": "contact_removed"})
            cur.execute(
                "insert into help_relays (patient_id, contact_id, created_by, issue, locale) values (%s,%s,%s,%s,%s)"
                " returning *",
                (p["id"], contact["id"], actor.account_id, pl.get("issue", ""), loc),
            )
            r = cur.fetchone()
            enqueue(cur, "relay_call", f"relay:{r['id']}", {"relay_id": str(r["id"])}, p["id"])
            audit(cur, actor.account_id, p["id"], "relay.request", "help_relay", r["id"])
            text = replies.say(loc, "calling", name=contact["name"])
            out = {"result": "call_started", "relay": relay_view(r, contact["name"])}
        elif prop["action"] == "save_vital":
            pl = prop["payload"]
            when = datetime.fromisoformat(pl["measured_at"])
            saved = [vitals_store.insert_reading(
                cur, actor.account_id, p, Reading(r["kind"], r["value"], r.get("value2"), r.get("context")), "voice", when)
                for r in pl["readings"]]
            for r in saved:
                audit(cur, actor.account_id, p["id"], "vital.create", "vital_reading", r["id"])
            text = replies.say(loc, "saved_vital", readings=replies.fmt_readings(pl["readings"], loc))
            out = {"result": "vital_saved", "readings": saved}
        else:
            pl = prop["payload"]
            cur.execute(
                "insert into health_notes (patient_id, observed_on, body, source) values (%s,%s,%s,'voice')"
                " returning id, observed_on, body, source, revision, shared_with_family, created_at, updated_at, facts",
                (p["id"], pl["observed_on"], pl["body"]),
            )
            note = cur.fetchone()
            audit(cur, actor.account_id, p["id"], "note.create", "health_note", note["id"])
            vitals_store.sync_note_readings(cur, actor.account_id, p, note)
            from ..memory.routes import queue_extraction

            queue_extraction(cur, note | {"patient_id": p["id"]})
            text = replies.say(loc, "saved_note", date=replies.fmt_date(date.fromisoformat(str(note["observed_on"])), loc))
            out = {"result": "note_saved", "note": note}
        turn_id = service.store_turn(cur, actor.account_id, p["id"], loc, text)
        return key.store({**out, "display_text": text, "speech_url": f"/v2/voice/turns/{turn_id}/speech"})
