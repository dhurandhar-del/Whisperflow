"""Voice turns: grounded answers, confirmation before any write, stale and
expired proposals, choices, notes, speech, limits and the concurrency lease."""

from datetime import date, timedelta

from conftest import local_hhmm


def turn(u, text, **kw):
    r = u.post("/v2/voice/turns", json={"text": text, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def confirm(u, prop_id, key=None):
    return u.post(f"/v2/voice/proposals/{prop_id}/confirm", headers=key or u.key())


def test_schedule_question_grounded_in_rows(make_user):
    u = make_user(name="Q", locale="hi")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -10)]},
               {"medicine_name": "Atorva 10", "times": [local_hhmm(u.tz, 240)]}])
    r = turn(u, "अभी कौन सी दवा लेनी है?")
    assert r["intent"] == "schedule_question" and r["locale"] == "hi"
    assert "Telma 40" in r["display_text"] and "अभी" in r["display_text"]
    assert r["speech_url"].endswith("/speech")


def test_hinglish_dose_report_needs_confirmation(make_user, owner):
    u = make_user(name="Hinglish", locale="hi")
    evening = local_hhmm(u.tz, -10)
    u.publish([{"medicine_name": "Telma 40", "dose_text": "1 tablet", "times": [evening]},
               {"medicine_name": "Glycomet 500", "times": [local_hhmm(u.tz, 240)]}])
    r = turn(u, "Maine abhi wali Telma le li")
    assert r["intent"] == "dose_report" and r["decided_by"] == "rules"
    p = r["proposal"]
    assert p["summary"]["name"] == "Telma 40" and p["summary"]["dose_action"] == "taken"
    assert "Telma 40" in r["display_text"]
    # Nothing written before confirmation.
    assert owner.execute("select count(*) as n from dose_events where occurrence_id = %s",
                         (p["summary"]["occurrence_id"],)).fetchone()["n"] == 0
    key = u.key()
    c1 = confirm(u, p["id"], key)
    assert c1.status_code == 200 and c1.json()["result"] == "dose_recorded"
    assert c1.json()["occurrence"]["status"] == "recorded"
    # Retry returns the same committed result.
    assert confirm(u, p["id"], key).json() == c1.json()
    # A new key cannot replay a consumed proposal.
    assert confirm(u, p["id"]).json()["error"]["code"] == "proposal_used"
    assert owner.execute("select count(*) as n from dose_events where occurrence_id = %s",
                         (p["summary"]["occurrence_id"],)).fetchone()["n"] == 1
    undo = c1.json()["undo"]
    r = u.post(f"/v2/doses/{undo['occurrence_id']}/events", headers=u.key(),
               json={"kind": "undo", "expected_revision": undo["expected_revision"]})
    assert r.json()["occurrence"]["state"] == "pending"


def test_ambiguous_dose_offers_choices(make_user):
    u = make_user(name="Choices")
    t = local_hhmm(u.tz, -10)
    u.publish([{"medicine_name": "Telma 40", "times": [t]}, {"medicine_name": "Ecosprin 75", "times": [t]}])
    r = turn(u, "I took my tablet now")
    assert r["intent"] == "dose_report" and len(r["choices"]) == 2 and "proposal" not in r
    pick = r["choices"][1]
    r2 = turn(u, None, choice_occurrence_id=pick["occurrence_id"], dose_action="taken")
    assert r2["proposal"]["summary"]["name"] == pick["name"]
    assert confirm(u, r2["proposal"]["id"]).status_code == 200


def test_stale_proposal_is_not_written(make_user):
    u = make_user(name="Stale")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -10)]}])
    prop = turn(u, "I took Telma")["proposal"]
    occ = u.today().json()["items"][0]
    u.post(f"/v2/doses/{occ['id']}/events", headers=u.key(), json={"kind": "taken", "expected_revision": occ["revision"]})
    r = confirm(u, prop["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "proposal_stale"


def test_expired_proposal(make_user, owner):
    u = make_user(name="Expired")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -10)]}])
    prop = turn(u, "I took Telma")["proposal"]
    owner.execute("update voice_proposals set expires_at = now() - interval '1 second' where id = %s", (prop["id"],))
    assert confirm(u, prop["id"]).status_code == 410


def test_other_account_cannot_confirm(make_user):
    a = make_user(name="Owner")
    b = make_user(name="Intruder")
    a.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(a.tz, -10)]}])
    prop = turn(a, "I took Telma")["proposal"]
    assert confirm(b, prop["id"]).status_code == 404


def test_future_dose_is_refused(make_user):
    u = make_user(name="Early")
    u.publish([{"medicine_name": "Atorva 10", "times": [local_hhmm(u.tz, 300)]}])
    r = turn(u, "I took my Atorva")
    assert "proposal" not in r and "too early" in r["display_text"]


def test_voice_note_and_find(make_user):
    u = make_user(name="Notes")
    r = turn(u, "Remember that I felt dizzy on Monday")
    assert r["intent"] == "save_note"
    s = r["proposal"]["summary"]
    today = date.fromisoformat(u.today().json()["local_date"])
    monday = today - timedelta(days=today.weekday())
    assert s["observed_on"] == str(monday) and s["date_how"] == "weekday"
    assert "dizzy" in s["body"] and "Remember" not in s["body"]
    c = confirm(u, r["proposal"]["id"]).json()
    assert c["result"] == "note_saved" and c["note"]["source"] == "voice"
    turn(u, "Remember that my sugar was 140 today")
    f = turn(u, "When did I feel dizzy?")
    assert f["intent"] == "find_note" and len(f["notes"]) == 1 and "dizzy" in f["notes"][0]["body"]


