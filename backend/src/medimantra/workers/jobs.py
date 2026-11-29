"""Job handlers. Each runs outside any database transaction while it calls
a provider, and writes its outcome in a short transaction afterwards."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta

from psycopg.types.json import Jsonb

from ..db import enqueue, worker_tx
from ..providers import calls, connect, simulated, twilio_calls
from ..providers.models import model_provider
from ..schedules import logic

log = logging.getLogger("medimantra.workers")


class Hold(Exception):
    """Outcome unknown and repeating could duplicate an external effect."""


class Retry(Exception):
    pass


TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def prescription_extract(payload: dict) -> None:
    draft_id = payload["draft_id"]
    with worker_tx() as cur:
        cur.execute("select d.status, i.bytes, i.mime_type, d.patient_id from prescription_drafts d"
                    " left join draft_images i on i.draft_id = d.id where d.id = %s", (draft_id,))
        row = cur.fetchone()
    if not row or row["status"] != "processing":
        return
    if row["bytes"] is None:
        _draft_failed(draft_id, "image_expired")
        return
    try:
        result = model_provider().extract_prescription(bytes(row["bytes"]), row["mime_type"])
    except Exception as e:
        log.warning("extraction provider failed: %s", type(e).__name__)
        raise Retry("extraction provider") from e
    items = []
    for it in result.get("items", [])[:20]:
        name = (it.get("medicine_name") or "").strip()[:120]
        times = sorted({t for t in it.get("times", []) if TIME_RE.match(t)})[:6]
        if not name:
            continue
        uncertain = list(it.get("uncertain_fields") or [])
        if not times:
            times, uncertain = ["08:00"], sorted(set(uncertain) | {"times"})
        items.append({
            "medicine_name": name, "dose_text": (it.get("dose_text") or "")[:120],
            "instructions": (it.get("instructions") or "")[:300], "times": times,
            "duration_days": it.get("duration_days") if isinstance(it.get("duration_days"), int) and it["duration_days"] > 0 else None,
            "uncertain_fields": uncertain, "start_date": None,
        })
    with worker_tx() as cur:
        if not result.get("readable") or not items:
            cur.execute(
                "update prescription_drafts set status = 'failed', error_code = 'unreadable' where id = %s and status = 'processing'",
                (draft_id,),
            )
        else:
            cur.execute("select * from schedule_items i join schedule_versions v on v.id = i.schedule_version_id"
                        " where v.patient_id = %s and v.valid_to is null", (row["patient_id"],))
            warnings = logic.duplicate_warnings(items, cur.fetchall())
            cur.execute(
                "update prescription_drafts set status = 'ready', items = %s, warnings = %s, revision = revision + 1"
                " where id = %s and status = 'processing'",
                (Jsonb(items), Jsonb(warnings), draft_id),
            )
        cur.execute("delete from draft_images where draft_id = %s", (draft_id,))


def _draft_failed(draft_id: str, code: str) -> None:
    with worker_tx() as cur:
        cur.execute("update prescription_drafts set status = 'failed', error_code = %s where id = %s and status = 'processing'",
                    (code, draft_id))
        cur.execute("delete from draft_images where draft_id = %s", (draft_id,))


def schedule_projection(payload: dict) -> None:
    with worker_tx() as cur:
        cur.execute("select v.*, p.time_zone, p.id as pid from schedule_versions v join patient_profiles p on p.id = v.patient_id"
                    " where v.id = %s", (payload["schedule_version_id"],))
        v = cur.fetchone()
        if not v or v["valid_to"] is not None:
            return  # superseded: the newer version projects itself
        cur.execute("select * from schedule_items where schedule_version_id = %s", (v["id"],))
        items = cur.fetchall()
        patient = {"id": v["pid"], "time_zone": v["time_zone"]}
        logic.materialize(cur, patient, items, not_before=max(v["valid_from"], datetime.now(UTC) - timedelta(hours=1)))
        plan_reminders(cur, v["pid"])


def plan_reminders(cur, patient_id) -> None:
    cur.execute(
        "select id, due_at from dose_occurrences where patient_id = %s and state = 'pending'"
        " and due_at between now() and now() + interval '26 hours'",
        (patient_id,),
    )
    for o in cur.fetchall():
        enqueue(cur, "reminder_deliver", f"remind:{o['id']}", {"occurrence_id": str(o["id"])}, patient_id,
                delay_seconds=max(0, (o["due_at"] - datetime.now(UTC)).total_seconds()))


def reminder_deliver(payload: dict) -> None:
    with worker_tx() as cur:
        cur.execute(
            "select o.*, v.valid_to, p.reminders_enabled from dose_occurrences o join schedule_items i on i.id = o.schedule_item_id"
            " join schedule_versions v on v.id = i.schedule_version_id join patient_profiles p on p.id = o.patient_id where o.id = %s",
            (payload["occurrence_id"],),
        )
        o = cur.fetchone()
        if not o:
            return
        reason = None
        if o["valid_to"] is not None or o["state"] == "canceled":
            reason = "stale_schedule"
        elif o["state"] != "pending":
            reason = "already_recorded"
        elif not o["reminders_enabled"]:
            reason = "no_consent"
        elif o["due_at"] < datetime.now(UTC) - timedelta(hours=2):
            reason = "expired"
        if reason:
            cur.execute("insert into notifications (patient_id, occurrence_id, channel, status, reason) values (%s,%s,'push','suppressed',%s)"
                        " on conflict do nothing", (o["patient_id"], o["id"], reason))
            return
    # Minimal content: no medicine name leaves the app in the notification.
    out = simulated.notify(str(o["patient_id"]), "push", "Time for your medicine")
    with worker_tx() as cur:
        cur.execute("insert into notifications (patient_id, occurrence_id, channel, status, simulated) values (%s,%s,'push',%s,true)"
                    " on conflict do nothing", (o["patient_id"], o["id"], "delivered" if out.status == "delivered" else "failed"))


def visit_book(payload: dict) -> None:
    with worker_tx() as cur:
        cur.execute("select a.*, s.starts_at, pr.account_id as clinician_account from appointments a"
                    " join visit_slots s on s.id = a.slot_id join providers pr on pr.id = a.provider_id where a.id = %s",
                    (payload["appointment_id"],))
        a = cur.fetchone()
    if not a or a["status"] != "requested" or a["clinician_account"]:
        return  # a doctor with a login decides it themselves
    out = simulated.book_consultation(str(a["id"]), str(a["starts_at"]))
    with worker_tx() as cur:
        if out.status in ("confirmed", "failed"):
            cur.execute(
                "update appointments set status = %s, status_rank = 1, provider_ref = %s, updated_at = now()"
                " where id = %s and status = 'requested'",
                (out.status, out.provider_ref, a["id"]),
            )
            cur.execute("insert into audit_events (patient_id, action, resource_kind, resource_id) values (%s,%s,'appointment',%s)",
                        (a["patient_id"], f"visit.{out.status}", a["id"]))
        else:
            cur.execute("update appointments set provider_ref = %s, updated_at = now() where id = %s and status = 'requested'",
                        (out.provider_ref, a["id"]))
            enqueue(cur, "visit_reconcile", f"reconcile:{a['id']}", {"appointment_id": str(a["id"]), "provider_ref": out.provider_ref},
                    a["patient_id"], delay_seconds=60)


def visit_reconcile(payload: dict) -> None:
    status = simulated.OVERRIDES.get(f"reconcile:{payload['appointment_id']}", simulated.OVERRIDES.get("reconcile", "unknown"))
    with worker_tx() as cur:
        cur.execute("select status, created_at from appointments where id = %s", (payload["appointment_id"],))
        a = cur.fetchone()
        if not a or a["status"] != "requested":
            return
        if status in ("confirmed", "failed"):
            cur.execute("update appointments set status = %s, status_rank = 1, updated_at = now() where id = %s and status = 'requested'",
                        (status, payload["appointment_id"]))
            return
    raise Retry("booking outcome still unknown")


def help_dispatch(payload: dict) -> None:
    attempt_id = payload["attempt_id"]
    with worker_tx() as cur:
        # The atomic claim. A cancel that committed first leaves nothing to claim.
        cur.execute(
            "update help_attempts set state = 'dispatching', updated_at = now()"
            " where id = %s and state = 'scheduled' and cancel_deadline <= now() returning contact_id",
            (attempt_id,),
        )
        claimed = cur.fetchone()
        if not claimed:
            cur.execute("select state from help_attempts where id = %s", (attempt_id,))
            s = cur.fetchone()
            if s and s["state"] == "scheduled":
                raise Retry("cancel window still open")
            return
        cur.execute("select c.phone, p.display_name from help_contacts c join patient_profiles p on p.id = c.patient_id"
                    " where c.id = %s", (claimed["contact_id"],))
        row = cur.fetchone()
        phone = row["phone"]
    if calls.real():
        # Ringing: the attempt stays "dispatching" until Connect reports the
        # callee connected or the call ended (help_reconcile).
        try:
            out = calls.place_alert_call(attempt_id, phone, row["display_name"])
        except Exception as e:  # noqa: BLE001
            log.warning("alert call failed: %s", type(e).__name__)
            out = connect.Outcome("unknown", "")
        with worker_tx() as cur:
            cur.execute("update help_attempts set provider_ref = %s, updated_at = now() where id = %s and state = 'dispatching'",
                        (out.provider_ref or None, attempt_id))
            if out.provider_ref:
                enqueue(cur, "help_reconcile", f"help-reconcile:{attempt_id}",
                        {"attempt_id": attempt_id, "contact_id": out.provider_ref}, delay_seconds=8)
            else:
                cur.execute("update help_attempts set state = 'unknown', updated_at = now() where id = %s and state = 'dispatching'",
                            (attempt_id,))
        if not out.provider_ref:
            raise Hold("call outcome unknown")
        return
    try:
        out = simulated.place_call(attempt_id, phone)
    except Exception:
        out = simulated.Outcome("unknown", "")
    with worker_tx() as cur:
        state = out.status if out.status in ("connected", "failed") else "unknown"
        cur.execute("update help_attempts set state = %s, provider_ref = %s, updated_at = now() where id = %s and state = 'dispatching'",
                    (state, out.provider_ref or None, attempt_id))
        cur.execute("insert into audit_events (action, resource_kind, resource_id) values (%s, 'help_attempt', %s)",
                    (f"help.{state}", attempt_id))
    if state == "unknown":
        # Never silently retry an uncertain urgent call.
        raise Hold("call outcome unknown")


def help_reconcile(payload: dict) -> None:
    """Read an alert call's real outcome from the call provider. Retries (with backoff)
    while it rings; if it never resolves the job goes to review and the
    attempt stays 'unknown' — never reported as connected."""
    try:
        status = calls.call_outcome(payload["contact_id"])
    except Exception as e:  # noqa: BLE001
        log.warning("call status check failed: %s", type(e).__name__)
        status = "unknown"
    with worker_tx() as cur:
        if status in ("connected", "failed"):
            cur.execute("update help_attempts set state = %s, updated_at = now() where id = %s and state = 'dispatching'",
                        (status, payload["attempt_id"]))
            cur.execute("insert into audit_events (action, resource_kind, resource_id) values (%s, 'help_attempt', %s)",
                        (f"help.{status}", payload["attempt_id"]))
            return
    raise Retry("call still ringing")


def note_extract(payload: dict) -> None:
    """Key details from a note (symptoms, events, medicines, readings). The
    model call happens outside any transaction; a newer edit wins."""
    from ..memory.extract import extract
    from ..vitals import store as vitals_store
    from ..vitals.parse import Reading

    with worker_tx() as cur:
        cur.execute("select n.*, p.locale, p.time_zone, p.account_id from health_notes n"
                    " join patient_profiles p on p.id = n.patient_id where n.id = %s", (payload["note_id"],))
        n = cur.fetchone()
        if not n or n["deleted_at"] or n["revision"] != payload["revision"]:
            return
        cur.execute("select i.medicine_name from schedule_items i join schedule_versions v on v.id = i.schedule_version_id"
                    " where v.patient_id = %s and v.valid_to is null", (n["patient_id"],))
        meds = [r["medicine_name"] for r in cur.fetchall()]
    facts, how = extract(n["body"], n["locale"], meds)
    with worker_tx() as cur:
        cur.execute("update health_notes set facts = %s, facts_revision = %s where id = %s and revision = %s"
                    " and deleted_at is null returning id", (Jsonb(facts | {"by": how}), n["revision"], n["id"], n["revision"]))
        if not cur.fetchone():
            return  # edited or deleted meanwhile; that revision has its own job
        cur.execute("select kind from vital_readings where note_id = %s and deleted_at is null", (n["id"],))
        have = {r["kind"] for r in cur.fetchall()}
        p = {"id": n["patient_id"], "time_zone": n["time_zone"]}
        for v in facts["vitals"]:
            if v["kind"] in have:
                continue
            vitals_store.insert_reading(cur, n["account_id"], p, Reading(v["kind"], v["value"], v.get("value2"), v.get("context")),
                                        "note", vitals_store.note_time(p, n), n["id"])


def relay_call(payload: dict) -> None:
    """Phone the contact and pass on the patient's message (Twilio), or
    simulate the contact's answer when no call provider is configured."""
    rid = payload["relay_id"]
    with worker_tx() as cur:
        cur.execute("update help_relays set state = 'calling', updated_at = now() where id = %s and state = 'queued' returning *",
                    (rid,))
        r = cur.fetchone()
        if not r:
            return
        cur.execute("select c.name, c.phone, p.display_name from help_contacts c join patient_profiles p on p.id = c.patient_id"
                    " where c.id = %s", (r["contact_id"],))
        who = cur.fetchone()
    if not twilio_calls.enabled():
        with worker_tx() as cur:
            enqueue(cur, "relay_simulate", f"relay-sim:{rid}", {"relay_id": rid}, r["patient_id"], delay_seconds=6)
        return
    try:
        out = twilio_calls.place_relay_call(rid, who["phone"])
    except Exception as e:  # noqa: BLE001
        log.warning("relay call failed: %s", type(e).__name__)
        out = connect.Outcome("unknown", "")
    with worker_tx() as cur:
        if out.provider_ref:
            cur.execute("update help_relays set provider_ref = %s, simulated = false, updated_at = now() where id = %s",
                        (out.provider_ref, rid))
            # Reads the call's status if Twilio's callback doesn't arrive (trial
            # accounts send none); retries with backoff while the call is live.
            enqueue(cur, "relay_reconcile", f"relay-reconcile:{rid}", {"relay_id": rid}, r["patient_id"], delay_seconds=20)
        else:
            cur.execute("update help_relays set state = 'failed', simulated = false, updated_at = now() where id = %s", (rid,))


