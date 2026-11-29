"""Deterministic routing for predictable utterances in English, Hindi,
Telugu and Hinglish. Returns None when unsure, so the model decides."""

from __future__ import annotations

import re
import unicodedata

from ..help.relay import CALL_RX, find_contact, issue_from
from ..memory.extract import rules_extract
from ..vitals.parse import parse_readings

P = lambda *xs: re.compile("|".join(xs), re.IGNORECASE)

HELP = P(r"\bhelp\b", r"emergenc", r"ambulance", r"\bcall (my|the)\b", r"\bmadad\b", r"bachao", r"मदद", r"बचाओ",
         r"सहायता", r"సహాయం", r"కాపాడ", r"\bsahayam\b")
TAKEN = P(r"\b(took|taken|have taken|had)\b", r"\ble (li|liya|lee|liye)\b", r"\bkha (li|liya|lee)\b", r"\bli hai\b",
          r"ले ली", r"ले लिया", r"खा ली", r"खा लिया", r"ली है", r"తీసుకున్నా", r"వేసుకున్నా", r"వేసుకున్నాను", r"తీసుకున్నాను")
SKIPPED = P(r"\b(skip|skipped|missed|didn'?t take|did not take|forgot)\b", r"\bnahi?n? (li|liya|khayi)\b", r"chhod",
            r"नहीं ली", r"नहीं खाई", r"छोड़", r"వేసుకోలేదు", r"తీసుకోలేదు", r"మర్చిపోయా")
SCHEDULE_Q = P(r"what (do|should) i take", r"\bwhat'?s next\b", r"next (medicine|dose|tablet)", r"which (medicine|tablet)",
               r"kya lena", r"kaun ?si (dawa|dawai|goli)", r"कौन सी", r"क्या लेना", r"अभी कौन", r"దవా", r"ఏ మందు",
               r"ఏ టాబ్లెట్", r"(medicine|dawai|dawa).*(now|abhi|today|aaj)", r"\btoday'?s (medicine|schedule)\b")
SAVE_NOTE = P(r"^\s*(note|remember|save a note|make a note)\b", r"\b(note (that|down)|remember that)\b", r"yaad rakh",
              r"likh lo", r"याद रख", r"लिख लो", r"नोट कर", r"గుర్తు పెట్టు", r"రాసి పెట్టు", r"నోట్ చేయి")
FIND_NOTE = P(r"when did i", r"what did i (note|say|write)", r"\blast time\b", r"did i (note|write)", r"\bkab (hua|tha|thi)\b",
              r"what did (the )?doctor say", r"कब हुआ", r"कब था", r"कब लिखा", r"लिखा था", r"क्या कहा था", r"पिछली बार",
              r"मैंने क्या लिखा", r"ఎప్పుడు", r"ఏం రాశాను", r"ఏం చెప్పారు", r"గతసారి")
VISIT = P(r"\bdoctor\b", r"\bappointment\b", r"\bconsult", r"डॉक्टर", r"डाक्टर", r"డాక్టర్", r"\bdaktar\b")
GUIDE = P(r"^how (do|can) i\b", r"\bhow to\b", r"\bkaise\b", r"कैसे", r"ఎలా")

NON_LATIN = re.compile(r"[\u0900-\u097F\u0C00-\u0C7F]")
# "my tablet", "morning medicine": no specific name was said.
GENERIC_DOSE = P(r"(सुबह|दोपहर|शाम|रात|अभी)\s*(की|वाली)?\s*(दवा|गोली|दवाई)", r"(ఉదయం|రాత్రి|మధ్యాహ్నం|సాయంత్రం)\s*(మందు|మాత్ర)",
                 r"^\s*(मैंने\s*)?(दवा|गोली)\s", r"^\s*(నేను\s*)?(మందు|మాత్ర)")

