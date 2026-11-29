"""Resolve spoken or typed dates in English, Hindi and Telugu. A relative
weekday ("Monday") resolves to the most recent past occurrence and the UI
always confirms the resolved date before saving."""

from __future__ import annotations

import re
from datetime import date, timedelta

WEEKDAYS = {
    0: ["monday", "somvar", "somvaar", "सोमवार", "సోమవారం", "somavaram"],
    1: ["tuesday", "mangalvar", "mangalwar", "मंगलवार", "మంగళవారం", "mangalavaram"],
    2: ["wednesday", "budhvar", "budhwar", "बुधवार", "బుధవారం", "budhavaram"],
    3: ["thursday", "guruvar", "guruwar", "गुरुवार", "బృహస్పతివారం", "గురువారం", "guruvaram"],
    4: ["friday", "shukravar", "shukrawar", "शुक्रवार", "శుక్రవారం", "sukravaram"],
    5: ["saturday", "shanivar", "shaniwar", "शनिवार", "శనివారం", "sanivaram"],
    6: ["sunday", "ravivar", "raviwar", "रविवार", "आइतवार", "ఆదివారం", "aadivaram"],
}
TODAY = ["today", "aaj", "आज", "ఈరోజు", "ఈ రోజు", "eeroju"]
YESTERDAY = ["yesterday", "kal raat", "kal", "कल", "निन्ने", "నిన్న", "ninna"]
DAY_BEFORE = ["day before yesterday", "parson", "परसों", "మొన్న", "monna"]


def resolve(text: str, today: date) -> tuple[date, str]:
    """Return (date, how) where how is 'explicit', 'relative', 'weekday' or
    'default'. 'kal' is ambiguous in Hindi; in a note about the past it
    means yesterday, and the confirmation step lets the patient fix it."""
    t = text.lower()
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3])), "explicit"
        except ValueError:
            pass
    m = re.search(r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?\b", t)
    if m:
        y = int(m[3]) if m[3] else today.year
        y = y + 2000 if y < 100 else y
        try:
            d = date(y, int(m[2]), int(m[1]))  # Indian order: day/month
            return d, "explicit"
        except ValueError:
            pass
    for w in DAY_BEFORE:
        if w in t:
            return today - timedelta(days=2), "relative"
    for wd, words in WEEKDAYS.items():
        if any(re.search(rf"(^|\W){re.escape(w)}($|\W)", t) for w in words):
            delta = (today.weekday() - wd) % 7
            return today - timedelta(days=delta), "weekday"
    for w in YESTERDAY:
        if re.search(rf"(^|\W){re.escape(w)}($|\W)", t):
            return today - timedelta(days=1), "relative"
    for w in TODAY:
        if w in t:
            return today, "relative"
    return today, "default"
