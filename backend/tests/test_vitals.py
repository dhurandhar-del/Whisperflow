"""v3: vital readings, the health summary, notes that carry readings, voice
readings, the vitals family scope, the clinician day list and phone sign-in."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from conftest import local_hhmm

from medimantra.vitals.parse import parse_readings


def labels(text):
    return [(r.kind, r.value, r.value2, r.context) for r in parse_readings(text)]


def test_parser_languages_and_ranges():
    assert labels("BP 130 over 82") == [("bp", 130, 82, None)]
    assert labels("pulse 76 bpm and BP 128/82") == [("pulse", 76, None, None), ("bp", 128, 82, None)]
    assert labels("sugar 118 mg/dl fasting") == [("sugar", 118, None, "fasting")]
    assert labels("मेरा शुगर 140 खाने के बाद") == [("sugar", 140, None, "after_food")]
    assert labels("बीपी १३०/८४") == [("bp", 130, 84, None)]
    assert labels("బీపీ 130 ఓవర్ 80") == [("bp", 130, 80, None)]
    assert labels("weight 61.5 kg") == [("weight", 61.5, None, None)]
    # Never a reading: no keyword, wrong shape, or implausible.
    for text in ("took 2 tablets at 8", "sugar 130/80", "BP 82/130", "pressure 300/90", "pulse 7", "knee pain"):
        assert labels(text) == [], text


def add(u, **body):
    return u.post("/v2/vitals", headers=u.key(), json=body)


def test_vitals_crud_ranges_and_idempotency(make_user):
    u = make_user(name="Vitals")
    key = u.key()
    body = {"kind": "bp", "value": 130, "value2": 82}
    r1 = u.post("/v2/vitals", headers=key, json=body)
    r2 = u.post("/v2/vitals", headers=key, json=body)
    assert r1.status_code == 201 and r1.json() == r2.json()
    rd = r1.json()["reading"]
    assert rd["source"] == "typed" and rd["value"] == 130 and rd["value2"] == 82
    assert add(u, kind="bp", value=300, value2=82).json()["error"]["code"] == "vital_out_of_range"
    assert add(u, kind="sugar", value=118).json()["reading"]["context"] == "random"
    future = (datetime.now(ZoneInfo(u.tz)) + timedelta(hours=2)).isoformat()
    assert add(u, kind="pulse", value=70, measured_at=future).json()["error"]["code"] == "measured_in_future"
    old = (datetime.now(ZoneInfo(u.tz)) - timedelta(days=40)).isoformat()
    assert add(u, kind="pulse", value=70, measured_at=old).json()["error"]["code"] == "measured_too_old"
    listed = u.get("/v2/vitals").json()
    assert {r["kind"] for r in listed["readings"]} == {"bp", "sugar"} and listed["is_owner"]
    assert u.delete(f"/v2/vitals/{rd['id']}", params={"expected_revision": 9}).status_code == 409
    assert u.delete(f"/v2/vitals/{rd['id']}", params={"expected_revision": 1}).status_code == 200
    assert [r["kind"] for r in u.get("/v2/vitals").json()["readings"]] == ["sugar"]


def test_note_readings_follow_the_note(make_user):
    u = make_user(name="NoteVitals")
    today = datetime.now(ZoneInfo(u.tz)).date().isoformat()
    n = u.post("/v2/notes", headers=u.key(), json={"observed_on": today, "body": "BP at home 132/84 this morning"}).json()["note"]
    assert [(v["kind"], v["value"], v["value2"]) for v in n["vitals"]] == [("bp", 132, 84)]
    rd = u.get("/v2/vitals").json()["readings"][0]
    assert rd["source"] == "note" and rd["note_id"] == n["id"]
    # A reading from a note is changed through the note, not directly.
    assert u.delete(f"/v2/vitals/{rd['id']}", params={"expected_revision": 1}).json()["error"]["code"] == "reading_from_note"
    n2 = u.patch(f"/v2/notes/{n['id']}", json={"expected_revision": 1, "body": "BP 128/80, pulse 72"}).json()["note"]
    assert sorted(v["kind"] for v in n2["vitals"]) == ["bp", "pulse"]
    assert len(u.get("/v2/vitals").json()["readings"]) == 2
    u.delete(f"/v2/notes/{n['id']}", params={"expected_revision": 2})
    assert u.get("/v2/vitals").json()["readings"] == []


def test_voice_reading_needs_confirmation(make_user):
    u = make_user(name="VoiceVital")
    r = u.post("/v2/voice/turns", json={"text": "BP 130 over 82 and pulse 76"}).json()
    assert r["intent"] == "log_vital" and r["proposal"]["action"] == "save_vital"
    assert [x["kind"] for x in r["proposal"]["summary"]["readings"]] == ["bp", "pulse"]
    assert u.get("/v2/vitals").json()["readings"] == []  # nothing written before confirm
    c = u.post(f"/v2/voice/proposals/{r['proposal']['id']}/confirm", headers=u.key()).json()
    assert c["result"] == "vital_saved" and {x["source"] for x in c["readings"]} == {"voice"}
    assert len(u.get("/v2/vitals").json()["readings"]) == 2
    hi = u.post("/v2/voice/turns", json={"text": "बीपी 130 पर 84"}).json()
    assert hi["intent"] == "log_vital" and hi["locale"] == "hi" and "बीपी" in hi["display_text"]
    # A note that mentions a reading stays a note.
    assert u.post("/v2/voice/turns", json={"text": "Note: BP 132/84 after walk"}).json()["intent"] == "save_note"


def test_health_summary_maths(make_user, owner):
    u = make_user(name="Summary")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -5)]}])
    occ = u.today().json()["items"][0]
    u.post(f"/v2/doses/{occ['id']}/events", headers=u.key(), json={"kind": "taken", "expected_revision": occ["revision"]})
    add(u, kind="bp", value=128, value2=82)
    owner.execute("insert into vital_targets (patient_id, kind, low, high, low2, high2, set_by)"
                  " values (%s, 'bp', 90, 140, 60, 90, 'Dr. Test')", (u.profile["id"],))
    s = u.get("/v2/health/summary").json()
    assert s["is_owner"] and len(s["doses"]["days"]) == 7
    assert s["doses"]["taken"] == 1 and s["doses"]["due"] == 1 and s["doses"]["pct"] == 100
    assert s["vitals"]["latest"]["bp"]["value"] == 128
    assert s["vitals"]["targets"]["bp"]["set_by"] == "Dr. Test"
    assert s["notes"]["count"] == 0


def test_family_vitals_scope(make_user):
    patient = make_user(name="Kamala")
    add(patient, kind="bp", value=128, value2=82)
    patient.post("/v2/notes", headers=patient.key(), json={
        "observed_on": datetime.now(ZoneInfo(patient.tz)).date().isoformat(), "body": "Knee pain", "shared_with_family": True})
    son = make_user(name="Ravi", kind="family")
    inv = patient.post("/v2/family/invites", json={"email": son.email, "relationship": "Son", "scopes": ["doses", "notes"]}).json()
    son.post("/v2/family/invites/accept", json={"token": inv["accept_url"].rsplit("/", 1)[1]})
    pid = patient.profile["id"]
    # Without the vitals scope: no readings, and the summary section is null.
    assert son.get("/v2/vitals", params={"patient_id": pid}).status_code == 404
    s = son.get("/v2/health/summary", params={"patient_id": pid}).json()
    assert s["vitals"] is None and s["notes"]["count"] == 1 and s["doses"] is not None
    assert s["notes"]["recent"][0]["shared_with"] == []  # share chips are for the owner
    # The owner sees who can read the note.
    note = patient.get("/v2/notes").json()["notes"][0]
    assert note["shared_with"] == [{"kind": "family", "name": "Ravi"}]
    # Widening the grant takes effect on the next read.
    grant = patient.get("/v2/family/sharing").json()["grants"][0]
    r = patient.patch(f"/v2/family/grants/{grant['id']}", json={"scopes": ["doses", "notes", "vitals"]})
    assert r.status_code == 200 and "vitals" in r.json()["grant"]["scopes"]
    assert son.get("/v2/vitals", params={"patient_id": pid}).json()["readings"][0]["value"] == 128
    # Family cannot write.
    assert son.post("/v2/vitals", headers=son.key(), json={"kind": "pulse", "value": 70}).status_code == 403


def test_clinician_day_list_and_packet_vitals(make_user, owner, run_jobs):
    from test_visits import clinician, slot_for

    u = make_user(name="Lakshmi")
    owner.execute("update patient_profiles set birth_year = 1961 where id = %s", (u.profile["id"],))
    u.publish([{"medicine_name": "Thyronorm 50", "times": ["07:00"]}])
    add(u, kind="weight", value=58.2)
    sel = {"note_ids": [], "include_schedule": True, "include_doses": True, "include_vitals": True}
    pv = u.post("/v2/visits/preview", json=sel).json()
    assert pv["preview"]["vitals"][0]["kind"] == "weight" and pv["preview"]["patient"]["age"] is not None
    s = slot_for(u)
    appt = u.post("/v2/visits", headers=u.key(), json={**sel, "slot_id": s["id"], "preview_hash": pv["preview_hash"]}).json()
    appt_id = appt["appointment"]["id"]
    doc = clinician(make_user, owner)
    day = {v["id"]: v for v in doc.get("/v2/clinician/visits").json()["visits"]}
    assert day[appt_id]["status"] == "requested" and not day[appt_id]["packet_ready"]
    assert day[appt_id]["patient_name"] == "Lakshmi" and day[appt_id]["records_shared"] == 2
    assert doc.get(f"/v2/visits/{appt_id}/packet").status_code == 404  # still needs confirmation
    doc.post(f"/v2/clinician/visits/{appt_id}/decision", json={"approve": True})
    day = {v["id"]: v for v in doc.get("/v2/clinician/visits").json()["visits"]}
    assert day[appt_id]["status"] == "confirmed" and day[appt_id]["packet_ready"]
    recs = doc.get(f"/v2/visits/{appt_id}/packet").json()["records"]
    assert recs["vitals"][0]["value"] == 58.2 and len(recs["dose_days"]) == 7
    # A patient never sees the clinician list.
    assert u.get("/v2/clinician/visits").status_code == 403


def test_profile_voice_speed(make_user):
    u = make_user(name="Speed")
    assert u.get("/v2/me").json()["profile"]["voice_speed"] == "slow"
    r = u.patch("/v2/me/preferences", json={"voice_speed": "normal"})
    assert r.json()["profile"]["voice_speed"] == "normal"
    assert u.patch("/v2/me/preferences", json={"voice_speed": "fast"}).status_code == 422


def test_phone_sign_in(app):
    from fastapi.testclient import TestClient

    c = TestClient(app, base_url="http://testserver", headers={"Origin": "http://testserver"})
    assert c.post("/dev-idp/phone/start", json={"phone": "12345"}).status_code == 422
    start = c.post("/dev-idp/phone/start", json={"phone": "+91 98765 43210"}).json()
    assert start["sent"] and len(start["demo_code"]) == 6
    wrong = "000000" if start["demo_code"] != "000000" else "111111"
    r = c.post("/dev-idp/phone/verify", json={"phone": "9876543210", "code": wrong})
    assert r.status_code == 401 and r.json()["error"]["code"] == "otp_invalid"
    tok = c.post("/dev-idp/phone/verify", json={"phone": "9876543210", "code": start["demo_code"]}).json()["id_token"]
    assert c.post("/v2/session", json={"id_token": tok}).status_code == 200
    assert c.get("/v2/me").json()["account"]["email"] == "kamala.demo@example.com"
    # Single use.
    assert c.post("/dev-idp/phone/verify", json={"phone": "9876543210", "code": start["demo_code"]}).status_code == 410
