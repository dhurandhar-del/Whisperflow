"""Find vital readings in free text: "BP 130 over 82", "sugar 118 fasting",
"बीपी 130/84", "pulse 76", "weight 61.5 kg".

Deterministic and shared by voice turns, typed notes and voice notes. A
keyword must come first and the number must follow within a few words, so
"took 2 tablets at 8" never becomes a reading. Implausible values are
dropped, never clamped."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass

RANGES = {
    "bp": (60, 260),
    "bp2": (30, 160),
    "sugar": (20, 600),
    "pulse": (25, 220),
    "weight": (10, 300),
}
UNITS = {"bp": "mmHg", "sugar": "mg/dL", "pulse": "bpm", "weight": "kg"}

# Devanagari and Telugu digits, so "१३०/८२" reads like "130/82".
_DIGITS = str.maketrans("०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯", "01234567890123456789")

_GAP = r"[^\d\n]{0,24}?"  # a few words between the keyword and the number
_NUM = r"(\d{2,3}(?:[.,]\d)?)"
_SEP = r"\s*(?:/|over|by|upon|पर|बटा|బై|ఓవర్|\\)\s*"

KEYWORDS = {
    "bp": r"\bb\.?\s?p\b|blood\s*pressure|\bpressure\b|बी\s?\.?\s?पी|ब्लड\s*प्रेशर|रक्तचाप|బీ\s?పీ|రక్తపోటు|బిపి",
    "sugar": r"\bsugar\b|\bglucose\b|\bshugar\b|शुगर|शक्कर|ग्लूकोज़?|షుగర్|చక్కెర|గ్లూకోజ్",
    "pulse": r"\bpulse\b|heart\s*rate|\bnabz\b|नब्ज़?|पल्स|धड़कन|నాడి|పల్స్|గుండె\s*వేగం",
    "weight": r"\bweight\b|\bwazan\b|\bvajan\b|वज़न|वजन|బరువు",
}
FASTING = re.compile(r"fasting|empty\s*stomach|before\s*(food|breakfast|eating)|khali\s*pet|खाली\s*पेट|"
                     r"నిరాహార|ఖాళీ\s*కడుపు|పరగడుపు|\bfbs\b", re.IGNORECASE)
AFTER_FOOD = re.compile(r"after\s*(food|meal|eating|lunch|dinner|breakfast)|\bpp\b|\bppbs\b|post\s*prandial|"
                        r"khane\s*ke\s*baad|खाने\s*के\s*बाद|భోజనం\s*తర్వాత|తిన్న\s*తర్వాత", re.IGNORECASE)


@dataclass(frozen=True)
class Reading:
    kind: str
    value: float
    value2: float | None = None
    context: str | None = None

    @property
    def unit(self) -> str:
        return UNITS[self.kind]

    def label(self) -> str:
        if self.kind == "bp":
            return f"{_fmt(self.value)}/{_fmt(self.value2)}"
        return f"{_fmt(self.value)} {self.unit}"

    def as_dict(self) -> dict:
        return asdict(self) | {"unit": self.unit, "label": self.label()}


def _fmt(v: float | None) -> str:
    if v is None:
        return ""
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}"


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def plausible(r: Reading) -> bool:
    lo, hi = RANGES[r.kind]
    if not lo <= r.value <= hi:
        return False
    if r.kind == "bp":
        lo2, hi2 = RANGES["bp2"]
        return r.value2 is not None and lo2 <= r.value2 <= hi2 and r.value > r.value2
    return r.value2 is None


def normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text).translate(_DIGITS)


def parse_readings(text: str) -> list[Reading]:
    """Every plausible reading in the text, at most one per kind, in order."""
    t = normalize(text or "")
    found: list[tuple[int, Reading]] = []
    for kind, kw in KEYWORDS.items():
        for m in re.finditer(rf"(?:{kw})", t, re.IGNORECASE):
            rest = t[m.end():]
            if kind == "bp":
                mm = re.match(rf"{_GAP}{_NUM}{_SEP}{_NUM}", rest, re.IGNORECASE)
                if not mm:
                    continue
                r = Reading("bp", _num(mm.group(1)), _num(mm.group(2)))
            else:
                mm = re.match(rf"{_GAP}{_NUM}", rest, re.IGNORECASE)
                if not mm:
                    continue
                # "sugar 130/80" is not a sugar reading.
                if re.match(rf"{_SEP}\d", rest[mm.end():], re.IGNORECASE):
                    continue
                context = None
                if kind == "sugar":
                    window = t[max(0, m.start() - 40): m.end() + mm.end() + 40]
                    context = "fasting" if FASTING.search(window) else "after_food" if AFTER_FOOD.search(window) else "random"
                r = Reading(kind, _num(mm.group(1)), None, context)
            if plausible(r):
                found.append((m.start(), r))
                break
    found.sort(key=lambda x: x[0])
    return [r for _, r in found]


def has_vital_keyword(text: str) -> bool:
    t = normalize(text or "")
    return any(re.search(kw, t, re.IGNORECASE) for kw in KEYWORDS.values())
