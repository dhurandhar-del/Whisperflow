"""Voice turns: transcript -> typed decision -> scoped resolution ->
read-only reply or a short-lived proposal that needs confirmation."""

from __future__ import annotations

import difflib
import logging
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from ..config import settings
from ..help import relay
from ..memory import dates
from ..memory.routes import search_notes
from ..providers.models import INTENTS, model_provider
from ..schedules import logic
from ..vitals.parse import parse_readings
from . import replies
from .router import has_details, rule_decision, strip_note_lead

log = logging.getLogger("medimantra.voice")

STATIC_KEYS = {"unclear", "no_audio", "help", "visit", "nothing_today", "all_done", "guide_none", "no_match_dose", "stale",
               "vital_unclear"}


def reply_locale(text: str, default: str) -> str:
    if re.search(r"[ऀ-ॿ]", text):
        return "hi"
    if re.search(r"[ఀ-౿]", text):
        return "te"
    return default


def decide(text: str, locale: str, medicines: list[str], contacts: list[dict] | None = None) -> tuple[dict, str]:
    """Rules first; the model only for language the rules cannot place."""
    d = rule_decision(text, medicines, contacts)
    if d:
        return d, "rules"
    try:
        d = model_provider().decide(text, locale, medicines)
    except Exception as e:  # provider down: stay useful without it
        log.warning("decision provider failed: %s", type(e).__name__)
        return {"intent": "unclear"}, "fallback"
    if d.get("intent") not in INTENTS:
        d = {"intent": "unclear"}
    if d["intent"] == "log_vital" and has_details(text):
        d = d | {"intent": "save_note", "date_text": d.get("date_text") or text}
    return d, "model"


def _match_name(spoken: str | None, label: str) -> bool:
    if not spoken:
        return True
    a, b = spoken.lower().strip(), label.lower()
    first = re.split(r"[\s\-]", b)[0]
    if a.split()[0][:4] == first[:4] and len(first) >= 3:
        return True
    return difflib.SequenceMatcher(None, re.split(r"[\s\-]", a)[0], first).ratio() >= 0.75


def _in_window(tod: str | None, hhmm: str, due: datetime, now: datetime) -> bool:
    h = int(hhmm[:2])
    return {
        None: True,
        "morning": 4 <= h < 12,
        "afternoon": 12 <= h < 17,
        "evening": 16 <= h < 21,
        "night": h >= 19 or h < 4,
        "now": abs((due - now).total_seconds()) <= 3 * 3600,
    }.get(tod, True)


def occurrence_label(o: dict, loc: str) -> dict:
    return {"name": o["label_name"], "dose": o["label_dose"], "time": replies.fmt_time(o["local_time"], loc)}


def new_proposal(cur, actor_id, patient_id, action: str, target: dict | None, payload: dict) -> dict:
    ttl = settings().proposal_ttl_seconds
    cur.execute(
        "insert into voice_proposals (actor_account, patient_id, action, target_id, target_revision, payload, expires_at)"
        " values (%s,%s,%s,%s,%s,%s, now() + make_interval(secs => %s)) returning id, action, expires_at",
        (actor_id, patient_id, action, target and target["id"], target and target["revision"], Jsonb(payload), ttl),
    )
    return cur.fetchone()


