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


def book(u, slot_id, preview, note_ids=None):
    return u.post("/v2/visits", headers=u.key(), json={
        "slot_id": slot_id, "note_ids": note_ids or [], "include_schedule": True, "include_doses": True,
        "preview_hash": preview["preview_hash"]})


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
    # Not visible before confirmation.
    assert doc.get(f"/v2/visits/{appt}/packet").status_code == 404
    run_jobs(["visit_book"])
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


def test_failed_booking_releases_slot(make_user, run_jobs):
    u = make_user(name="Fail")
    s = slot_for(u)
    appt = book(u, s["id"], prepare(u)).json()["appointment"]["id"]
    simulated.OVERRIDES[f"booking:{appt}"] = "failed"
    try:
        run_jobs(["visit_book"])
    finally:
        simulated.OVERRIDES.pop(f"booking:{appt}")
    assert u.get("/v2/visits").json()["visits"][0]["status"] == "failed"
    assert s["id"] in [x["id"] for x in u.get("/v2/visits/slots").json()["slots"]]


def _webhook(u_client, provider, event):
    raw = json.dumps(event).encode()
    ts = int(time.time())
    return u_client.post(f"/v2/webhooks/{provider}", content=raw,
                         headers={"x-mm-timestamp": str(ts), "x-mm-signature": sign(raw, ts), "content-type": "application/json"})


def test_unknown_outcome_reconciled_by_signed_webhook(make_user, owner, run_jobs):
    u = make_user(name="Unknown")
    appt = book(u, slot_for(u)["id"], prepare(u)).json()["appointment"]["id"]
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
    run_jobs(["visit_book"])
    u.delete(f"/v2/notes/{n['id']}", params={"expected_revision": 1})
    doc = clinician(make_user, owner)
    assert doc.get(f"/v2/visits/{appt}/packet").json()["records"]["notes"] == []


def test_export_contains_own_records(make_user):
    u = make_user(name="Exporter")
    u.post("/v2/notes", headers=u.key(), json={"observed_on": "2026-01-03", "body": "Exported"})
    e = u.get("/v2/me/export").json()
    assert e["profile"]["display_name"] == "Exporter" and e["health_notes"][0]["body"] == "Exported"
