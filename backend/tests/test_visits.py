"""Doctor preparation and simulated teleconsultation."""

import json
import time
import uuid

from medimantra.providers import simulated
from medimantra.webhooks import sign


def prepare(u, note_ids=None):
    r = u.post("/v2/visits/preview", json={"note_ids": note_ids or [], "include_schedule": True, "include_doses": True})
    assert r.status_code == 200
    return r.json()


def book(u, slot_id, preview, note_ids=None, note=None):
    return u.post("/v2/visits", headers=u.key(), json={
        "slot_id": slot_id, "note_ids": note_ids or [], "include_schedule": True, "include_doses": True,
        "preview_hash": preview["preview_hash"], "note": note})


def clinician(make_user, owner, email="asha.rao@clinic.example.com"):
    """Signs in exactly as the browser does, through the emulator."""
    from fastapi.testclient import TestClient

    from medimantra.main import app

    c = TestClient(app, base_url="http://testserver", headers={"Origin": "http://testserver"})
    tok = c.post("/dev-idp/token", json={"email": email}).json()["id_token"]
    c.post("/v2/session", json={"id_token": tok})
    assert c.get("/v2/me").json()["role"] == "clinician"
    return c


def slot_for(u, provider_name="Asha"):
    slots = u.get("/v2/visits/slots").json()["slots"]
    return next(s for s in slots if provider_name in s["display_name"])


def partner_slot(u, owner):
    """A provider with no doctor login: booked through the simulated consultation provider."""
    from datetime import UTC, datetime, timedelta

    prov = owner.execute("select id from providers where display_name = 'Partner Clinic'").fetchone()
    if not prov:
        prov = owner.execute("insert into providers (display_name, specialty, verified, simulated)"
                             " values ('Partner Clinic', 'General physician', true, true) returning id").fetchone()
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) + timedelta(days=2)
    for h in range(12):
        owner.execute("insert into visit_slots (provider_id, starts_at, ends_at) values (%s,%s,%s) on conflict do nothing",
                      (prov["id"], start + timedelta(hours=h), start + timedelta(hours=h, minutes=30)))
    return u.get("/v2/visits/slots", params={"provider_id": str(prov["id"])}).json()["slots"][0]


def approve(doc, appt, yes=True, note=None):
    return doc.post(f"/v2/clinician/visits/{appt}/decision", json={"approve": yes, "note": note})


def test_booking_confirmed_and_packet_scoped(make_user, owner, run_jobs):
    u = make_user(name="Visit")
    u.publish([{"medicine_name": "Telma 40", "times": ["08:00"]}])
    n = u.post("/v2/notes", headers=u.key(), json={"observed_on": "2026-01-03", "body": "Dizzy after Telma"}).json()["note"]
    u.post("/v2/notes", headers=u.key(), json={"observed_on": "2026-01-04", "body": "Not for the doctor"})
    pv = prepare(u, [n["id"]])
    assert [x["body"] for x in pv["preview"]["notes"]] == ["Dizzy after Telma"]
    s = slot_for(u)
    r = book(u, s["id"], pv, [n["id"]])
    assert r.status_code == 201 and r.json()["appointment"]["status"] == "requested"
    appt = r.json()["appointment"]["id"]
    doc = clinician(make_user, owner)
    # Not visible before the doctor approves.
    assert doc.get(f"/v2/visits/{appt}/packet").status_code == 404
    run_jobs(["visit_book"])  # a doctor with a login decides; nothing is auto-confirmed
    assert u.get("/v2/visits").json()["visits"][0]["status"] == "requested"
    assert approve(doc, appt).json()["appointment"]["status"] == "confirmed"
    assert u.get("/v2/visits").json()["visits"][0]["status"] == "confirmed"
    packet = doc.get(f"/v2/visits/{appt}/packet")
    assert packet.status_code == 200
    recs = packet.json()["records"]
    assert [x["body"] for x in recs["notes"]] == ["Dizzy after Telma"]
    assert recs["schedule"][0]["medicine_name"] == "Telma 40" and recs["dose_summary"]["note"] == "self_reported"
    assert packet.json()["patient"]["display_name"] == "Visit"
    # Another clinician and a family member see nothing.
    other = clinician(make_user, owner, "vikram.sethi@clinic.example.com")
    assert other.get(f"/v2/visits/{appt}/packet").status_code == 404
    stranger = make_user(name="Nosy", kind="family")
    assert stranger.get(f"/v2/visits/{appt}/packet").status_code == 404
    mine = [v for v in doc.get("/v2/clinician/visits").json()["visits"] if v["id"] == appt]
    assert len(mine) == 1 and mine[0]["patient_name"] == "Visit"
    # Revocation blocks the clinician promptly.
    u.post(f"/v2/visits/{appt}/packet/revoke")
    assert doc.get(f"/v2/visits/{appt}/packet").status_code == 404