TIME_WORDS = {
    "morning": P(r"\bmorning\b", r"subah", r"सुबह", r"ఉదయం", r"\budayam\b", r"\bnashte\b"),
    "afternoon": P(r"\bafternoon\b", r"\blunch\b", r"dopahar", r"दोपहर", r"మధ్యాహ్నం"),
    "evening": P(r"\bevening\b", r"\bshaam\b", r"शाम", r"సాయంత్రం"),
    "night": P(r"\bnight\b", r"\bdinner\b", r"\braat\b", r"रात", r"రాత్రి", r"\bbedtime\b"),
    "now": P(r"\bnow\b", r"\babhi\b", r"अभी", r"ఇప్పుడు"),
}


def norm(s: str) -> str:
    return unicodedata.normalize("NFC", s).strip()


def time_of_day(text: str) -> str | None:
    for k, rx in TIME_WORDS.items():
        if rx.search(text):
            return k
    return None


def medicine_in(text: str, medicines: list[str]) -> str | None:
    t = text.lower()
    best = None
    for m in medicines:
        first = re.split(r"[\s\-]", m.lower())[0]
        if len(first) >= 3 and re.search(rf"\b{re.escape(first)}", t):
            if best is None or len(m) > len(best):
                best = m
    return best


def strip_note_lead(text: str) -> str:
    t = re.sub(r"^\s*(please\s+)?(note|remember|save a note|make a note)( that| down)?[:,]?\s*", "", text, flags=re.IGNORECASE)
    t = re.sub(r"\s*(yaad rakh(na|o)?|likh lo|याद रखना|याद रखो|लिख लो|नोट करो|గుర్తు పెట్టు(కో)?|రాసి పెట్టు)\s*[.!]?\s*$", "", t)
    return t.strip() or text.strip()


def has_details(text: str) -> bool:
    """More than a bare reading: a symptom, event or medicine, or a longer
    account ("knee pain, went to the doctor, BP 140/110"). Such words are
    kept whole as a note; its readings still go to Vitals."""
    f = rules_extract(text)
    if f["symptoms"] or f["events"] or f["medicines"]:
        return True
    rest = re.sub(r"[\d/.,:]+", " ", text)
    return len(rest.split()) > 12


def rule_decision(text: str, medicines: list[str], contacts: list[dict] | None = None) -> dict | None:
    t = norm(text)
    base = {"medicine": None, "time_of_day": time_of_day(t), "dose_action": None, "note_text": None,
            "date_text": None, "query": None}
    if not t:
        return None
    # "Call Ravi, I'm having a diabetes issue": a named saved contact plus a call word.
    if contacts and CALL_RX.search(t):
        c = find_contact(t, contacts)
        if c:
            return base | {"intent": "call_contact", "query": c["name"], "note_text": issue_from(t, c)}
    if HELP.search(t):
        return base | {"intent": "help"}
    if SAVE_NOTE.search(t):
        return base | {"intent": "save_note", "note_text": strip_note_lead(t), "date_text": t}
    if parse_readings(t):
        if has_details(t):
            return base | {"intent": "save_note", "note_text": strip_note_lead(t), "date_text": t}
        return base | {"intent": "log_vital"}
    med = medicine_in(t, medicines)
    if FIND_NOTE.search(t) and not TAKEN.search(t):
        return base | {"intent": "find_note", "query": t, "date_text": t}
    # A dose report in Devanagari or Telugu script may name a medicine the
    # Latin matcher cannot see; let the model transliterate it.
    if not med and NON_LATIN.search(t) and (TAKEN.search(t) or SKIPPED.search(t)) and not GENERIC_DOSE.search(t):
        return None
    if SKIPPED.search(t) and (med or base["time_of_day"]):
        return base | {"intent": "dose_report", "medicine": med, "dose_action": "skipped"}
    if TAKEN.search(t) and (med or base["time_of_day"] or re.search(r"tablet|medicine|dawa|goli|दवा|गोली|మందు|మాత్ర", t, re.IGNORECASE)):
        return base | {"intent": "dose_report", "medicine": med, "dose_action": "taken"}
    if FIND_NOTE.search(t):
        return base | {"intent": "find_note", "query": t, "date_text": t}
    if SCHEDULE_Q.search(t):
        return base | {"intent": "schedule_question"}
    if GUIDE.search(t):
        return base | {"intent": "guide", "query": t}
    if VISIT.search(t):
        return base | {"intent": "visit"}
    return None
