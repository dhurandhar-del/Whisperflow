"""Live provider check (uses OpenAI; costs a few cents).

Speech round trip in English, Hindi, Telugu and Hinglish: synthesize with
the TTS model, transcribe with the STT model, then classify with the
decision model where the rules do not already decide. Reports task
accuracy by language, like the speech gate in docs/revamp/technical.md.

Run: uv run python scripts/verify_live.py
"""

from __future__ import annotations

import sys
import time

from medimantra.providers.models import OpenAIProvider
from medimantra.voice.router import rule_decision

MEDS = ["Telma 40", "Glycomet 500", "Ecosprin 75"]
CASES = [
    ("en", "I just took my Telma tablet.", "dose_report", "Telma"),
    ("en", "Could you tell me which pills are left for this evening?", "schedule_question", None),
    ("hi", "मैंने अभी ग्लाइकोमेट ले ली है।", "dose_report", "Glycomet"),
    ("hi", "आज रात को कौन सी गोली खानी है, बताइए।", "schedule_question", None),
    ("hi", "याद रखना, कल सुबह मेरे घुटने में बहुत दर्द था।", "save_note", None),
    ("te", "నేను ఇప్పుడే ఎకోస్ప్రిన్ వేసుకున్నాను.", "dose_report", "Ecosprin"),
    ("te", "రాత్రి ఏ మాత్రలు వేసుకోవాలి?", "schedule_question", None),
    ("hi", "Maine evening wali Telma le li.", "dose_report", "Telma"),
    ("en", "My chest feels tight, please call my son right now.", "help", None),
    ("hi", "पिछली बार डॉक्टर ने शुगर के बारे में क्या कहा था, मैंने कब लिखा था?", "find_note", None),
]


def main() -> int:
    p = OpenAIProvider()
    ok = 0
    by_lang: dict[str, list[int]] = {}
    for lang, text, want, med in CASES:
        t0 = time.time()
        audio = b"".join(p.speak(text, lang))
        heard = p.transcribe(audio, "audio/mpeg", lang, ", ".join(MEDS))
        d = rule_decision(heard, MEDS)
        via = "rules"
        if not d:
            d, via = p.decide(heard, lang, MEDS), "model"
        good = d["intent"] == want and (not med or (d.get("medicine") or "").lower().startswith(med.lower()[:4]))
        ok += good
        by_lang.setdefault(lang, []).append(int(good))
        print(f"{'PASS' if good else 'FAIL'} [{lang}] {time.time() - t0:4.1f}s {via:5} heard={heard!r} -> {d['intent']} {d.get('medicine')}")
    vec = p.embed(["how to share a note with family"])[0]
    print(f"embedding dim {len(vec)}")
    for lang, r in by_lang.items():
        print(f"  {lang}: {sum(r)}/{len(r)}")
    print(f"{ok}/{len(CASES)} voice tasks classified correctly")
    return 0 if ok >= len(CASES) - 1 else 1


if __name__ == "__main__":
    sys.exit(main())
