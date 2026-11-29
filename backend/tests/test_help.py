"""Urgent help: cancel window, atomic dispatch claim, verified outcomes."""

from medimantra.providers import simulated


def setup_contact(u):
    r = u.post("/v2/help/contacts", json={"name": "Ravi (son)", "phone": "+91 98765 43210", "auto_contact": True})
    assert r.status_code == 201
    return r.json()["contact"]


def start(u):
    return u.post("/v2/help/attempts", headers=u.key())


def expire_window(owner, attempt_id):
    owner.execute("update help_attempts set cancel_deadline = now() - interval '1 second' where id = %s", (attempt_id,))
    owner.execute("update outbox set available_at = now() where effect_key = %s", (f"help:{attempt_id}",))


def test_no_contact_offers_native_call(make_user):
    u = make_user(name="NoContact")
    r = start(u)
    assert r.status_code == 409 and r.json()["error"]["detail"]["native_call"] is True


def test_cancel_before_dispatch_wins(make_user, owner, run_jobs):
    u = make_user(name="Canceler")
    setup_contact(u)
    a = start(u).json()
    assert a["attempt"]["state"] == "scheduled" and a["attempt"]["recipient"]["name"] == "Ravi (son)"
    assert a["attempt"]["simulated"] is True and a["native_call"]["phone"]
    assert u.post(f"/v2/help/attempts/{a['attempt']['id']}/cancel").json()["attempt"]["state"] == "canceled"
    expire_window(owner, a["attempt"]["id"])
    run_jobs(["help_dispatch"])
    assert u.get(f"/v2/help/attempts/{a['attempt']['id']}").json()["attempt"]["state"] == "canceled"


def test_dispatch_after_window_then_cancel_is_refused(make_user, owner, run_jobs):
    u = make_user(name="Dispatch")
    setup_contact(u)
    a = start(u).json()["attempt"]
    # Inside the window, the worker leaves it alone.
    run_jobs(["help_dispatch"])
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "scheduled"
    expire_window(owner, a["id"])
    run_jobs(["help_dispatch"])
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "connected"
    r = u.post(f"/v2/help/attempts/{a['id']}/cancel")
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_dispatched"


def test_failed_and_unknown_outcomes(make_user, owner, run_jobs):
    u = make_user(name="Outcomes")
    setup_contact(u)
    a = start(u).json()["attempt"]
    simulated.OVERRIDES[f"call:{a['id']}"] = "failed"
    expire_window(owner, a["id"])
    run_jobs(["help_dispatch"])
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "failed"
    owner.execute("update help_attempts set created_at = now() - interval '1 hour' where id = %s", (a["id"],))
    b = start(u).json()["attempt"]
    simulated.OVERRIDES[f"call:{b['id']}"] = "unknown"
    expire_window(owner, b["id"])
    run_jobs(["help_dispatch"])
    assert u.get(f"/v2/help/attempts/{b['id']}").json()["attempt"]["state"] == "unknown"
    job = owner.execute("select status, attempts from outbox where effect_key = %s", (f"help:{b['id']}",)).fetchone()
    # Never silently retried.
    assert job["status"] == "held" and job["attempts"] == 1


def test_repeat_press_reuses_active_attempt(make_user):
    u = make_user(name="Repeat")
    setup_contact(u)
    a = start(u).json()["attempt"]["id"]
    assert start(u).json()["attempt"]["id"] == a
