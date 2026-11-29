"""Key details from a health note: symptoms, events, medicines and vital
readings. "Today I had knee pain, went to the doctor, and my BP was 140/110"
-> symptom knee pain, event doctor visit, reading BP 140/110.

Rules (English, Hindi, Telugu, Hinglish) always run; the language model adds
what they miss when a real provider is configured. Readings are kept only if
they pass the same plausibility checks as typed readings. Nothing here is a
diagnosis: these are tags on what the patient said."""

from __future__ import annotations

import re

from ..vitals.parse import Reading, parse_readings, plausible

SYMPTOM_KINDS = ["pain", "fever", "dizziness", "headache", "cough", "cold", "breathlessness", "vomiting", "nausea",
                 "weakness", "swelling", "sleep", "other"]
BODY_PARTS = ["knee", "back", "chest", "head", "stomach", "leg", "joint", "other"]
EVENT_KINDS = ["doctor_visit", "hospital", "fall", "test", "other"]
MED_ACTIONS = ["took", "missed", "started", "stopped", "side_effect", "mentioned"]

_P = lambda *xs: re.compile("|".join(xs), re.IGNORECASE)  # noqa: E731

SYMPTOM_RULES = [
    ("headache", _P(r"head\s?ache", r"सिर\s?दर्द", r"sir\s?dard", r"తలనొప్పి", r"తల నొప్పి")),
    ("fever", _P(r"\bfever\b", r"\btemperature\b", r"बुखार", r"bukhar", r"జ్వరం")),
    ("dizziness", _P(r"\bdizz", r"\bgiddy\b", r"chakkar", r"चक्कर", r"తల తిరుగు", r"కళ్లు తిరుగు")),
    ("cough", _P(r"\bcough", r"खांसी", r"खाँसी", r"khansi", r"దగ్గు")),
    ("cold", _P(r"\bcold\b", r"runny nose", r"सर्दी", r"जुकाम", r"zukam", r"జలుబు")),
    ("breathlessness", _P(r"breath(less|ing)", r"short of breath", r"सांस", r"साँस", r"saans", r"ఆయాసం", r"ఊపిరి")),
    ("vomiting", _P(r"\bvomit", r"\bthrew up\b", r"उल्टी", r"ulti", r"వాంతి")),
    ("nausea", _P(r"\bnause", r"जी मिचला", r"జీ మిచ్చు")),
    ("weakness", _P(r"\bweak(ness)?\b", r"\btired\b", r"\bfatigue", r"कमज़ोरी", r"कमजोरी", r"kamzori", r"थकान", r"నీరసం", r"అలసట")),
    ("swelling", _P(r"\bswell", r"सूजन", r"soojan", r"వాపు")),
    ("sleep", _P(r"(can'?t|could not|couldn'?t|not able to) sleep", r"\binsomnia\b", r"नींद नहीं", r"neend nahi", r"నిద్ర పట్టలేదు")),
    ("pain", _P(r"\bpain", r"\bache\b", r"\bhurts?\b", r"\bsore\b", r"दर्द", r"\bdard\b", r"నొప్పి")),
]
BODY_RULES = [
    ("knee", _P(r"\bknee", r"घुटन", r"ghutn", r"మోకాలి", r"మోకాళ్ల")),
    ("back", _P(r"\bback\b", r"\bwaist\b", r"कमर", r"kamar", r"पीठ", r"నడుము", r"వీపు")),
    ("chest", _P(r"\bchest\b", r"सीन", r"छाती", r"chhati", r"ఛాతీ")),
    ("head", _P(r"\bhead\b", r"सिर", r"తల")),
    ("stomach", _P(r"\bstomach\b", r"\bbelly\b", r"\babdom", r"पेट", r"\bpet\b", r"కడుపు")),
    ("leg", _P(r"\blegs?\b", r"\bfoot\b", r"\bfeet\b", r"पैर", r"टांग", r"కాలు", r"కాళ్ల")),
    ("joint", _P(r"\bjoints?\b", r"जोड़", r"కీళ్ల")),
]
SEVERITY_RULES = [
    ("severe", _P(r"\bsevere\b", r"\bvery bad\b", r"\bterrible\b", r"\bunbearable\b", r"बहुत (ज़्यादा|ज्यादा|तेज़)", r"తీవ్ర")),
    ("mild", _P(r"\bmild\b", r"\bslight", r"\ba little\b", r"हल्का", r"थोड़ा", r"కొంచెం")),
    ("moderate", _P(r"\bmoderate\b")),
]
EVENT_RULES = [
    ("hospital", _P(r"\bhospital", r"\badmitted\b", r"\bemergency room\b", r"अस्पताल", r"hospital", r"ఆసుపత్రి")),
    ("doctor_visit", _P(r"\bdoctor\b", r"\bdr\.?\s", r"\bclinic\b", r"\bphysician\b", r"डॉक्टर", r"डाक्टर", r"daktar", r"డాక్టర్")),
    ("fall", _P(r"\bfell\b", r"\bfall(en)?\b", r"\bslipped\b", r"गिर (गया|गई|गयी|पड़)", r"फिसल", r"పడిపోయా", r"జారి పడ్డా")),
    ("test", _P(r"\bblood test", r"\btest(s|ed)?\b", r"\breport\b", r"\bscan\b", r"\bx-?ray\b", r"\becg\b", r"जांच", r"जाँच", r"टेस्ट", r"రిపోర్ట్", r"టెస్ట్")),
]
MED_ACTION_RULES = [
    ("missed", _P(r"\b(missed|forgot|skipped|didn'?t take|did not take)\b", r"नहीं (ली|खाई|लिया)", r"भूल", r"వేసుకోలేదు", r"మర్చిపోయా")),
    ("stopped", _P(r"\b(stopped|stop taking|discontinued)\b", r"बंद कर", r"ఆపేశా")),
    ("started", _P(r"\b(started|start taking|new medicine|prescribed)\b", r"शुरू", r"మొదలు")),
    ("side_effect", _P(r"\bside effect", r"\bafter taking\b", r"\breaction\b")),
    ("took", _P(r"\b(took|taken|had)\b", r"\ble (li|liya)\b", r"ले ली", r"ले लिया", r"खा ली", r"వేసుకున్నా")),
]