def test_slot_conflict_returns_current_options(make_user):
    a = make_user(name="First")
    b = make_user(name="Second")
    s = slot_for(a, "Vikram")
    assert book(a, s["id"], prepare(a)).status_code == 201
    r = book(b, s["id"], prepare(b))
    assert r.status_code == 409 and r.json()["error"]["code"] == "slot_taken"
    assert s["id"] not in [x["id"] for x in r.json()["error"]["detail"]["slots"]]
    assert len(r.json()["error"]["detail"]["slots"]) > 0


def test_material_change_requires_fresh_preview(make_user):
    u = make_user(name="Changed")
    n = u.post("/v2/notes", headers=u.key(), json={"observed_on": "2026-01-03", "body": "Cough"}).json()["note"]
    pv = prepare(u, [n["id"]])
    u.patch(f"/v2/notes/{n['id']}", json={"expected_revision": 1, "body": "Cough and fever"})
    r = book(u, slot_for(u)["id"], pv, [n["id"]])
    assert r.status_code == 409 and r.json()["error"]["code"] == "preview_stale"
    assert r.json()["error"]["detail"]["preview"]["notes"][0]["body"] == "Cough and fever"


def test_failed_booking_releases_slot(make_user, run_jobs, owner):
    u = make_user(name="Fail")
    s = partner_slot(u, owner)
    appt = book(u, s["id"], prepare(u)).json()["appointment"]["id"]
    simulated.OVERRIDES[f"booking:{appt}"] = "failed"
    try:
        run_jobs(["visit_book"])
    finally:
        simulated.OVERRIDES.pop(f"booking:{appt}")
    assert u.get("/v2/visits").json()["visits"][0]["status"] == "failed"
    assert s["id"] in [x["id"] for x in u.get("/v2/visits/slots", params={"provider_id": s["provider_id"]}).json()["slots"]]


def _webhook(u_client, provider, event):
    raw = json.dumps(event).encode()
    ts = int(time.time())
    return u_client.post(f"/v2/webhooks/{provider}", content=raw,
                         headers={"x-mm-timestamp": str(ts), "x-mm-signature": sign(raw, ts), "content-type": "application/json"})


def test_unknown_outcome_reconciled_by_signed_webhook(make_user, owner, run_jobs):
    u = make_user(name="Unknown")
    appt = book(u, partner_slot(u, owner)["id"], prepare(u)).json()["appointment"]["id"]
    simulated.OVERRIDES[f"booking:{appt}"] = "unknown"
    try:
        run_jobs(["visit_book"])
    finally:
        simulated.OVERRIDES.pop(f"booking:{appt}")
    assert u.get("/v2/visits").json()["visits"][0]["status"] == "requested"
    ref = owner.execute("select provider_ref from appointments where id = %s", (appt,)).fetchone()["provider_ref"]
    bad = u.c.post("/v2/webhooks/sim-consult", content=b"{}", headers={"x-mm-timestamp": str(int(time.time())), "x-mm-signature": "0" * 64})
    assert bad.status_code == 401
    ev = {"id": str(uuid.uuid4()), "type": "booking.status", "provider_ref": ref, "status": "confirmed"}
    assert _webhook(u.c, "sim-consult", ev).json() == {"ok": True}
    assert _webhook(u.c, "sim-consult", ev).json()["duplicate"] is True
    # A late, out-of-order failure cannot regress a confirmed visit.
    _webhook(u.c, "sim-consult", {**ev, "id": str(uuid.uuid4()), "status": "failed"})
    assert u.get("/v2/visits").json()["visits"][0]["status"] == "confirmed"


