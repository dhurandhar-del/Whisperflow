"""Relay calls: "Call Ravi, I'm having a diabetes issue." Confirm first, call
the contact with the patient's words, record and classify the spoken reply."""

from test_twilio import AUTH, twilio  # noqa: F401 - the fixture
from twilio.request_validator import RequestValidator

from medimantra.help.relay import classify_reply, find_contact, issue_from
from medimantra.providers import twilio_calls


def add_contact(u, name="Ravi (son)", phone="+91 98765 00210"):
    return u.post("/v2/help/contacts", json={"name": name, "phone": phone, "auto_contact": False}).json()["contact"]


def turn(u, text):
    r = u.post("/v2/voice/turns", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def confirm(u, prop_id):
    r = u.post(f"/v2/voice/proposals/{prop_id}/confirm", headers=u.key())
    assert r.status_code == 200, r.text
    return r.json()


def test_who_and_what_from_one_sentence():
    contacts = [{"name": "Ravi (son)"}, {"name": "Priya Kumar"}]
    text = "Hey, call Ravi. I'm having a diabetes issue."
    assert find_contact(text, contacts)["name"] == "Ravi (son)"
    assert issue_from(text, contacts[0]) == "I'm having a diabetes issue"
    assert issue_from("Ravi ko call karo, mujhe chakkar aa raha hai", contacts[0]) == "mujhe chakkar aa raha hai"
    assert find_contact("call my son, I fell down", contacts)["name"] == "Ravi (son)"
    assert find_contact("call the doctor", contacts) is None


def test_reply_meanings():
    assert classify_reply("Yes, I'm on my way") == "on_the_way"
    assert classify_reply("haan main aa raha hoon") == "on_the_way"
    assert classify_reply("I'll be there in 20 minutes") == "getting_ready"
    assert classify_reply("मैं थोड़ी देर में आता हूँ") == "getting_ready"
    assert classify_reply("I'll call her now") == "will_call"
    assert classify_reply("Sorry, I can't come, I'm at work") == "cannot_come"
    assert classify_reply("okay") == "other"


def test_voice_call_is_confirmed_then_simulated_reply(make_user, run_jobs, owner):
    u = make_user(name="Kamala")
    c = add_contact(u)
    t = turn(u, "Hey, call Ravi. I'm having a diabetes issue.")
    assert t["intent"] == "call_contact" and t["proposal"]["action"] == "call_contact"
    assert t["proposal"]["summary"]["contact_name"] == "Ravi (son)"
    assert t["proposal"]["summary"]["issue"] == "I'm having a diabetes issue"
    assert u.get("/v2/help/relays").json()["relays"] == []  # nothing happens before Yes
    out = confirm(u, t["proposal"]["id"])
    assert out["result"] == "call_started" and out["relay"]["state"] == "queued"
    rid = out["relay"]["id"]
    run_jobs(["relay_call"])
    assert u.get(f"/v2/help/relays/{rid}").json()["relay"]["state"] == "calling"
    owner.execute("update outbox set available_at = now() where kind = 'relay_simulate'")
    run_jobs(["relay_simulate"])
    r = u.get(f"/v2/help/relays/{rid}").json()["relay"]
    assert r["state"] == "responded" and r["response_status"] == "on_the_way" and r["simulated"]
    assert r["contact"]["id"] == c["id"]
    # Another patient cannot see it.
    assert make_user(name="Other").get(f"/v2/help/relays/{rid}").status_code == 404


def test_unknown_person_asks_whom_to_call(make_user):
    u = make_user(name="Asks")
    add_contact(u)
    add_contact(u, name="Priya Kumar", phone="+91 98765 00211")
    t = turn(u, "call the neighbour, I need help with groceries")
    assert t["intent"] in ("call_contact", "help", "unclear")
    if t["intent"] == "call_contact":
        assert "proposal" not in t and {c["name"] for c in t["contact_choices"]} == {"Ravi (son)", "Priya Kumar"}


def test_twilio_call_speaks_message_and_records_reply(make_user, run_jobs, twilio, app):  # noqa: F811
    from fastapi.testclient import TestClient

    u = make_user(name="Kamala")
    add_contact(u)
    t = turn(u, "Call Ravi, my sugar is very high")
    rid = confirm(u, t["proposal"]["id"])["relay"]["id"]
    run_jobs(["relay_call"])
    sent = twilio._calls.created[-1]
    # The script is served by URL (trial accounts refuse inline TwiML).
    assert sent["to"] == "+919876500210" and "twiml" not in sent and sent["url"] == twilio_calls.relay_url(rid, "twiml")
    assert sent["status_callback"] == twilio_calls.relay_url(rid, "status")
    assert u.get(f"/v2/help/relays/{rid}").json()["relay"]["simulated"] is False

    hook = TestClient(app, base_url="http://testserver")

    def signed(kind, params, auth=AUTH):
        url = twilio_calls.relay_url(rid, kind)
        sig = RequestValidator(auth).compute_signature(url, params)
        return hook.post(f"/v2/webhooks/twilio/relay/{rid}/{kind}", data=params, headers={"X-Twilio-Signature": sig})

    # Twilio fetches the script: the patient's words, then listen for the answer.
    script = signed("twiml", {"CallSid": "CA1"})
    assert script.status_code == 200 and "my sugar is very high" in script.text
    assert twilio_calls.relay_url(rid, "reply") in script.text and 'input="speech"' in script.text
    assert signed("twiml", {"CallSid": "CA1"}, auth="wrong").status_code == 403

    # Forged requests change nothing.
    assert signed("reply", {"SpeechResult": "I can't come"}, auth="wrong").status_code == 403
    assert signed("status", {"CallStatus": "in-progress"}).status_code == 204
    assert u.get(f"/v2/help/relays/{rid}").json()["relay"]["state"] == "answered"
    ok = signed("reply", {"SpeechResult": "Haan main aa raha hoon", "Confidence": "0.9"})
    assert ok.status_code == 200 and "<Say" in ok.text
    r = u.get(f"/v2/help/relays/{rid}").json()["relay"]
    assert r["state"] == "responded" and r["response_status"] == "on_the_way"
    assert r["response_text"] == "Haan main aa raha hoon"
    # A late "completed" callback does not undo the recorded reply.
    signed("status", {"CallStatus": "completed"})
    assert u.get(f"/v2/help/relays/{rid}").json()["relay"]["state"] == "responded"


def test_twilio_unanswered_call(make_user, run_jobs, twilio, app):  # noqa: F811
    from fastapi.testclient import TestClient

    u = make_user(name="Kamala")
    add_contact(u)
    rid = confirm(u, turn(u, "Call Ravi, I fell down")["proposal"]["id"])["relay"]["id"]
    run_jobs(["relay_call"])
    params = {"CallStatus": "no-answer"}
    sig = RequestValidator(AUTH).compute_signature(twilio_calls.relay_url(rid, "status"), params)
    TestClient(app, base_url="http://testserver").post(
        f"/v2/webhooks/twilio/relay/{rid}/status", data=params, headers={"X-Twilio-Signature": sig})
    assert u.get(f"/v2/help/relays/{rid}").json()["relay"]["state"] == "no_answer"


def test_removing_a_used_contact_hides_it_and_keeps_history(make_user, run_jobs):
    """Remove on a contact with past calls hid nothing before: duplicates piled up."""
    u = make_user(name="Kamala")
    old = add_contact(u)
    rid = confirm(u, turn(u, "Call Ravi, I fell down")["proposal"]["id"])["relay"]["id"]
    u.post("/v2/help/contacts", json={"name": "Ravi (son)", "phone": "+91 98765 00210", "auto_contact": True})
    u.post("/v2/help/attempts", headers=u.key())  # an urgent-help attempt also refers to a contact
    assert u.delete(f"/v2/help/contacts/{old['id']}").status_code == 200
    names = [(c["name"], c["phone"]) for c in u.get("/v2/help/contacts").json()["contacts"]]
    assert names == [("Ravi (son)", "+91 98765 00210")]  # the removed one is gone from the list
    # History still names who was called.
    assert u.get(f"/v2/help/relays/{rid}").json()["relay"]["contact"]["name"] == "Ravi (son)"
    # A second Remove of the same contact is a clean not-found, not a crash.
    assert u.delete(f"/v2/help/contacts/{old['id']}").status_code == 404
    # The new contact is the one "Call Ravi" now uses.
    t = turn(u, "Call Ravi, my sugar is high")
    assert t["proposal"]["summary"]["contact_id"] != old["id"]


def test_unsigned_trial_requests_must_match_our_exact_call(make_user, run_jobs, twilio, app, owner):  # noqa: F811
    """Twilio trial accounts send webhooks without X-Twilio-Signature. Those are
    accepted only for our account and the exact call placed for this record."""
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from medimantra.config import settings

    u = make_user(name="Kamala")
    add_contact(u)
    rid = confirm(u, turn(u, "Call Ravi, I fell in the bathroom")["proposal"]["id"])["relay"]["id"]
    run_jobs(["relay_call"])
    sid = list(twilio._calls.status)[-1]
    ours = settings().twilio_account_sid
    hook = TestClient(app, base_url="http://testserver")
    script = lambda **p: hook.post(f"/v2/webhooks/twilio/relay/{rid}/twiml", data=p)  # noqa: E731

    assert script(AccountSid=ours, CallSid=sid).status_code == 200  # the exact call: accepted
    assert "I fell in the bathroom" in script(AccountSid=ours, CallSid=sid).text
    assert script(AccountSid=ours, CallSid="CA" + "9" * 32).status_code == 403  # another call
    assert script(AccountSid="AC" + "1" * 32, CallSid=sid).status_code == 403  # another account
    assert script(CallSid=sid).status_code == 403  # no account
    bad_sig = hook.post(f"/v2/webhooks/twilio/relay/{rid}/twiml", data={"AccountSid": ours, "CallSid": sid},
                        headers={"X-Twilio-Signature": "forged"})
    assert bad_sig.status_code == 403  # a wrong signature never falls back

    # The reply webhook follows the same rule, and records the answer.
    r = hook.post(f"/v2/webhooks/twilio/relay/{rid}/reply",
                  data={"AccountSid": ours, "CallSid": sid, "SpeechResult": "haan main aa raha hoon"})
    assert r.status_code == 200
    assert u.get(f"/v2/help/relays/{rid}").json()["relay"]["response_status"] == "on_the_way"

    # Call id not stored yet (a moment after placing the call): Twilio is asked.
    owner.execute("update help_relays set provider_ref = null where id = %s", (rid,))

    def fetch_ok(s):
        return SimpleNamespace(fetch=lambda: SimpleNamespace(account_sid=ours, to="+919876500210", status="in-progress"))

    import medimantra.providers.twilio_calls as tc
    real = tc.client
    tc.client = lambda: SimpleNamespace(calls=fetch_ok)
    try:
        assert script(AccountSid=ours, CallSid="CA" + "7" * 32).status_code == 200
        tc.client = lambda: SimpleNamespace(calls=lambda s: SimpleNamespace(
            fetch=lambda: SimpleNamespace(account_sid=ours, to="+911111111111", status="in-progress")))
        assert script(AccountSid=ours, CallSid="CA" + "7" * 32).status_code == 403  # wrong destination
    finally:
        tc.client = real



def test_finished_call_is_announced_aloud(make_user, run_jobs, owner):
    u = make_user(name="Kamala")
    add_contact(u)
    rid = confirm(u, turn(u, "Call Ravi, I fell down")["proposal"]["id"])["relay"]["id"]
    assert u.post(f"/v2/help/relays/{rid}/announce").json()["error"]["code"] == "relay_in_progress"
    run_jobs(["relay_call"])
    owner.execute("update outbox set available_at = now() where kind = 'relay_simulate'")
    run_jobs(["relay_simulate"])
    a = u.post(f"/v2/help/relays/{rid}/announce").json()
    assert a["display_text"] == "Ravi is on the way. They said: Okay, I'm on my way."
    speech = u.get(a["speech_url"])
    assert speech.status_code == 200 and speech.headers["content-type"] == "audio/mpeg"
    assert make_user(name="Other").post(f"/v2/help/relays/{rid}/announce").status_code == 404
