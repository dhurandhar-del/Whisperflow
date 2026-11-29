"""Which call provider is live: Twilio, Amazon Connect, or none (simulated).
The help routes and the worker talk only to this module."""

from __future__ import annotations

from ..config import settings
from . import connect, twilio_calls


def provider() -> str | None:
    if twilio_calls.enabled():
        return "twilio"
    if connect.enabled():
        return "connect"
    return None


def real() -> bool:
    return provider() is not None


def web_enabled() -> bool:
    p = provider()
    return (p == "twilio" and twilio_calls.web_enabled()) or (p == "connect" and bool(settings().connect_web_flow_id))


def place_alert_call(attempt_id: str, phone: str, patient_name: str) -> connect.Outcome:
    if provider() == "twilio":
        return twilio_calls.place_alert_call(attempt_id, phone, patient_name)
    return connect.place_alert_call(attempt_id, phone, patient_name)


def call_outcome(ref: str) -> str:
    if provider() == "twilio":
        return twilio_calls.call_outcome(ref)
    return connect.call_outcome(ref)