def relay_simulate(payload: dict) -> None:
    """Demo only: the contact 'answers' that they are on the way (marked simulated)."""
    with worker_tx() as cur:
        cur.execute("select locale from help_relays where id = %s", (payload["relay_id"],))
        r = cur.fetchone()
        text = {"hi": "हाँ, मैं आ रहा हूँ।", "te": "సరే, నేను వస్తున్నాను."}.get(r["locale"] if r else "en", "Okay, I'm on my way.")
        cur.execute("update help_relays set state = 'responded', response_text = %s, response_status = 'on_the_way',"
                    " response_at = now(), updated_at = now() where id = %s and state in ('calling', 'answered') and simulated",
                    (text, payload["relay_id"]))


def relay_reconcile(payload: dict) -> None:
    """If Twilio's callbacks were missed, read the call's final status."""
    with worker_tx() as cur:
        cur.execute("select * from help_relays where id = %s", (payload["relay_id"],))
        r = cur.fetchone()
    if not r or r["state"] not in ("calling", "answered") or not r["provider_ref"]:
        return
    status = twilio_calls.client().calls(r["provider_ref"]).fetch().status
    status = getattr(status, "value", status)
    with worker_tx() as cur:
        if status in ("busy", "no-answer"):
            cur.execute("update help_relays set state = 'no_answer', updated_at = now() where id = %s and state = 'calling'", (r["id"],))
        elif status in ("failed", "canceled"):
            cur.execute("update help_relays set state = 'failed', updated_at = now() where id = %s and state = 'calling'", (r["id"],))
        elif status == "completed":
            cur.execute("update help_relays set state = 'answered', updated_at = now() where id = %s and state = 'calling'", (r["id"],))
        else:
            raise Retry("relay call still in progress")


