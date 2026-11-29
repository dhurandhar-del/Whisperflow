"""Twilio calling: browser tokens, the signed voice webhook, and alert calls
(fake Twilio REST client; no account needed)."""

from types import SimpleNamespace

import jwt
import pytest
from twilio.request_validator import RequestValidator

from medimantra.config import settings
from medimantra.providers import twilio_calls

VOICE_URL = "https://api.example.test/v2/webhooks/twilio/voice"
AUTH = "test-auth-token"


class FakeCalls:
    def __init__(self):
        self.created = []
        self.status = {}

    def create(self, **kw):
        sid = f"CA{len(self.created):032d}"
        self.created.append(kw)
        self.status[sid] = "ringing"
        return SimpleNamespace(sid=sid)


class FakeTwilio:
    def __init__(self):
        self._calls = FakeCalls()

    @property
    def calls(self):
        fake = self._calls

        class Calls:
            def create(self, **kw):
                return fake.create(**kw)

            def __call__(self, sid):
                return SimpleNamespace(fetch=lambda: SimpleNamespace(status=fake.status[sid]))

        return Calls()


@pytest.fixture
def twilio(monkeypatch):
    s = settings()
    fields = ("call_provider", "twilio_account_sid", "twilio_auth_token", "twilio_api_key_sid", "twilio_api_key_secret",
              "twilio_twiml_app_sid", "twilio_caller_id", "twilio_voice_url", "help_cancel_seconds")
    saved = {f: getattr(s, f) for f in fields}
    s.call_provider, s.twilio_account_sid, s.twilio_auth_token = "twilio", "AC" + "0" * 32, AUTH
    s.twilio_api_key_sid, s.twilio_api_key_secret = "SK" + "1" * 32, "key-secret-for-tests-0123456789abcdef"
    s.twilio_twiml_app_sid, s.twilio_caller_id, s.twilio_voice_url = "AP" + "2" * 32, "+15005550006", VOICE_URL
    s.help_cancel_seconds = 0
    fake = FakeTwilio()
    monkeypatch.setattr(twilio_calls, "client", lambda: fake)
    yield fake
    for f, v in saved.items():
        setattr(s, f, v)


def add_contact(u, phone="+91 98765 00210"):
    r = u.post("/v2/help/contacts", json={"name": "Ravi (son)", "phone": phone, "auto_contact": True})
    assert r.status_code == 201, r.text
    return r.json()["contact"]


def make_due(owner, attempt_id):
    """End this attempt's cancel window by the database's clock (the host and
    the database container clocks can differ by a moment). Other tests'
    attempts are left alone."""
    owner.execute("update help_attempts set cancel_deadline = now() - interval '1 second' where id = %s", (attempt_id,))
    owner.execute("update outbox set available_at = now() where kind = 'help_dispatch' and status = 'pending'"
                  " and payload->>'attempt_id' = %s", (attempt_id,))


def signed_post(client, params, url=VOICE_URL, auth=AUTH):
    sig = RequestValidator(auth).compute_signature(url, params)
    return client.post("/v2/webhooks/twilio/voice", data=params, headers={"X-Twilio-Signature": sig})


def test_browser_token_is_scoped_to_our_twiml_app(make_user, twilio):
    u = make_user(name="Kamala")
    c = add_contact(u)
    assert u.get("/v2/help/contacts").json()["web_calling"] is True
    r = u.post("/v2/help/web-calls", headers=u.key(), json={"contact_id": c["id"]})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["provider"] == "twilio" and body["params"] == {"contact_id": c["id"]}
    claims = jwt.decode(body["token"], "key-secret-for-tests-0123456789abcdef", algorithms=["HS256"], options={"verify_aud": False})
    grant = claims["grants"]["voice"]
    assert grant["outgoing"]["application_sid"] == settings().twilio_twiml_app_sid
    assert "incoming" not in grant or not grant["incoming"].get("allow")
    assert claims["grants"]["identity"] == f"mm-{u.get('/v2/me').json()['account']['id']}"


