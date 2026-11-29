"""Simulated consultation, call-relay and notification providers.

They behave like real adapters (references, outcomes, timeouts) and are
always labelled simulated. Tests steer outcomes through OVERRIDES; the
default is success. Demo calls never reach a real phone."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

OVERRIDES: dict[str, str] = {}  # e.g. {"booking": "failed", "call": "unknown"}


@dataclass
class Outcome:
    status: str  # booking: confirmed|failed|unknown; call: connected|failed|unknown; notify: delivered|failed
    provider_ref: str


def book_consultation(appointment_id: str, slot_start: str) -> Outcome:
    status = OVERRIDES.get(f"booking:{appointment_id}", OVERRIDES.get("booking", "confirmed"))
    return Outcome(status, f"sim-consult-{uuid.uuid5(uuid.NAMESPACE_URL, appointment_id)}")


def place_call(attempt_id: str, phone: str) -> Outcome:
    status = OVERRIDES.get(f"call:{attempt_id}", OVERRIDES.get("call", "connected"))
    return Outcome(status, f"sim-call-{uuid.uuid5(uuid.NAMESPACE_URL, attempt_id)}")


def notify(patient_id: str, channel: str, text: str) -> Outcome:
    status = OVERRIDES.get("notify", "delivered")
    return Outcome(status, f"sim-notify-{uuid.uuid4()}")
