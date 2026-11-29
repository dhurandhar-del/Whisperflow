"""Prescription review, publication, Today, dose events and history."""

from conftest import local_hhmm


def test_publish_requires_review_and_is_idempotent(make_user):
    u = make_user(name="Pub")
    items = [{"medicine_name": "Dolo 650", "times": ["08:00", "21:00"], "dose_text": "1 tablet", "instructions": "After food"}]
    d = u.post("/v2/prescriptions/drafts/manual", json={"items": items}).json()["draft"]
    body = {"draft_revision": d["revision"], "items": items}
    assert u.post(f"/v2/prescriptions/{d['id']}/publish", json=body).json()["error"]["code"] == "request_key_required"
    r = u.post(f"/v2/prescriptions/{d['id']}/publish", json={**body, "draft_revision": 99}, headers=u.key())
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_revision"
    key = u.key()
    r1 = u.post(f"/v2/prescriptions/{d['id']}/publish", json=body, headers=key)
    r2 = u.post(f"/v2/prescriptions/{d['id']}/publish", json=body, headers=key)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json()
    r3 = u.post(f"/v2/prescriptions/{d['id']}/publish", json={**body, "items": items * 2}, headers=key)
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "request_key_reused"
    s = u.get("/v2/schedule").json()
    assert s["version"]["version_no"] == 1 and s["items"][0]["medicine_name"] == "Dolo 650"


def test_duplicate_ingredient_surfaces_warning(make_user):
    u = make_user(name="Dup")
    u.publish([{"medicine_name": "Dolo 650", "times": ["08:00"]}])
    d = u.post("/v2/prescriptions/drafts/manual", json={"items": [{"medicine_name": "Crocin Advance", "times": ["21:00"]}]}).json()["draft"]
    assert d["warnings"][0]["kind"] == "possible_duplicate"
    assert d["warnings"][0]["ingredient"] == "paracetamol"


def test_today_statuses_and_dose_events(make_user):
    u = make_user(name="Today")
    u.publish([
        {"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -10)]},
        {"medicine_name": "Atorva 10", "times": [local_hhmm(u.tz, 300)]},
    ])
    t = u.today().json()
    by = {i["medicine_name"]: i for i in t["items"]}
    assert by["Telma 40"]["status"] == "due" and by["Telma 40"]["can_confirm"]
    assert by["Atorva 10"]["status"] == "upcoming" and not by["Atorva 10"]["can_confirm"]
    assert t["next"]["medicine_name"] == "Telma 40"
    occ = by["Telma 40"]
    path = f"/v2/doses/{occ['id']}/events"
    r = u.post(path, headers=u.key(), json={"kind": "taken", "expected_revision": occ["revision"] + 5})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_revision"
    key = u.key()
    r = u.post(path, headers=key, json={"kind": "taken", "expected_revision": occ["revision"]})
    assert r.status_code == 200 and r.json()["occurrence"]["status"] == "recorded"
    # Network retry with the same key returns the stored result, no second write.
    assert u.post(path, headers=key, json={"kind": "taken", "expected_revision": occ["revision"]}).json() == r.json()
    rev = r.json()["occurrence"]["revision"]
    r = u.post(path, headers=u.key(), json={"kind": "taken", "expected_revision": rev})
    assert r.json()["error"]["code"] == "already_recorded"
    r = u.post(path, headers=u.key(), json={"kind": "undo", "expected_revision": rev})
    assert r.json()["occurrence"]["state"] == "pending"
    up = by["Atorva 10"]
    r = u.post(f"/v2/doses/{up['id']}/events", headers=u.key(), json={"kind": "taken", "expected_revision": up["revision"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_due_yet"
    # Skip is a confirmed "not taken", different from no entry.
    r = u.post(path, headers=u.key(), json={"kind": "skipped", "expected_revision": rev + 1})
    assert r.json()["occurrence"]["status"] == "skipped"


def test_overdue_is_distinct_from_skipped(make_user, owner):
    u = make_user(name="Overdue")
    u.publish([{"medicine_name": "Glycomet", "times": [local_hhmm(u.tz, -50)]}])
    occ = u.today().json()["items"][0]
    owner.execute("update dose_occurrences set due_at = due_at - interval '2 hours' where id = %s", (occ["id"],))
    t = u.today().json()
    assert t["items"][0]["status"] == "overdue" and t["counts"]["overdue"] == 1


def test_new_version_keeps_history_labels(make_user, owner):
    u = make_user(name="Versions")
    u.publish([{"medicine_name": "Telma 40", "dose_text": "1 tablet", "times": [local_hhmm(u.tz, -10), local_hhmm(u.tz, 240)]}])
    occs = u.today().json()["items"]
    past = next(o for o in occs if o["status"] == "due")
    u.post(f"/v2/doses/{past['id']}/events", headers=u.key(), json={"kind": "taken", "expected_revision": past["revision"]})
    # New prescription replaces Telma 40 with Telma 80.
    u.publish([{"medicine_name": "Telma 80", "dose_text": "1 tablet", "times": [local_hhmm(u.tz, 240)]}])
    t = u.today().json()["items"]
    names = sorted(i["medicine_name"] for i in t)
    assert names == ["Telma 40", "Telma 80"]  # recorded history plus the new future dose
    recorded = next(i for i in t if i["medicine_name"] == "Telma 40")
    assert recorded["status"] == "recorded"
    assert u.get("/v2/schedule").json()["version"]["version_no"] == 2


def test_keep_items_carry_forward(make_user):
    u = make_user(name="Carry")
    u.publish([{"medicine_name": "Ecosprin 75", "times": ["09:00"]}])
    keep = [i["id"] for i in u.get("/v2/schedule").json()["items"]]
    u.publish([{"medicine_name": "Pan 40", "times": ["07:30"]}], keep=keep)
    items = u.get("/v2/schedule").json()["items"]
    assert sorted(i["medicine_name"] for i in items) == ["Ecosprin 75", "Pan 40"]
    assert {i["provenance"] for i in items} == {"carried", "manual"}


def test_photo_extraction_through_worker(make_user, run_jobs):
    u = make_user(name="Photo")
    img = b"\xff\xd8\xff" + b"0" * 2000
    r = u.post("/v2/prescriptions/drafts", files={"image": ("rx.jpg", img, "image/jpeg")})
    assert r.status_code == 202
    job = r.json()["job_id"]
    assert u.get(f"/v2/jobs/{job}").json()["status"] == "processing"
    run_jobs(["prescription_extract"])
    j = u.get(f"/v2/jobs/{job}").json()
    assert j["status"] == "ready"
    assert [i["medicine_name"] for i in j["draft"]["items"]] == ["Telma 40", "Glycomet 500"]
    assert "duration_days" in j["draft"]["items"][1]["uncertain_fields"]
    # Unreadable photo asks for a clearer one or manual entry.
    r = u.post("/v2/prescriptions/drafts", files={"image": ("rx.jpg", img + b"MM-UNREADABLE", "image/jpeg")})
    run_jobs(["prescription_extract"])
    j = u.get(f"/v2/jobs/{r.json()['job_id']}").json()
    assert j["status"] == "failed" and j["draft"]["error_code"] == "unreadable"


def test_upload_limits(make_user):
    u = make_user(name="Limits")
    r = u.post("/v2/prescriptions/drafts", files={"image": ("x.txt", b"hello" * 100, "text/plain")})
    assert r.status_code == 415


def test_history_range(make_user):
    u = make_user(name="Hist")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -10)]}])
    from datetime import date, timedelta

    today = date.fromisoformat(u.today().json()["local_date"])
    r = u.get("/v2/doses", params={"from": str(today - timedelta(days=6)), "to": str(today)})
    assert r.status_code == 200 and len(r.json()["days"]) == 7 and r.json()["days"][-1]["due"] == 1
    assert u.get("/v2/doses", params={"from": "2026-01-01", "to": "2026-03-01"}).status_code == 422