def test_cancel_visit(make_user):
    u = make_user(name="Cancel")
    s = slot_for(u, "Vikram")
    appt = book(u, s["id"], prepare(u)).json()["appointment"]["id"]
    assert u.post(f"/v2/visits/{appt}/cancel").json()["appointment"]["status"] == "canceled"
    assert u.post(f"/v2/visits/{appt}/cancel").status_code == 409


def test_deleted_note_leaves_packet(make_user, owner, run_jobs):
    u = make_user(name="Deleter")
    n = u.post("/v2/notes", headers=u.key(), json={"observed_on": "2026-01-03", "body": "Remove me"}).json()["note"]
    pv = prepare(u, [n["id"]])
    appt = book(u, slot_for(u)["id"], pv, [n["id"]]).json()["appointment"]["id"]
    doc = clinician(make_user, owner)
    approve(doc, appt)
    u.delete(f"/v2/notes/{n['id']}", params={"expected_revision": 1})
    assert doc.get(f"/v2/visits/{appt}/packet").json()["records"]["notes"] == []


def test_export_contains_own_records(make_user):
    u = make_user(name="Exporter")
    u.post("/v2/notes", headers=u.key(), json={"observed_on": "2026-01-03", "body": "Exported"})
    e = u.get("/v2/me/export").json()
    assert e["profile"]["display_name"] == "Exporter" and e["health_notes"][0]["body"] == "Exported"


def test_request_flow_doctor_list_note_and_decision(make_user, owner):
    u = make_user(name="Requester")
    docs = u.get("/v2/visits/doctors").json()["doctors"]
    vikram = next(d for d in docs if "Vikram" in d["display_name"])
    assert vikram["open_slots"] > 0 and vikram["next_open"]
    free = u.get("/v2/visits/slots", params={"provider_id": vikram["id"]}).json()["slots"]
    assert free and {s["provider_id"] for s in free} == {vikram["id"]}
    r = book(u, free[0]["id"], prepare(u), note="Chest feels tight when climbing stairs")
    assert r.status_code == 201 and r.json()["appointment"]["status"] == "requested"
    appt = r.json()["appointment"]["id"]
    # The slot is no longer free for anyone.
    assert free[0]["id"] not in [s["id"] for s in u.get("/v2/visits/slots", params={"provider_id": vikram["id"]}).json()["slots"]]

    doc = clinician(make_user, owner, "vikram.sethi@clinic.example.com")
    cal = doc.get("/v2/clinician/calendar").json()
    req = next(x for x in cal["requests"] if x["appointment_id"] == appt)
    assert req["patient_name"] == "Requester" and req["patient_note"] == "Chest feels tight when climbing stairs"
    assert any(x["appointment_id"] is None for x in cal["slots"])  # free slots are on the calendar too
    # Another doctor cannot decide it; a patient cannot either.
    asha = clinician(make_user, owner)
    assert approve(asha, appt).status_code == 409
    assert u.post(f"/v2/clinician/visits/{appt}/decision", json={"approve": True}).status_code == 403
    assert approve(doc, appt).json()["appointment"]["status"] == "confirmed"
    assert approve(doc, appt).status_code == 409  # only once
    v = u.get("/v2/visits").json()["visits"][0]
    assert v["status"] == "confirmed" and v["patient_note"] == "Chest feels tight when climbing stairs"
    assert doc.get(f"/v2/visits/{appt}/packet").status_code == 200


def test_declined_request_frees_the_slot(make_user, owner):
    u = make_user(name="Declined")
    s = slot_for(u, "Vikram")
    appt = book(u, s["id"], prepare(u)).json()["appointment"]["id"]
    doc = clinician(make_user, owner, "vikram.sethi@clinic.example.com")
    assert approve(doc, appt, yes=False, note="On leave that day, please pick Friday").json()["appointment"]["status"] == "declined"
    v = u.get("/v2/visits").json()["visits"][0]
    assert v["status"] == "declined" and v["doctor_note"] == "On leave that day, please pick Friday"
    assert s["id"] in [x["id"] for x in u.get("/v2/visits/slots", params={"provider_id": s["provider_id"]}).json()["slots"]]
