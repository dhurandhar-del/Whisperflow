"""Model provider boundary. Python sends the minimum needed: bounded audio,
minimal text with the structured decision schema, short reply text for
speech, and sanitized public phrases for embeddings.

`openai` is the real provider. `fake` is deterministic and offline, for
tests and for running without a key. Both share the same interface."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import re
from collections.abc import Iterator
from functools import lru_cache
from typing import Protocol

from ..config import settings
from ..errors import APIError

log = logging.getLogger("medimantra.models")

INTENTS = ["schedule_question", "dose_report", "save_note", "find_note", "log_vital", "call_contact", "visit", "help", "guide",
           "unclear"]

DECISION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "medicine": {"type": ["string", "null"], "description": "Medicine name as the patient said it, in Latin letters"},
        "time_of_day": {"type": ["string", "null"], "enum": ["morning", "afternoon", "evening", "night", "now", None]},
        "dose_action": {"type": ["string", "null"], "enum": ["taken", "skipped", None]},
        "note_text": {"type": ["string", "null"], "description": "The note to save, without the date words"},
        "date_text": {"type": ["string", "null"], "description": "Date words as spoken, e.g. 'Monday', 'kal', '12/3'"},
        "query": {"type": ["string", "null"], "description": "Search words for find_note, or a generic app question for guide"},
    },
    "required": ["intent", "medicine", "time_of_day", "dose_action", "note_text", "date_text", "query"],
}

DECISION_INSTRUCTIONS = """You classify one utterance from an older adult using a medicine app.
They may speak English, Hindi, Telugu, or mix them (e.g. "Maine evening wali Telma le li").
Return only the schema. Never give medical advice and never invent medicines.
- dose_report: they say they took or skipped a medicine. Put the medicine as spoken, transliterated to Latin letters.
- schedule_question: what to take now/next/today.
- save_note: they want to remember a health observation (symptom, reading, doctor's words).
- find_note: they ask about something they noted before.
- call_contact: they ask to call a specific person (a family member or saved contact) and pass on what is wrong,
  e.g. "Call Ravi, I'm having a diabetes issue". Put the person's name as spoken, in Latin letters, in query, and
  what to tell them (without the name or "call") in note_text.
- log_vital: they report a blood pressure, sugar, pulse or weight reading to save (e.g. "BP 130 over 82").
- visit: doctor appointment or consultation.
- help: they want urgent help or to call someone.
- guide: how to use the app (sharing, reminders, scanning, notes).
- unclear: anything else.
Known medicines for this patient (names only): {medicines}"""

PRESCRIPTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "readable": {"type": "boolean"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "medicine_name": {"type": "string"},
                    "dose_text": {"type": "string"},
                    "instructions": {"type": "string"},
                    "times": {"type": "array", "items": {"type": "string", "pattern": "^([01][0-9]|2[0-3]):[0-5][0-9]$"}},
                    "duration_days": {"type": ["integer", "null"]},
                    "uncertain_fields": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["medicine_name", "dose_text", "instructions", "times", "duration_days"]},
                    },
                },
                "required": ["medicine_name", "dose_text", "instructions", "times", "duration_days", "uncertain_fields"],
            },
        },
    },
    "required": ["readable", "items"],
}

PRESCRIPTION_INSTRUCTIONS = """Read this prescription photo and extract candidate medicines for the patient to review.
Indian shorthand: OD = once daily (08:00); BD = twice (08:00, 21:00); TDS = three times (08:00, 13:00, 21:00);
QID = four (08:00, 13:00, 17:00, 21:00); HS = bedtime (21:00); 1-0-1 or 101 = morning and night; 1-1-1 = three times;
0-0-1 = night only; AC = before food; PC = after food; SOS = only when needed (use times [] is not allowed: mark times uncertain and use 08:00).
medicine_name: brand and strength only, without form words (write "Dolo 650", not "Tab Dolo 650").
dose_text: plain amount, e.g. "1 tablet" or "5 ml", never the shorthand.
instructions: short plain English, e.g. "After food", "Before food", "At bedtime", "For 5 days".
Put a field in uncertain_fields only if you are not sure of it.
If the photo is not a readable prescription, return readable=false and items=[]. Never add medicines that are not written."""


class ModelProvider(Protocol):
    name: str

    def transcribe(self, audio: bytes, mime: str, locale: str, hint: str) -> str: ...
    def decide(self, text: str, locale: str, medicines: list[str]) -> dict: ...
    def speak(self, text: str, locale: str, speed: str = "slow") -> Iterator[bytes]: ...
    def extract_prescription(self, image: bytes, mime: str) -> dict: ...
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAIProvider:
    name = "openai"

    def __init__(self) -> None:
        from openai import OpenAI

        s = settings()
        if not s.openai_api_key:
            raise APIError(503, "model_not_configured", retryable=False)
        self.s = s
        self.client = OpenAI(api_key=s.openai_api_key, timeout=s.provider_deadline_seconds, max_retries=1)

    def transcribe(self, audio: bytes, mime: str, locale: str, hint: str) -> str:
        ext = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/mpeg": "mp3", "audio/wav": "wav", "audio/ogg": "ogg",
               "audio/x-m4a": "m4a"}.get(mime.split(";")[0], "webm")
        r = self.client.audio.transcriptions.create(
            model=self.s.stt_model,
            file=(f"turn.{ext}", audio, mime.split(";")[0]),
            prompt=f"Medicine names: {hint}. The speaker may mix Hindi, Telugu and English.",
        )
        return (r.text or "").strip()

    def decide(self, text: str, locale: str, medicines: list[str]) -> dict:
        r = self.client.responses.create(
            model=self.s.decision_model,
            instructions=DECISION_INSTRUCTIONS.format(medicines=", ".join(medicines) or "none"),
            input=text[:500],
            text={"format": {"type": "json_schema", "name": "decision", "schema": DECISION_SCHEMA, "strict": True}},
            store=False,
        )
        return json.loads(r.output_text)

    def speak(self, text: str, locale: str, speed: str = "slow") -> Iterator[bytes]:
        pace = "slow and clear" if speed == "slow" else "clear, at a natural pace"
        with self.client.audio.speech.with_streaming_response.create(
            model=self.s.tts_model, voice=self.s.tts_voice, input=text[:600], response_format="mp3",
            instructions=f"Warm, {pace}, for an older listener. Use the language of the text.",
            # Steerable models take the pace from the instructions; tts-1 takes a rate.
            **({"speed": 0.85 if speed == "slow" else 1.0} if self.s.tts_model.startswith("tts-1") else {}),
        ) as resp:
            yield from resp.iter_bytes(8192)

    def extract_note(self, text: str, locale: str, medicines: list[str]) -> dict:
        """Key details from a patient's health note, as tags (never a diagnosis)."""
        from ..memory.extract import BODY_PARTS, EVENT_KINDS, MED_ACTIONS, SYMPTOM_KINDS

        nullable = lambda xs: {"type": ["string", "null"], "enum": [*xs, None]}  # noqa: E731
        schema = {
            "type": "object", "additionalProperties": False, "required": ["symptoms", "events", "medicines", "vitals"],
            "properties": {
                "symptoms": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["kind", "body_part", "severity", "label"],
                    "properties": {"kind": {"type": "string", "enum": SYMPTOM_KINDS}, "body_part": nullable(BODY_PARTS),
                                   "severity": nullable(["mild", "moderate", "severe"]), "label": {"type": ["string", "null"]}}}},
                "events": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["kind", "label"],
                    "properties": {"kind": {"type": "string", "enum": EVENT_KINDS}, "label": {"type": ["string", "null"]}}}},
                "medicines": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["name", "action"],
                    "properties": {"name": {"type": "string"}, "action": {"type": "string", "enum": MED_ACTIONS}}}},
                "vitals": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["kind", "value", "value2", "context"],
                    "properties": {"kind": {"type": "string", "enum": ["bp", "sugar", "pulse", "weight"]},
                                   "value": {"type": "number"}, "value2": {"type": ["number", "null"]},
                                   "context": nullable(["fasting", "after_food", "random"])}}},
            },
        }
        r = self.client.responses.create(
            model=self.s.decision_model,
            instructions=(
                "Extract key details from an older patient's health note (English, Hindi, Telugu or mixed). "
                "Only what the note says; never infer a diagnosis. symptoms: what they felt (body_part for pain or "
                "swelling; label only when kind is other). events: doctor visit, hospital, fall, medical test. "
                "medicines: names as written, preferring these known names: " + (", ".join(medicines) or "none") + ". "
                "vitals: blood pressure (value=systolic, value2=diastolic), sugar in mg/dL with context, pulse in bpm, "
                "weight in kg; convert numbers said in words. Empty arrays when nothing applies."),
            input=text[:2000],
            text={"format": {"type": "json_schema", "name": "note_facts", "schema": schema, "strict": True}},
            store=False,
        )
        return json.loads(r.output_text)

    def classify_reply(self, text: str) -> str:
        """What a contact's spoken answer to a help call means."""
        r = self.client.responses.create(
            model=self.s.decision_model,
            instructions=("A family member was phoned because an older relative needs help. Classify their spoken reply "
                          "(English, Hindi, Telugu or mixed): on_the_way (coming now), getting_ready (will come soon), "
                          "will_call (will phone the patient), cannot_come, or other."),
            input=text[:500],
            text={"format": {"type": "json_schema", "name": "reply", "strict": True, "schema": {
                "type": "object", "additionalProperties": False, "required": ["status"],
                "properties": {"status": {"type": "string",
                                          "enum": ["on_the_way", "getting_ready", "will_call", "cannot_come", "other"]}}}}},
            store=False,
        )
        return json.loads(r.output_text)["status"]

    def extract_prescription(self, image: bytes, mime: str) -> dict:
        b64 = base64.b64encode(image).decode()
        r = self.client.responses.create(
            model=self.s.vision_model,
            instructions=PRESCRIPTION_INSTRUCTIONS,
            input=[{"role": "user", "content": [
                {"type": "input_image", "image_url": f"data:{mime};base64,{b64}"},
                {"type": "input_text", "text": "Extract the medicines."},
            ]}],
            text={"format": {"type": "json_schema", "name": "prescription", "schema": PRESCRIPTION_SCHEMA, "strict": True}},
            store=False,
        )
        return json.loads(r.output_text)

    def embed(self, texts: list[str]) -> list[list[float]]:
        r = self.client.embeddings.create(model=self.s.embedding_model, input=texts)
        return [d.embedding for d in r.data]


