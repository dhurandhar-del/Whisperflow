"""Amazon Connect call adapter.

Two uses, both behind MM_CALL_PROVIDER=connect (simulated otherwise):

- Web call: the patient calls a help contact from the browser, with no
  phone. StartWebRTCContact starts a Connect contact running the "web call"
  flow; the browser joins its audio with the Chime SDK, and the flow says
  who it is calling, then transfers to the contact's phone (the number comes
  from our database as a contact attribute, never from the browser).
- Alert call: after the Get help countdown, StartOutboundVoiceContact rings
  the contact and the "alert" flow plays a short message.

Calls are idempotent through ClientToken, and an outbound call's outcome is
read back with DescribeContact: answered only when Connect reports the
callee connected. Credentials come from the standard AWS chain (instance
role or AWS_* environment variables).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from ..config import settings
from ..errors import APIError


@dataclass
class Outcome:
    status: str  # connected | failed | unknown
    provider_ref: str


@lru_cache
def client():
    import boto3
    from botocore.config import Config

    s = settings()
    return boto3.client(
        "connect",
        region_name=s.connect_region,
        config=Config(connect_timeout=5, read_timeout=s.provider_deadline_seconds, retries={"max_attempts": 2}),
    )


def enabled() -> bool:
    s = settings()
    return s.call_provider == "connect" and bool(s.connect_instance_id)


def e164(phone: str, default_country: str = "91") -> str:
    """'+91 98765 00210', '098765 00210' or '9876500210' -> '+919876500210'."""
    raw = phone.strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        out = "+" + digits
    elif digits.startswith("00"):
        out = "+" + digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        out = "+" + default_country + digits[1:]
    elif len(digits) == 10:
        out = "+" + default_country + digits
    else:
        out = "+" + digits
    if not re.fullmatch(r"\+[1-9]\d{7,14}", out):
        raise APIError(422, "invalid_phone")
    return out


def start_web_call(token: str, patient_name: str, contact_name: str, phone: str) -> dict:
    """Start a browser call to a help contact. Returns what the browser needs to join."""
    s = settings()
    if not s.connect_web_flow_id:
        raise APIError(503, "web_call_unavailable", retryable=True)
    r = client().start_web_rtc_contact(
        InstanceId=s.connect_instance_id,
        ContactFlowId=s.connect_web_flow_id,
        ClientToken=token,
        ParticipantDetails={"DisplayName": patient_name[:256] or "MediMantra"},
        Attributes={"destination": e164(phone), "contact_name": contact_name[:100], "patient_name": patient_name[:100]},
        Description="MediMantra web call to a help contact",
    )
    return {"contact_id": r["ContactId"], "participant_id": r["ParticipantId"],
            "participant_token": r["ParticipantToken"], "connection_data": r["ConnectionData"]}


def place_alert_call(attempt_id: str, phone: str, patient_name: str) -> Outcome:
    """Ring a help contact and play the alert message. The outcome starts unknown."""
    s = settings()
    kwargs = {
        "InstanceId": s.connect_instance_id,
        "ContactFlowId": s.connect_alert_flow_id,
        "DestinationPhoneNumber": e164(phone),
        "ClientToken": attempt_id,
        "Attributes": {"patient_name": patient_name[:100]},
        "Name": "MediMantra help alert",
    }
    if s.connect_source_number:
        kwargs["SourcePhoneNumber"] = s.connect_source_number
    r = client().start_outbound_voice_contact(**kwargs)
    return Outcome("unknown", r["ContactId"])


def call_outcome(contact_id: str) -> str:
    """connected once Connect reports the callee connected; failed if it ended
    without connecting; unknown while it is still ringing."""
    c = client().describe_contact(InstanceId=settings().connect_instance_id, ContactId=contact_id)["Contact"]
    if c.get("ConnectedToSystemTimestamp"):
        return "connected"
    if c.get("DisconnectTimestamp"):
        return "failed"
    return "unknown"


def end_contact(contact_id: str) -> None:
    try:
        client().stop_contact(InstanceId=settings().connect_instance_id, ContactId=contact_id)
    except client().exceptions.ResourceNotFoundException:
        pass  # already ended
    except client().exceptions.InvalidRequestException:
        pass  # already disconnected