def resolve_dose(cur, actor_id, p: dict, d: dict, loc: str, choice_id=None) -> dict:
    tz = ZoneInfo(p["time_zone"])
    now = datetime.now(tz)
    action = d.get("dose_action") or "taken"
    cur.execute(
        "select * from dose_occurrences where patient_id = %s and due_at between %s and %s and state <> 'canceled'"
        " order by due_at",
        (p["id"], now - timedelta(hours=30), now + timedelta(hours=18)),
    )
    rows = cur.fetchall()
    if choice_id:
        rows = [o for o in rows if str(o["id"]) == str(choice_id)]
        named = rows
    else:
        named = [o for o in rows if _match_name(d.get("medicine"), o["label_name"])]
        tod = d.get("time_of_day") or (None if d.get("medicine") else "now")
        named = [o for o in named if _in_window(tod, o["local_time"], o["due_at"], now)]
    open_ = [o for o in named if o["state"] == "pending" and logic.can_confirm(o, now)]
    # Prefer today's doses when the same medicine also matches yesterday.
    if len(open_) > 1:
        todays = [o for o in open_ if o["local_date"] == now.date()]
        open_ = todays or open_
        if d.get("medicine") and len({o["label_name"] for o in open_}) == 1 and not d.get("time_of_day"):
            # Same medicine, several times: the most recent due one.
            due = [o for o in open_ if o["due_at"] <= now + timedelta(minutes=logic.EARLY_MINUTES)]
            open_ = due[-1:] or open_[:1]
    if len(open_) == 1:
        o = open_[0]
        prop = new_proposal(cur, actor_id, p["id"], f"dose_{action}", o, {"local_time": o["local_time"]})
        return {
            "intent": "dose_report",
            "display_text": replies.say(loc, f"confirm_{action}", **occurrence_label(o, loc)),
            "proposal": {**prop, "summary": occurrence_label(o, loc) | {"occurrence_id": o["id"], "dose_action": action}},
        }
    if len(open_) > 1:
        return {
            "intent": "dose_report",
            "display_text": replies.say(loc, "choose_dose"),
            "choices": [{"occurrence_id": o["id"], "dose_action": action, **occurrence_label(o, loc)} for o in open_[:4]],
        }
    recorded = [o for o in named if o["state"] in ("taken", "skipped") and o["local_date"] == now.date()]
    if recorded:
        return {"intent": "dose_report", "display_text": replies.say(loc, "already", **occurrence_label(recorded[-1], loc))}
    future = [o for o in named if o["state"] == "pending" and o["due_at"] > now]
    if future and d.get("medicine"):
        return {"intent": "dose_report", "display_text": replies.say(loc, "not_due", **occurrence_label(future[0], loc))}
    return {"intent": "dose_report", "display_text": replies.say(loc, "no_match_dose"), "static_key": "no_match_dose"}


def answer_schedule(cur, p: dict, loc: str) -> dict:
    tz = ZoneInfo(p["time_zone"])
    now = datetime.now(tz)
    cur.execute(
        "select * from dose_occurrences where patient_id = %s and local_date = %s and state <> 'canceled' order by due_at",
        (p["id"], now.date()),
    )
    rows = cur.fetchall()
    if not rows:
        return {"intent": "schedule_question", "display_text": replies.say(loc, "nothing_today"), "static_key": "nothing_today"}
    status = [(o, logic.display_status(o, now)) for o in rows]
    fmt = lambda os: ", ".join(f"{o['label_name']} ({replies.fmt_time(o['local_time'], loc)})" for o in os)
    parts = []
    overdue = [o for o, s in status if s == "overdue"]
    due = [o for o, s in status if s == "due"]
    upcoming = [o for o, s in status if s == "upcoming"]
    if overdue:
        parts.append(replies.say(loc, "overdue", items=fmt(overdue)))
    if due:
        parts.append(replies.say(loc, "due_now", items=fmt(due)))
    if upcoming and not due:
        parts.append(replies.say(loc, "next", **occurrence_label(upcoming[0], loc)))
    if not parts:
        return {"intent": "schedule_question", "display_text": replies.say(loc, "all_done"), "static_key": "all_done"}
    return {"intent": "schedule_question", "display_text": " ".join(parts),
            "items": [logic.occurrence_view(o, now) for o in overdue + due + upcoming[:1]]}


def propose_note(cur, actor_id, p: dict, d: dict, text: str, loc: str) -> dict:
    tz = ZoneInfo(p["time_zone"])
    today = datetime.now(tz).date()
    on, how = dates.resolve(d.get("date_text") or text, today)
    if on > today:
        on, how = today, "default"
    # The patient's own words, whole: only a leading "note"/"remember" is
    # dropped (never the model's paraphrase). Key details are extracted
    # from this text after saving; readings in it also go to Vitals.
    body = strip_note_lead(text)[:2000]
    readings = [r.as_dict() for r in parse_readings(body)]
    say = replies.say(loc, "confirm_note", date=replies.fmt_date(on, loc), text=body)
    if readings:
        say += " " + replies.say(loc, "note_readings", readings=replies.fmt_readings(readings, loc))
    prop = new_proposal(cur, actor_id, p["id"], "save_note", None, {"observed_on": str(on), "body": body, "date_how": how})
    return {
        "intent": "save_note",
        "display_text": say,
        "proposal": {**prop, "summary": {"observed_on": on, "body": body, "date_how": how, "readings": readings,
                                         "date_label": replies.fmt_date(on, loc)}},
    }


