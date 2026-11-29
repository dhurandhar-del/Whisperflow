"""Map an utterance to an allowed, generic public query. Only app terms
survive, translated to English, so no personal detail reaches the
embedding provider or the guide index."""

from __future__ import annotations

import re

TERMS = {
    "share": ["share", "sharing", "shared", "saajha", "sajha", "साझा", "शेयर", "పంచుకో", "షేర్"],
    "family": ["family", "son", "daughter", "children", "parivar", "परिवार", "बेटा", "बेटी", "కుటుంబ", "కొడుకు", "కూతురు"],
    "invite": ["invite", "bulao", "bulana", "बुला", "ఆహ్వాన"],
    "add": ["add", "jod", "जोड़", "జోడించ", "చేర్చ"],
    "note": ["note", "notes", "remember", "नोट", "याद", "నోట్", "గుర్తు"],
    "stop remove access": ["stop", "remove", "revoke", "band", "hatao", "बंद", "हटा", "ఆపు", "తీసేయ"],
    "doctor appointment": ["doctor", "appointment", "visit", "consult", "डॉक्टर", "डाक्टर", "డాక్టర్", "అపాయింట్"],
    "book": ["book", "booking", "बुक", "బుక్"],
    "prescription": ["prescription", "parchi", "purchi", "पर्ची", "पर्चा", "పర్చీ", "పర్చి", "प्रिस्क्रिप्शन", "ప్రిస్క్రిప్షన్", "చీటీ"],
    "photo scan": ["photo", "scan", "camera", "picture", "फ़ोटो", "फोटो", "ఫోటో"],
    "medicine": ["medicine", "tablet", "dawa", "dawai", "goli", "दवा", "गोली", "మందు", "మాత్ర"],
    "undo": ["undo", "mistake", "wrong", "galti", "गलती", "वापस", "పొరపాటు", "రద్దు"],
    "reminder": ["reminder", "alarm", "रिमाइंडर", "రిమైండర్"],
    "help contact": ["help", "emergency", "contact", "madad", "मदद", "संपर्क", "సహాయ", "సంప్రదింపు"],
    "voice": ["voice", "speak", "awaaz", "आवाज़", "बोल", "గొంతు", "మాట"],
}


def to_public_query(utterance: str) -> str | None:
    t = utterance.lower()
    found = []
    for canonical, words in TERMS.items():
        if any(re.search(rf"(^|\W){re.escape(w)}", t) for w in words):
            found.append(canonical)
    if not found:
        return None
    return "how to " + " ".join(found)
