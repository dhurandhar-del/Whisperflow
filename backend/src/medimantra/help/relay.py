"""Relay calls: the patient asks MediMantra to call someone and pass on what
is wrong ("Call Ravi, I'm having a diabetes issue"). The contact hears the
patient's own words, answers by voice, and the patient sees what the answer
means: on the way, getting ready, will call, or can't come."""

from __future__ import annotations

import re

# What the contact hears, in the patient's language. {issue} is the patient's
# own words; when there is none, the contact is simply asked to help.
SCRIPT = {
    "en": {
        "intro": "Hello {contact}. This is MediMantra, calling for {patient}.",
        "issue": "{patient} says: {issue}.",
        "no_issue": "{patient} has asked for your help.",
        "ask": "Please tell us how you can help, after the beep. For example: I am on my way.",
        "thanks": "Thank you. We have told {patient}.",
        "no_reply": "We did not hear a reply. Please call {patient} back.",
    },
    "hi": {
        "intro": "नमस्ते {contact}। यह MediMantra है, {patient} की ओर से कॉल कर रहे हैं।",
        "issue": "{patient} कह रही हैं: {issue}।",
        "no_issue": "{patient} ने आपसे मदद माँगी है।",
        "ask": "कृपया बताइए आप कैसे मदद करेंगे। जैसे: मैं आ रहा हूँ।",
        "thanks": "धन्यवाद। हमने {patient} को बता दिया है।",
        "no_reply": "हमें आपका जवाब सुनाई नहीं दिया। कृपया {patient} को वापस कॉल करें।",
    },
    "te": {
        "intro": "నమస్తే {contact}. ఇది MediMantra, {patient} తరఫున కాల్ చేస్తున్నాం.",
        "issue": "{patient} చెప్పారు: {issue}.",
        "no_issue": "{patient} మీ సహాయం కోరారు.",
        "ask": "మీరు ఎలా సహాయం చేస్తారో చెప్పండి. ఉదాహరణకు: నేను వస్తున్నాను.",
        "thanks": "ధన్యవాదాలు. మేము {patient}కి చెప్పాము.",
        "no_reply": "మీ జవాబు వినిపించలేదు. దయచేసి {patient}కి తిరిగి కాల్ చేయండి.",
    },
}

# Order matters: a refusal ("I can't come") must win over "come".
_P = lambda *xs: re.compile("|".join(xs), re.IGNORECASE)  # noqa: E731
REPLY_RULES = [
    ("cannot_come", _P(r"\b(can'?t|cannot|can not|won'?t|not able|unable)\b.*\b(come|make it|reach)\b", r"\bbusy\b",
                       r"nahi?n? aa (sakta|sakti|paunga|paungi)", r"नहीं आ (सकता|सकती|पाऊँगा|पाऊंगा|पाऊँगी)",
                       r"రాలేను", r"రాలేను", r"రాలేకపోతున్నా")),
    ("getting_ready", _P(r"getting ready", r"\bin (a few|\d+|ten|five|fifteen|twenty|thirty) (min|minute|minutes)\b",
                         r"\bsoon\b", r"\bleaving (soon|shortly)\b", r"thodi der", r"थोड़ी देर", r"तैयार हो", r"कुछ देर में",
                         r"\d+ मिनट", r"కొద్దిసేపట్లో", r"రెడీ అవుతున్నా", r"\d+ నిమిషాల")),
    ("on_the_way", _P(r"on (my|the) way", r"\bcoming\b", r"\bleaving now\b", r"\bon it\b", r"\bheading\b", r"\breach(ing)?\b",
                      r"aa raha", r"aa rahi", r"nikal (raha|rahi|gaya|gayi)", r"आ रहा", r"आ रही", r"निकल",
                      r"వస్తున్నా", r"బయలుదేరా")),
    ("will_call", _P(r"\b(i'?ll|i will|will) call\b", r"call (you|her|him|them) (back|now)", r"phone kar", r"फ़ोन कर", r"फोन कर",
                     r"कॉल कर", r"కాల్ చేస్తా", r"ఫోన్ చేస్తా")),
]