def propose_vital(cur, actor_id, p: dict, text: str, loc: str) -> dict:
    readings = [r.as_dict() for r in parse_readings(text)]
    if not readings:
        return {"intent": "log_vital", "display_text": replies.say(loc, "vital_unclear"), "static_key": "vital_unclear"}
    tz = ZoneInfo(p["time_zone"])
    now = datetime.now(tz)
    label = replies.fmt_readings(readings, loc)
    prop = new_proposal(cur, actor_id, p["id"], "save_vital", None,
                        {"readings": readings, "measured_at": now.isoformat()})
    return {
        "intent": "log_vital",
        "display_text": replies.say(loc, "confirm_vital", date=replies.fmt_date(now.date(), loc), readings=label),
        "proposal": {**prop, "summary": {"readings": readings, "label": label, "measured_at": now,
                                         "time": replies.fmt_time(now.strftime("%H:%M"), loc)}},
    }


def propose_call(cur, actor_id, p: dict, d: dict, text: str, loc: str) -> dict:
    """Who to call and what to tell them, confirmed before any call."""
    cur.execute("select id, name from help_contacts where patient_id = %s and removed_at is null order by created_at",
                (p["id"],))
    contacts = cur.fetchall()
    if not contacts:
        return {"intent": "call_contact", "display_text": replies.say(loc, "call_no_contacts"), "navigate": "/help"}
    c = relay.find_contact(d.get("query") or "", contacts) or relay.find_contact(text, contacts)
    issue = (d.get("note_text") or relay.issue_from(text, c)).strip()[:300]
    if not c:
        return {"intent": "call_contact", "display_text": replies.say(loc, "call_who"), "issue": issue,
                "contact_choices": [{"id": x["id"], "name": x["name"]} for x in contacts[:5]]}
    prop = new_proposal(cur, actor_id, p["id"], "call_contact", None, {"contact_id": str(c["id"]), "issue": issue})
    return {
        "intent": "call_contact",
        "display_text": replies.say(loc, "confirm_call" if issue else "confirm_call_plain", name=c["name"], text=issue),
        "proposal": {**prop, "summary": {"contact_id": c["id"], "contact_name": c["name"], "issue": issue}},
    }


QUESTION_WORDS = re.compile(
    r"\b(when|did|i|my|what|was|the|last|time|note|noted|write|wrote|say|said|about|a|an|of|kab|tha|thi|hua|mera|meri|"
    r"maine|kya|likha)\b|कब|था|थी|हुआ|मेरा|मेरी|मैंने|क्या|लिखा|ఎప్పుడు|నా|ఏం|రాశాను|[?.,!]", re.IGNORECASE)


def find_notes(cur, p: dict, d: dict, text: str, loc: str) -> dict:
    tz = ZoneInfo(p["time_zone"])
    today = datetime.now(tz).date()
    on, how = dates.resolve(d.get("date_text") or "", today) if d.get("date_text") else (today, "default")
    q = d.get("query") or text
    terms = [w for w in QUESTION_WORDS.sub(" ", q).split() if len(w) > 2]
    # Drop date words from the search terms; the date filter handles them.
    rows = []
    for term in terms or [""]:
        found = search_notes(cur, p["id"], term or None, on if how != "default" else None, None, None, limit=10)
        rows += [r for r in found if r["id"] not in {x["id"] for x in rows}]
    if not terms and how == "default":
        rows = []
    rows.sort(key=lambda r: (r["observed_on"], r["created_at"]), reverse=True)
    if not rows:
        return {"intent": "find_note", "display_text": replies.say(loc, "notes_none"), "notes": []}
    latest = rows[0]
    key = "notes_found" if len(rows) == 1 else "notes_choose"
    return {
        "intent": "find_note",
        "display_text": replies.say(loc, key, n=len(rows), date=replies.fmt_date(latest["observed_on"], loc), text=latest["body"][:200]),
        "notes": rows[:5],
    }


def store_turn(cur, actor_id, patient_id, loc: str, text: str) -> str:
    cur.execute(
        "insert into voice_turns (actor_account, patient_id, locale, reply_text, expires_at)"
        " values (%s,%s,%s,%s, now() + make_interval(secs => %s)) returning id",
        (actor_id, patient_id, loc, text, settings().speech_ttl_seconds),
    )
    return cur.fetchone()["id"]


def utc_now() -> datetime:
    return datetime.now(UTC)
