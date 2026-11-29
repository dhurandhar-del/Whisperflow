"""Twilio call adapter (MM_CALL_PROVIDER=twilio).

- Web call: the browser gets a short-lived Access Token (Voice grant for our
  TwiML App) and connects with the Twilio Voice JS SDK, naming only which
  saved contact to call. Twilio then asks our webhook (the TwiML App's Voice
  URL) what to do; we verify Twilio's signature, look the number up in that
  patient's own contacts, and answer: say who we are calling, then dial.
- Alert call: after the Get help countdown we ring the contact with a spoken
  message through the REST API, and read the call's real status back: only
  an answered call counts as connected.
"""

from __future__ import annotations

from functools import lru_cache
from xml.sax.saxutils import escape

from ..config import settings
from .connect import Outcome, e164

VOICE = {"voice": "Polly.Aditi", "language": "en-IN"}


# Twilio <Say> voices and <Gather> speech languages per patient language.
LANG = {
    "en": ({"voice": "Polly.Aditi", "language": "en-IN"}, "en-IN"),
    "hi": ({"voice": "Polly.Aditi", "language": "hi-IN"}, "hi-IN"),
    "te": ({"voice": "Google.te-IN-Standard-A", "language": "te-IN"}, "te-IN"),
}


def webhook_base() -> str:
    s = settings()
    if s.twilio_webhook_base:
        return s.twilio_webhook_base.rstrip("/")
    if "/v2/" in s.twilio_voice_url:
        return s.twilio_voice_url.split("/v2/", 1)[0]
    return s.public_origin.rstrip("/")


def relay_url(relay_id, kind: str) -> str:
    return f"{webhook_base()}/v2/webhooks/twilio/relay/{relay_id}/{kind}"


def relay_twiml(relay_id, locale: str, lines: list[str], no_reply: str) -> str:
    """Speak the message, then listen for the contact's spoken answer."""
    from twilio.twiml.voice_response import VoiceResponse

    say, speech_lang = LANG.get(locale, LANG["en"])
    vr = VoiceResponse()
    gather = vr.gather(input="speech", action=relay_url(relay_id, "reply"), method="POST", language=speech_lang,
                       speech_timeout="auto", timeout=8, action_on_empty_result=True)
    for line in lines:
        gather.say(line, **say)
    vr.say(no_reply, **say)
    return str(vr)


def say_twiml(locale: str, text: str) -> str:
    from twilio.twiml.voice_response import VoiceResponse

    vr = VoiceResponse()
    vr.say(text, **LANG.get(locale, LANG["en"])[0])
    vr.hangup()
    return str(vr)


def _create_call(to: str, url: str, **optional):
    """Place a call whose script Twilio fetches from `url` (our signed
    webhook). Trial accounts refuse inline TwiML and optional parameters
    ("trial accounts have limited parameter access"), so the script is
    always served by URL, and optional parameters are dropped on that error;
    the worker then polls the call's status instead of receiving callbacks.
    No `method`: trial accounts refuse it too, and Twilio requests the URL
    with POST by default, which our webhooks expect."""
    from twilio.base.exceptions import TwilioRestException

    s = settings()
    try:
        return client().calls.create(to=to, from_=s.twilio_caller_id, url=url, **optional)
    except TwilioRestException as e:
        if not optional or "trial" not in str(getattr(e, "msg", "")).lower():
            raise
        return client().calls.create(to=to, from_=s.twilio_caller_id, url=url)


def place_relay_call(relay_id, phone: str) -> Outcome:
    """Twilio fetches the spoken message from relay_url(id, "twiml")."""
    call = _create_call(
        e164(phone), relay_url(relay_id, "twiml"), timeout=30,
        status_callback=relay_url(relay_id, "status"), status_callback_method="POST",
        status_callback_event=["answered", "completed"],
    )
    return Outcome("unknown", call.sid)


def enabled() -> bool:
    s = settings()
    return s.call_provider == "twilio" and bool(s.twilio_account_sid and s.twilio_auth_token)


def web_enabled() -> bool:
    s = settings()
    return enabled() and bool(s.twilio_api_key_sid and s.twilio_api_key_secret and s.twilio_twiml_app_sid)


@lru_cache
def client():
    from twilio.http.http_client import TwilioHttpClient
    from twilio.rest import Client

    s = settings()
    # The timeout belongs to the HTTP client; Client() itself has no timeout argument.
    return Client(s.twilio_account_sid, s.twilio_auth_token,
                  http_client=TwilioHttpClient(timeout=s.provider_deadline_seconds))


def identity_for(account_id) -> str:
    return f"mm-{account_id}"


def account_from_identity(identity: str) -> str | None:
    """'client:mm-<uuid>' or 'mm-<uuid>' -> '<uuid>'."""
    ident = identity.removeprefix("client:")
    return ident.removeprefix("mm-") if ident.startswith("mm-") else None


def access_token(account_id, ttl: int = 600) -> str:
    """A browser token that can only place calls through our TwiML App."""
    from twilio.jwt.access_token import AccessToken
    from twilio.jwt.access_token.grants import VoiceGrant

    s = settings()
    token = AccessToken(s.twilio_account_sid, s.twilio_api_key_sid, s.twilio_api_key_secret,
                        identity=identity_for(account_id), ttl=ttl)
    token.add_grant(VoiceGrant(outgoing_application_sid=s.twilio_twiml_app_sid, incoming_allow=False))
    jwt = token.to_jwt()
    return jwt.decode() if isinstance(jwt, bytes) else jwt


def valid_signature(url: str, params: dict, signature: str) -> bool:
    from twilio.request_validator import RequestValidator

    return bool(signature) and RequestValidator(settings().twilio_auth_token).validate(url, params, signature)


def dial_twiml(contact_name: str, phone: str) -> str:
    from twilio.twiml.voice_response import VoiceResponse

    s = settings()
    vr = VoiceResponse()
    vr.say(f"Connecting you to {contact_name}. Please wait.", **VOICE)
    dial = vr.dial(caller_id=s.twilio_caller_id or None, timeout=30, answer_on_bridge=True)
    dial.number(e164(phone))
    vr.say(f"Sorry, {contact_name} did not answer. Please try again, or call 1 1 2.", **VOICE)
    return str(vr)


def reject_twiml(message: str = "Sorry, this call could not be placed.") -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Say language="en-IN" voice="Polly.Aditi">{escape(message)}</Say><Hangup/></Response>'


def alert_url(attempt_id) -> str:
    return f"{webhook_base()}/v2/webhooks/twilio/alert/{attempt_id}/twiml"


def alert_twiml(patient_name: str) -> str:
    from twilio.twiml.voice_response import VoiceResponse

    vr = VoiceResponse()
    msg = f"This is MediMantra. {patient_name} needs help. Please call them now."
    vr.say(msg, **VOICE)
    vr.pause(length=1)
    vr.say(msg, **VOICE)
    return str(vr)


def place_alert_call(attempt_id: str, phone: str, patient_name: str) -> Outcome:
    """Twilio fetches the alert message from alert_url(attempt_id)."""
    call = _create_call(e164(phone), alert_url(attempt_id), timeout=30)
    return Outcome("unknown", call.sid)


def call_outcome(call_sid: str) -> str:
    """Twilio status -> connected | failed | unknown (still queued/ringing)."""
    status = client().calls(call_sid).fetch().status
    status = getattr(status, "value", status)
    if status in ("in-progress", "completed"):
        return "connected"
    if status in ("busy", "failed", "no-answer", "canceled"):
        return "failed"
    return "unknown"