# ---------------------------------------------------------------------
# Deterministic, offline provider
# ---------------------------------------------------------------------

HASH_DIM = 256


def hash_embed(text: str) -> list[float]:
    """Bag of words hashed into HASH_DIM buckets, L2-normalised. Good enough
    to rank a small curated guide corpus offline and in tests."""
    v = [0.0] * HASH_DIM
    words = re.findall(r"[a-z]+", text.lower())
    stems = [w[:5] for w in words if len(w) > 2 and w not in STOP]
    for w in stems:
        h = int(hashlib.md5(w.encode()).hexdigest(), 16)
        v[h % HASH_DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


STOP = {"the", "and", "how", "can", "you", "for", "with", "what", "does", "this", "that", "your", "are", "from", "into"}


class FakeProvider:
    """Offline stand-in. Transcription treats the audio bytes as UTF-8 text
    (tests send text-as-audio); decisions defer to the rule router."""

    name = "fake"

    def transcribe(self, audio: bytes, mime: str, locale: str, hint: str) -> str:
        try:
            return audio.decode("utf-8").strip()
        except UnicodeDecodeError:
            return ""

    def decide(self, text: str, locale: str, medicines: list[str]) -> dict:
        from ..voice.router import rule_decision

        return rule_decision(text, medicines) or {k: None for k in DECISION_SCHEMA["required"]} | {"intent": "unclear"}

    def speak(self, text: str, locale: str, speed: str = "slow") -> Iterator[bytes]:
        # A valid, silent MPEG frame header followed by the text length; enough
        # for clients and tests to exercise the stream path.
        yield b"\xff\xfb\x90\x00" + len(text).to_bytes(4, "big")

    def classify_reply(self, text: str) -> str:
        from ..help.relay import classify_reply

        return classify_reply(text)

    def extract_prescription(self, image: bytes, mime: str) -> dict:
        marker = image[-400:].decode("latin-1", "ignore")
        if "MM-UNREADABLE" in marker:
            return {"readable": False, "items": []}
        return {"readable": True, "items": [
            {"medicine_name": "Telma 40", "dose_text": "1 tablet", "instructions": "After food", "times": ["08:00"],
             "duration_days": None, "uncertain_fields": []},
            {"medicine_name": "Glycomet 500", "dose_text": "1 tablet", "instructions": "After food",
             "times": ["08:00", "21:00"], "duration_days": 30, "uncertain_fields": ["duration_days"]},
        ]}

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [hash_embed(t) for t in texts]


@lru_cache
def model_provider() -> ModelProvider:
    return FakeProvider() if settings().model_provider == "fake" else OpenAIProvider()


@lru_cache
def embedder() -> tuple[str, int, object]:
    """(model name, dimension, provider) used for guide publication and queries."""
    s = settings()
    if s.embedding_provider == "hash" or s.model_provider == "fake":
        return ("hash-bow-v1", HASH_DIM, FakeProvider())
    return (s.embedding_model, 1536, OpenAIProvider())