def classify_reply(text: str) -> str:
    t = (text or "").strip()
    for status, rx in REPLY_RULES:
        if rx.search(t):
            return status
    return "other"


def script(locale: str, key: str, **kw) -> str:
    return SCRIPT.get(locale, SCRIPT["en"])[key].format(**kw)


def spoken_message(locale: str, patient: str, contact: str, issue: str) -> list[str]:
    """The lines read to the contact, in order."""
    first = patient.split(" ")[0] or patient
    lines = [script(locale, "intro", contact=contact.split(" ")[0], patient=patient)]
    lines.append(script(locale, "issue", patient=first, issue=issue) if issue else script(locale, "no_issue", patient=first))
    lines.append(script(locale, "ask"))
    return lines


# "Call Ravi, I'm having a diabetes issue" -> who and what.
CALL_RX = _P(r"\b(call|phone|ring|dial|contact)\b", r"कॉल कर", r"फ़ोन कर", r"फोन कर", r"फ़ोन लगा", r"फोन लगा", r"को बुला",
             r"kol kar", r"call kar", r"phone kar", r"phone laga", r"కాల్ చేయి", r"ఫోన్ చేయి", r"ఫోన్ చెయ్యి", r"కి కాల్")
_LEAD = re.compile(
    r"^\s*(hey|hi|hello|please|ok(ay)?|mediMantra)?[\s,]*(please\s+)?(call|phone|ring|dial|contact)\s+(my\s+)?[\w.'-]+"
    r"(\s*\([^)]*\))?\s*(and\s+(tell|say|let)\s+(him|her|them)(\s+know)?(\s+that)?)?[\s,.:;!-]*",
    re.IGNORECASE)


def find_contact(text: str, contacts: list[dict]) -> dict | None:
    """The saved contact whose name (or relation, e.g. 'son') is in the text."""
    t = text.lower()
    best = None
    for c in contacts:
        words = [w for w in re.split(r"[\s()·,.-]+", c["name"].lower()) if len(w) >= 3]
        if any(re.search(rf"(?<!\w){re.escape(w)}", t) for w in words):
            if best is None or len(c["name"]) > len(best["name"]):
                best = c
    return best


def issue_from(text: str, contact: dict | None) -> str:
    """The patient's words minus the 'call Ravi' part."""
    t = _LEAD.sub("", text.strip(), count=1)
    if contact:
        for w in re.split(r"[\s()·,.-]+", contact["name"]):
            if len(w) >= 3:
                t = re.sub(rf"^\s*(to\s+)?{re.escape(w)}\b[\s,.:;!-]*", "", t, flags=re.IGNORECASE)
    # "Ravi ko call karo, ...", "रवि को फ़ोन करो, ...": drop the request part.
    t = re.sub(r"^\s*(ko|को|కి)?\s*(call|phone|kol|कॉल|फ़ोन|फोन|కాల్|ఫోన్)\s*(karo|kar do|karein|karna|lagao|करो|करें|कर दो|लगाओ|చేయి|చెయ్యి)?"
               r"\s*[,.।:;!-]*\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*(कॉल करो|कॉल करें|फ़ोन करो|फोन करो|फ़ोन लगाओ|फोन लगाओ|को बुलाओ|కాల్ చేయి|ఫోన్ చేయి)\s*[,.।]?\s*", " ", t)
    t = t.strip(" ,.;:-!।")
    return t[:300]


def classify_reply_smart(text: str) -> str:
    """Rules first; the language model only for replies they cannot place."""
    status = classify_reply(text)
    if status != "other":
        return status
    try:
        from ..providers.models import model_provider

        guess = model_provider().classify_reply(text)
    except Exception:  # noqa: BLE001 - provider down or offline: keep "other"
        return status
    return guess if guess in ("on_the_way", "getting_ready", "will_call", "cannot_come", "other") else "other"