def test_multiple_notes_offer_a_choice(make_user):
    u = make_user(name="Multi")
    for d, body in (("2026-01-02", "Knee pain after walk"), ("2026-01-09", "Knee pain at night")):
        u.post("/v2/notes", headers=u.key(), json={"observed_on": d, "body": body})
    f = turn(u, "When did I have knee pain?")
    assert len(f["notes"]) == 2 and f["notes"][0]["observed_on"] == "2026-01-09"
    assert "2" in f["display_text"]


def test_help_and_visit_navigation(make_user):
    u = make_user(name="Nav")
    assert turn(u, "मदद चाहिए")["navigate"] == "/help"
    assert turn(u, "I want to see a doctor")["navigate"] == "/doctor"
    assert turn(u, "blah blah")["intent"] == "unclear"


def test_speech_is_private_and_expires(make_user, owner):
    a = make_user(name="Speaker")
    b = make_user(name="Listener")
    r = turn(a, "what do I take now")
    s = a.get(r["speech_url"])
    assert s.status_code == 200 and s.headers["content-type"] == "audio/mpeg"
    assert b.get(r["speech_url"]).status_code == 404
    owner.execute("update voice_turns set expires_at = now() - interval '1 second' where id = %s", (r["turn_id"],))
    assert a.get(r["speech_url"]).status_code == 404


def test_static_phrase_audio_cache(make_user):
    u = make_user(name="Cache")
    r1 = turn(u, "blah blah")
    u.get(r1["speech_url"])
    r2 = turn(u, "more blah")
    assert u.get(r2["speech_url"]).headers.get("x-speech-cache") == "hit"


def test_audio_upload_and_limits(make_user):
    u = make_user(name="Audio")
    r = u.post("/v2/voice/turns", files={"audio": ("t.webm", b"what do I take now", "audio/webm")},
               data={"locale": "en"})
    assert r.status_code == 200 and r.json()["transcript"] == "what do I take now"
    big = b"0" * (4 * 1024 * 1024 + 10)
    assert u.post("/v2/voice/turns", files={"audio": ("t.webm", big, "audio/webm")}).status_code == 413
    assert u.post("/v2/voice/turns", files={"audio": ("t.txt", b"x" * 300, "text/plain")}).status_code == 415
    empty = u.post("/v2/voice/turns", files={"audio": ("t.webm", b"", "audio/webm")}).json()
    assert empty["intent"] == "unclear" and empty["transcript"] == ""


def test_voice_concurrency_lease(make_user):
    from medimantra.ratelimit import client

    u = make_user(name="Lease")
    acct = u.get("/v2/me").json()["account"]["id"]
    client().set(f"lease:voice:{acct}", "someone-else", px=5000)
    r = u.post("/v2/voice/turns", json={"text": "hello"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "voice_busy" and r.json()["error"]["retryable"]
    client().delete(f"lease:voice:{acct}")
    assert u.post("/v2/voice/turns", json={"text": "hello"}).status_code == 200


def test_voice_rate_limit(make_user, monkeypatch):
    from medimantra.config import settings

    monkeypatch.setattr(settings(), "voice_turns_per_minute", 2)
    u = make_user(name="Limited")
    codes = [u.post("/v2/voice/turns", json={"text": "hi"}).status_code for _ in range(4)]
    assert codes[:2] == [200, 200] and 429 in codes[2:]


def test_redis_down_sheds_costly_requests(make_user, monkeypatch):
    import redis

    from medimantra import ratelimit

    u = make_user(name="NoRedis")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -10)]}])

    class Down:
        def eval(self, *a, **k):
            raise redis.ConnectionError("down")

        set = get = eval

    monkeypatch.setattr(ratelimit, "client", lambda: Down())
    r = u.post("/v2/voice/turns", json={"text": "hi"})
    assert r.status_code == 503 and r.json()["error"]["retryable"]
    # Today and manual actions keep working.
    assert u.today().status_code == 200


def test_model_outage_keeps_rules_working(make_user, monkeypatch):
    from medimantra.voice import service

    class Broken:
        name = "broken"

        def decide(self, *a):
            raise TimeoutError

    monkeypatch.setattr(service, "model_provider", lambda: Broken())
    u = make_user(name="Outage")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -10)]}])
    assert turn(u, "something unusual about my day")["intent"] == "unclear"
    assert "proposal" in turn(u, "I took Telma")


def test_telugu_dose_report(make_user):
    u = make_user(name="Telugu", locale="te")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -10)]}])
    r = turn(u, "నేను Telma వేసుకున్నాను")
    assert r["locale"] == "te" and r["proposal"]["summary"]["name"] == "Telma 40"
    assert "Telma 40" in r["display_text"]


def test_speech_failure_is_a_real_error(make_user, monkeypatch):
    from medimantra.voice import routes

    class NoSpeech:
        name = "broken"

        def speak(self, *a):
            raise TimeoutError
            yield b""

    u = make_user(name="Mute")
    u.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(u.tz, -10)]}])
    r = turn(u, "what do I take now")  # a personal reply, never cached
    monkeypatch.setattr(routes, "model_provider", lambda: NoSpeech())
    s = u.get(r["speech_url"])
    assert s.status_code == 503 and s.json()["error"]["code"] == "speech_unavailable"