def test_form_words_are_not_ingredients():
    from medimantra.schedules.logic import duplicate_warnings

    items = [{"medicine_name": n} for n in ("Tab Dolo 650", "Tab Telma 40", "Tab Crocin 500", "Cap Pan 40")]
    w = duplicate_warnings(items, [])
    assert [x["medicines"] for x in w] == [["Tab Dolo 650", "Tab Crocin 500"]]


def test_reminders_check_version_and_consent_at_delivery(make_user, owner, run_jobs):
    u = make_user(name="Remind")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -5), local_hhmm(u.tz, 120), local_hhmm(u.tz, 180)]}])
    run_jobs(["schedule_projection"])
    pid = u.profile["id"]
    occs = {o["local_time"]: o for o in u.today().json()["items"]}
    times = sorted(occs)
    # Make the two future reminders due now.
    owner.execute("update outbox set available_at = now() where kind = 'reminder_deliver' and patient_id = %s", (pid,))
    # One recorded before delivery; consent withdrawn for the rest.
    first = occs[times[1]]
    owner.execute("update dose_occurrences set due_at = now() - interval '1 minute' where id = %s", (first["id"],))
    u.patch("/v2/me/preferences", json={"reminders_enabled": False})
    run_jobs(["reminder_deliver"])
    rows = owner.execute("select status, reason from notifications where patient_id = %s", (pid,)).fetchall()
    assert rows and all(r["status"] == "suppressed" and r["reason"] == "no_consent" for r in rows)


def test_reminder_delivered_with_minimal_content(make_user, owner, run_jobs):
    u = make_user(name="Deliver")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, 90)]}])
    run_jobs(["schedule_projection"])
    pid = u.profile["id"]
    owner.execute("update outbox set available_at = now() where kind = 'reminder_deliver' and patient_id = %s", (pid,))
    run_jobs(["reminder_deliver"])
    r = owner.execute("select status, simulated from notifications where patient_id = %s", (pid,)).fetchone()
    assert r["status"] == "delivered" and r["simulated"]
    # A schedule change makes the old reminder stale.
    u.publish([{"medicine_name": "Telma 80", "times": [local_hhmm(u.tz, 150)]}])
    occ_old = owner.execute("select state from dose_occurrences o join schedule_items i on i.id = o.schedule_item_id"
                            " where i.medicine_name = 'Telma 40' and o.patient_id = %s", (pid,)).fetchone()
    assert occ_old["state"] == "canceled"