EMPTY = {"symptoms": [], "events": [], "medicines": [], "vitals": []}


def _first(rules, text: str) -> str | None:
    for key, rx in rules:
        if rx.search(text):
            return key
    return None


def rules_extract(text: str, medicines: list[str] = ()) -> dict:
    t = text or ""
    facts: dict = {"symptoms": [], "events": [], "medicines": [], "vitals": []}
    body = _first(BODY_RULES, t)
    severity = _first(SEVERITY_RULES, t)
    for kind, rx in SYMPTOM_RULES:
        if not rx.search(t):
            continue
        # "headache" already says where; "pain" takes the body part named.
        if kind == "pain" and any(s["kind"] == "headache" for s in facts["symptoms"]) and body in (None, "head"):
            continue
        part = body if kind in ("pain", "swelling") else None
        facts["symptoms"].append({"kind": kind, "body_part": part, "severity": severity, "label": None})
    for kind, rx in EVENT_RULES:
        if rx.search(t):
            facts["events"].append({"kind": kind, "label": None})
    action = _first(MED_ACTION_RULES, t) or "mentioned"
    for name in medicines:
        first = re.split(r"[\s\-]", name.strip())[0]
        if len(first) >= 3 and re.search(rf"\b{re.escape(first)}", t, re.IGNORECASE):
            facts["medicines"].append({"name": name, "action": action})
    facts["vitals"] = [r.as_dict() for r in parse_readings(t)]
    return facts


def _clean_model(raw: dict) -> dict:
    """Keep only well-formed, allowed values from the model's answer."""
    out: dict = {"symptoms": [], "events": [], "medicines": [], "vitals": []}
    for s in raw.get("symptoms") or []:
        kind = s.get("kind") if s.get("kind") in SYMPTOM_KINDS else "other"
        part = s.get("body_part") if s.get("body_part") in BODY_PARTS else None
        sev = s.get("severity") if s.get("severity") in ("mild", "moderate", "severe") else None
        label = (s.get("label") or "").strip()[:60] or None
        out["symptoms"].append({"kind": kind, "body_part": part, "severity": sev, "label": label if kind == "other" else None})
    for e in raw.get("events") or []:
        kind = e.get("kind") if e.get("kind") in EVENT_KINDS else "other"
        out["events"].append({"kind": kind, "label": ((e.get("label") or "").strip()[:60] or None) if kind == "other" else None})
    for m in raw.get("medicines") or []:
        name = (m.get("name") or "").strip()[:80]
        if name:
            out["medicines"].append({"name": name, "action": m.get("action") if m.get("action") in MED_ACTIONS else "mentioned"})
    for v in raw.get("vitals") or []:
        try:
            r = Reading(v["kind"], float(v["value"]), float(v["value2"]) if v.get("value2") is not None else None,
                        v.get("context") if v.get("kind") == "sugar" else None)
        except (KeyError, TypeError, ValueError):
            continue
        if r.kind in ("bp", "sugar", "pulse", "weight") and plausible(r):
            out["vitals"].append(r.as_dict())
    return out


def merge(rules: dict, model: dict) -> dict:
    """Rules first; the model adds what they did not find (one reading per kind)."""
    out = {k: list(rules.get(k, [])) for k in EMPTY}
    seen_sym = {(s["kind"], s.get("body_part")) for s in out["symptoms"]}
    for s in model.get("symptoms", []):
        if (s["kind"], s.get("body_part")) not in seen_sym and not (
                s["kind"] != "other" and any(x["kind"] == s["kind"] for x in out["symptoms"])):
            out["symptoms"].append(s)
            seen_sym.add((s["kind"], s.get("body_part")))
    kinds = {e["kind"] for e in out["events"]}
    out["events"] += [e for e in model.get("events", []) if e["kind"] == "other" or e["kind"] not in kinds]
    names = {m["name"].lower() for m in out["medicines"]}
    out["medicines"] += [m for m in model.get("medicines", []) if m["name"].lower() not in names]
    vk = {v["kind"] for v in out["vitals"]}
    out["vitals"] += [v for v in model.get("vitals", []) if v["kind"] not in vk]
    return out


def extract(text: str, locale: str, medicines: list[str]) -> tuple[dict, str]:
    """(facts, how): how is "rules" or "rules+model"."""
    facts = rules_extract(text, medicines)
    try:
        from ..providers.models import model_provider

        provider = model_provider()
        if provider.name == "fake":
            return facts, "rules"
        return merge(facts, _clean_model(provider.extract_note(text, locale, medicines))), "rules+model"
    except Exception:  # noqa: BLE001 - provider down: the rules' answer stands
        return facts, "rules"