def maintenance(payload: dict) -> None:
    with worker_tx() as cur:
        cur.execute("delete from voice_proposals where expires_at < now() - interval '10 minutes'")
        cur.execute("delete from voice_turns where expires_at < now()")
        cur.execute("delete from draft_images where expires_at < now()")
        cur.execute("select v.id, p.id as pid, p.time_zone, v.valid_from from schedule_versions v"
                    " join patient_profiles p on p.id = v.patient_id where v.valid_to is null")
        for v in cur.fetchall():
            cur.execute("select * from schedule_items where schedule_version_id = %s", (v["id"],))
            logic.materialize(cur, {"id": v["pid"], "time_zone": v["time_zone"]}, cur.fetchall(),
                              not_before=max(v["valid_from"], datetime.now(UTC) - timedelta(hours=1)))
            plan_reminders(cur, v["pid"])


HANDLERS = {
    "prescription_extract": prescription_extract,
    "schedule_projection": schedule_projection,
    "reminder_deliver": reminder_deliver,
    "visit_book": visit_book,
    "visit_reconcile": visit_reconcile,
    "help_dispatch": help_dispatch,
    "help_reconcile": help_reconcile,
    "relay_call": relay_call,
    "note_extract": note_extract,
    "relay_simulate": relay_simulate,
    "relay_reconcile": relay_reconcile,
    "maintenance": maintenance,
}
