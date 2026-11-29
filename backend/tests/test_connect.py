"""Amazon Connect calling, against a fake Connect client (no AWS needed)."""

from datetime import UTC, datetime

import pytest

from medimantra.config import settings
from medimantra.providers import connect


class FakeConnect:
    class exceptions:  # noqa: N801 - mirrors boto3's client.exceptions
        class ResourceNotFoundException(Exception):
            pass

        class InvalidRequestException(Exception):
            pass

    def __init__(self):
        self.calls = []
        self.contacts = {}

    def start_web_rtc_contact(self, **kw):
        self.calls.append(("web", kw))
        cid = "web-" + kw["ClientToken"][:8]
        return {"ContactId": cid, "ParticipantId": "p1", "ParticipantToken": "tok",
                "ConnectionData": {"Attendee": {"AttendeeId": "a1", "JoinToken": "j1"},
                                   "Meeting": {"MeetingId": "m1", "MediaRegion": "ap-southeast-1", "MediaPlacement": {}}}}

    def start_outbound_voice_contact(self, **kw):
        self.calls.append(("outbound", kw))
        cid = "out-" + kw["ClientToken"][:8]
        self.contacts[cid] = {}
        return {"ContactId": cid}

    def describe_contact(self, **kw):
        return {"Contact": self.contacts.get(kw["ContactId"], {})}

    def stop_contact(self, **kw):
        self.calls.append(("stop", kw))


@pytest.fixture
def fake_connect(monkeypatch):
    fake = FakeConnect()
    s = settings()
    saved = (s.call_provider, s.connect_instance_id, s.connect_web_flow_id, s.connect_alert_flow_id, s.help_cancel_seconds)
    s.call_provider, s.connect_instance_id, s.connect_web_flow_id, s.connect_alert_flow_id = "connect", "inst-1", "flow-web", "flow-alert"
    s.help_cancel_seconds = 0
    monkeypatch.setattr(connect, "client", lambda: fake)
    yield fake
    s.call_provider, s.connect_instance_id, s.connect_web_flow_id, s.connect_alert_flow_id, s.help_cancel_seconds = saved


def add_contact(u, phone="+91 98765 00210", auto=True):
    r = u.post("/v2/help/contacts", json={"name": "Ravi (son)", "phone": phone, "auto_contact": auto})
    assert r.status_code == 201, r.text
    return r.json()["contact"]


def test_e164():
    assert connect.e164("+91 98765 00210") == "+919876500210"
    assert connect.e164("09876500210") == "+919876500210"
    assert connect.e164("98765 00210") == "+919876500210"
    assert connect.e164("+1 (415) 555-0100") == "+14155550100"


def test_web_call_unavailable_when_simulated(make_user):
    u = make_user(name="NoConnect")
    c = add_contact(u)
    assert u.get("/v2/help/contacts").json()["web_calling"] is False
    r = u.post("/v2/help/web-calls", headers=u.key(), json={"contact_id": c["id"]})
    assert r.status_code == 503 and r.json()["error"]["code"] == "web_call_unavailable"


def test_web_call_uses_saved_number_and_only_owner_can_end(make_user, fake_connect):
    u = make_user(name="Kamala")
    c = add_contact(u)
    assert u.get("/v2/help/contacts").json()["web_calling"] is True
    key = u.key()
    r = u.post("/v2/help/web-calls", headers=key, json={"contact_id": c["id"]})
    assert r.status_code == 201, r.text
    call = r.json()["call"]
    assert call["connection_data"]["Meeting"]["MeetingId"] == "m1"
    kind, kw = fake_connect.calls[-1]
    assert kind == "web" and kw["ContactFlowId"] == "flow-web" and kw["InstanceId"] == "inst-1"
    # The destination comes from the database, in E.164.
    assert kw["Attributes"]["destination"] == "+919876500210" and kw["ParticipantDetails"]["DisplayName"] == "Kamala"
    # A retry with the same key does not start a second call.
    again = u.post("/v2/help/web-calls", headers=key, json={"contact_id": c["id"]})
    assert again.json()["call"]["contact_id"] == call["contact_id"]
    assert sum(1 for k, _ in fake_connect.calls if k == "web") == 1
    # Someone else's contact id is not visible; someone else cannot hang up.
    other = make_user(name="Other")
    assert other.post("/v2/help/web-calls", headers=other.key(), json={"contact_id": c["id"]}).status_code == 404
    assert other.post(f"/v2/help/web-calls/{call['contact_id']}/end").status_code == 404
    assert u.post(f"/v2/help/web-calls/{call['contact_id']}/end").status_code == 200
    assert fake_connect.calls[-1][0] == "stop"


def test_alert_call_reports_only_what_connect_confirms(make_user, fake_connect, run_jobs, owner):
    u = make_user(name="Alert")
    add_contact(u)
    a = u.post("/v2/help/attempts", headers=u.key()).json()["attempt"]
    run_jobs(["help_dispatch"])
    kind, kw = next(c for c in fake_connect.calls if c[0] == "outbound")
    assert kw["ClientToken"] == a["id"] and kw["DestinationPhoneNumber"] == "+919876500210"
    assert kw["Attributes"]["patient_name"] == "Alert"
    # Ringing: still dispatching, never "connected" yet.
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "dispatching"
    cid = "out-" + a["id"][:8]
    owner.execute("update outbox set available_at = now() where kind = 'help_reconcile'")
    run_jobs(["help_reconcile"], limit=1)
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "dispatching"
    fake_connect.contacts[cid] = {"ConnectedToSystemTimestamp": datetime.now(UTC)}
    owner.execute("update outbox set available_at = now() where kind = 'help_reconcile'")
    run_jobs(["help_reconcile"], limit=1)
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "connected"


def test_alert_call_that_ends_unanswered_is_failed(make_user, fake_connect, run_jobs, owner):
    u = make_user(name="Unanswered")
    add_contact(u)
    a = u.post("/v2/help/attempts", headers=u.key()).json()["attempt"]
    run_jobs(["help_dispatch"])
    fake_connect.contacts["out-" + a["id"][:8]] = {"DisconnectTimestamp": datetime.now(UTC)}
    owner.execute("update outbox set available_at = now() where kind = 'help_reconcile'")
    run_jobs(["help_reconcile"], limit=1)
    assert u.get(f"/v2/help/attempts/{a['id']}").json()["attempt"]["state"] == "failed"