def test_voice_webhook_dials_only_the_callers_own_contact(make_user, twilio, app):
    from fastapi.testclient import TestClient

    u = make_user(name="Kamala")
    c = add_contact(u)
    account = u.get("/v2/me").json()["account"]["id"]
    hook = TestClient(app, base_url="http://testserver")
    params = {"From": f"client:mm-{account}", "contact_id": c["id"], "CallSid": "CA1"}
    ok = signed_post(hook, params)
    assert ok.status_code == 200 and ok.headers["content-type"].startswith("application/xml")
    assert "<Number>+919876500210</Number>" in ok.text and 'callerId="+15005550006"' in ok.text
    # A forged or missing signature is refused.
    bad = signed_post(hook, params, auth="wrong-token")
    assert bad.status_code == 403 and "<Dial" not in bad.text
    # Another account cannot dial this patient's contact, even with a valid signature.
    other = make_user(name="Other")
    other_id = other.get("/v2/me").json()["account"]["id"]
    stolen = signed_post(hook, {"From": f"client:mm-{other_id}", "contact_id": c["id"], "CallSid": "CA2"})
    assert stolen.status_code == 200 and "<Dial" not in stolen.text


def test_alert_call_connected_only_when_answered(make_user, twilio, run_jobs, owner):
    u = make_user(name="Alert")
    add_contact(u)
    a = u.post("/v2/help/attempts", headers=u.key()).json()["attempt"]
    make_due(owner, a["id"])
    run_jobs(["help_dispatch"])
    sent = twilio._calls.created[-1]
    assert sent["to"] == "+919876500210" and sent["from_"] == "+15005550006"
    assert sent["url"] == twilio_calls.alert_url(a["id"])
    # Twilio fetches the alert message from our signed webhook.
    from fastapi.testclient import TestClient

    from medimantra.main import app as api

    sig = RequestValidator(AUTH).compute_signature(sent["url"], {"CallSid": "CA1"})
    script = TestClient(api, base_url="http://testserver").post(
        f"/v2/webhooks/twilio/alert/{a['id']}/twiml", data={"CallSid": "CA1"}, headers={"X-Twilio-Signature": sig})
    assert script.status_code == 200 and "Alert needs help" in script.text
    sid = next(iter(twilio._calls.status))
    owner.execute("update outbox set available_at = now() where kind = 'help_reconcile'")
    run_jobs(["help_reconcile"])
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "dispatching"
    twilio._calls.status[sid] = "completed"
    owner.execute("update outbox set available_at = now() where kind = 'help_reconcile'")
    run_jobs(["help_reconcile"])
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "connected"


def test_alert_call_no_answer_is_failed(make_user, twilio, run_jobs, owner):
    u = make_user(name="NoAnswer")
    add_contact(u)
    a = u.post("/v2/help/attempts", headers=u.key()).json()["attempt"]
    make_due(owner, a["id"])
    run_jobs(["help_dispatch"])
    sid = list(twilio._calls.status)[-1]
    twilio._calls.status[sid] = "no-answer"
    owner.execute("update outbox set available_at = now() where kind = 'help_reconcile'")
    run_jobs(["help_reconcile"])
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "failed"


def test_real_twilio_client_builds():
    """The fixture replaces client(); build the real one too, so a wrong
    constructor argument fails here rather than on the first live call."""
    s = settings()
    saved = (s.twilio_account_sid, s.twilio_auth_token)
    s.twilio_account_sid, s.twilio_auth_token = "AC" + "0" * 32, "x" * 32
    twilio_calls.client.cache_clear()
    try:
        c = twilio_calls.client()
        assert c.account_sid == "AC" + "0" * 32 and c.http_client.timeout == s.provider_deadline_seconds
    finally:
        twilio_calls.client.cache_clear()
        s.twilio_account_sid, s.twilio_auth_token = saved


def test_trial_account_retries_without_optional_parameters(twilio):  # noqa: F811
    """Twilio trial accounts reject optional call parameters; the call still goes out."""
    from twilio.base.exceptions import TwilioRestException

    real_create = twilio._calls.create
    attempts = []

    def create(**kw):
        attempts.append(sorted(kw))
        if "timeout" in kw or "status_callback" in kw:
            raise TwilioRestException(400, "uri", msg="Unable to create record: Invalid or disallowed parameters provided"
                                      " - trial accounts have limited parameter access")
        return real_create(**kw)

    twilio._calls.create = create
    out = twilio_calls.place_relay_call("abc", "+91 98765 00210")
    assert out.provider_ref.startswith("CA")
    assert attempts[-1] == ["from_", "to", "url"] and len(attempts) == 2  # exactly what a trial account accepts
