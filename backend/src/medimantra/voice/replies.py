"""Localized reply templates. Replies are built by Python from verified or
committed rows, never written freely by a model."""

from __future__ import annotations

from datetime import date

T = {
    "en": {
        "nothing_today": "There are no medicines on your schedule for today.",
        "all_done": "You have recorded everything for today. Well done.",
        "next": "Next: {name} {dose} at {time}.",
        "due_now": "Now: {items}.",
        "overdue": "Not yet recorded: {items}.",
        "confirm_taken": "Did you take {name} {dose}, due at {time}? Say yes or tap Confirm.",
        "confirm_skipped": "Record {name} {dose}, due at {time}, as not taken?",
        "saved_taken": "Saved. {name} at {time} is recorded as taken.",
        "saved_skipped": "Saved. {name} at {time} is recorded as not taken.",
        "choose_dose": "I found more than one. Which one did you mean?",
        "no_match_dose": "I could not find a medicine due now that matches. Please check your list for today.",
        "not_due": "{name} is due at {time}. It is too early to record it.",
        "already": "{name} at {time} is already recorded.",
        "confirm_note": "Save this note for {date}: “{text}”?",
        "note_readings": "{readings} will also be added to your vitals.",
        "saved_note": "Saved your note for {date}.",
        "confirm_vital": "Shall I save this reading for {date}: {readings}?",
        "confirm_call": "Shall I call {name} and tell them: “{text}”?",
        "confirm_call_plain": "Shall I call {name} and tell them you need help?",
        "call_who": "Whom should I call?",
        "call_no_contacts": "You have no contacts saved yet. Add one on the Get help screen.",
        "calling": "Calling {name} now. I will tell you what they say.",
        "saved_vital": "Saved: {readings}.",
        "vital_unclear": "I could not catch the numbers. Try saying “BP 130 over 82” or “sugar 118”.",
        "notes_found": "I found {n} notes. The latest is from {date}: “{text}”.",
        "notes_choose": "I found {n} notes. Which one do you mean?",
        "notes_none": "I could not find a note about that.",
        "help": "Opening Get help. You can call directly from there.",
        "visit": "Opening the Doctor page.",
        "guide_none": "I don’t have a guide for that yet.",
        "guide": "Here is how: {title}. {summary}",
        "unclear": "Sorry, I did not understand. You can say “what do I take now” or “I took my morning tablet”.",
        "no_audio": "I could not hear anything. Please try again, or use the buttons.",
        "stale": "Your list changed. Please check this again.",
    },
    "hi": {
        "nothing_today": "आज आपकी सूची में कोई दवा नहीं है।",
        "all_done": "आज की सारी दवाएँ दर्ज हो गई हैं। बहुत अच्छा।",
        "next": "अगली दवा: {name} {dose}, {time} बजे।",
        "due_now": "अभी: {items}।",
        "overdue": "अभी दर्ज नहीं: {items}।",
        "confirm_taken": "क्या आपने {name} {dose} ले ली, जो {time} बजे की थी? हाँ कहें या पक्का करें दबाएँ।",
        "confirm_skipped": "{name} {dose} ({time}) को ‘नहीं ली’ दर्ज करें?",
        "saved_taken": "दर्ज हो गया। {name} ({time}) ली गई।",
        "saved_skipped": "दर्ज हो गया। {name} ({time}) नहीं ली गई।",
        "choose_dose": "एक से ज़्यादा दवाएँ मिलीं। आप कौन सी कह रहे हैं?",
        "no_match_dose": "अभी की कोई मिलती-जुलती दवा नहीं मिली। कृपया आज की सूची देखें।",
        "not_due": "{name} {time} बजे की है। अभी दर्ज करना जल्दी है।",
        "already": "{name} ({time}) पहले से दर्ज है।",
        "confirm_note": "{date} के लिए यह नोट सहेजें: “{text}”?",
        "note_readings": "{readings} आपकी रीडिंग में भी जोड़ दी जाएगी।",
        "saved_note": "{date} का आपका नोट सहेज लिया गया।",
        "confirm_vital": "क्या {date} की यह रीडिंग सहेजूँ: {readings}?",
        "confirm_call": "क्या मैं {name} को कॉल करके बताऊँ: “{text}”?",
        "confirm_call_plain": "क्या मैं {name} को कॉल करके बताऊँ कि आपको मदद चाहिए?",
        "call_who": "मैं किसे कॉल करूँ?",
        "call_no_contacts": "अभी कोई संपर्क सहेजा नहीं है। 'मदद लें' स्क्रीन पर जोड़ें।",
        "calling": "{name} को कॉल कर रहे हैं। उनका जवाब मैं आपको बताऊँगी।",
        "saved_vital": "सहेज लिया: {readings}।",
        "vital_unclear": "मैं अंक नहीं समझ पाई। ऐसे बोलें: “बीपी 130 पर 82” या “शुगर 118”।",
        "notes_found": "{n} नोट मिले। सबसे नया {date} का है: “{text}”।",
        "notes_choose": "{n} नोट मिले। आप कौन सा कह रहे हैं?",
        "notes_none": "इस बारे में कोई नोट नहीं मिला।",
        "help": "मदद का पेज खोल रहे हैं। वहाँ से सीधे फ़ोन कर सकते हैं।",
        "visit": "डॉक्टर का पेज खोल रहे हैं।",
        "guide_none": "इसके लिए अभी कोई गाइड नहीं है।",
        "guide": "तरीका: {title}। {summary}",
        "unclear": "माफ़ कीजिए, समझ नहीं आया। आप कह सकते हैं “अभी कौन सी दवा लेनी है” या “मैंने सुबह की दवा ले ली”।",
        "no_audio": "कुछ सुनाई नहीं दिया। फिर से कोशिश करें, या बटन इस्तेमाल करें।",
        "stale": "आपकी सूची बदल गई है। कृपया फिर से देखें।",
    },
    "te": {
        "nothing_today": "ఈరోజు మీ జాబితాలో మందులు లేవు.",
        "all_done": "ఈరోజు మందులన్నీ నమోదు అయ్యాయి. చాలా బాగుంది.",
        "next": "తదుపరి: {name} {dose}, {time}కి.",
        "due_now": "ఇప్పుడు: {items}.",
        "overdue": "ఇంకా నమోదు కాలేదు: {items}.",
        "confirm_taken": "{time}కి వేసుకోవాల్సిన {name} {dose} వేసుకున్నారా? అవును అనండి లేదా నిర్ధారించు నొక్కండి.",
        "confirm_skipped": "{name} {dose} ({time}) వేసుకోలేదని నమోదు చేయాలా?",
        "saved_taken": "నమోదైంది. {name} ({time}) వేసుకున్నారు.",
        "saved_skipped": "నమోదైంది. {name} ({time}) వేసుకోలేదు.",
        "choose_dose": "ఒకటి కంటే ఎక్కువ దొరికాయి. మీరు ఏది అంటున్నారు?",
        "no_match_dose": "ఇప్పుడు సరిపోయే మందు దొరకలేదు. దయచేసి ఈరోజు జాబితా చూడండి.",
        "not_due": "{name} {time}కి. ఇప్పుడే నమోదు చేయడం తొందర.",
        "already": "{name} ({time}) ఇప్పటికే నమోదైంది.",
        "confirm_note": "{date} కోసం ఈ నోట్ సేవ్ చేయాలా: “{text}”?",
        "note_readings": "{readings} మీ రీడింగ్‌లలో కూడా చేరుతుంది.",
        "saved_note": "{date} నోట్ సేవ్ అయింది.",
        "confirm_vital": "{date} కోసం ఈ రీడింగ్ సేవ్ చేయాలా: {readings}?",
        "confirm_call": "{name}కి కాల్ చేసి ఇలా చెప్పాలా: “{text}”?",
        "confirm_call_plain": "{name}కి కాల్ చేసి మీకు సహాయం కావాలని చెప్పాలా?",
        "call_who": "ఎవరికి కాల్ చేయాలి?",
        "call_no_contacts": "ఇంకా సంప్రదింపులు సేవ్ చేయలేదు. 'సహాయం' స్క్రీన్‌లో జోడించండి.",
        "calling": "{name}కి కాల్ చేస్తున్నాం. వారి జవాబు మీకు చెబుతాను.",
        "saved_vital": "సేవ్ అయింది: {readings}.",
        "vital_unclear": "అంకెలు అర్థం కాలేదు. “బీపీ 130 ఓవర్ 82” లేదా “షుగర్ 118” అని చెప్పండి.",
        "notes_found": "{n} నోట్లు దొరికాయి. తాజాది {date} నాటిది: “{text}”.",
        "notes_choose": "{n} నోట్లు దొరికాయి. మీరు ఏది అంటున్నారు?",
        "notes_none": "దాని గురించి నోట్ దొరకలేదు.",
        "help": "సహాయం పేజీ తెరుస్తున్నాం. అక్కడి నుండి నేరుగా ఫోన్ చేయవచ్చు.",
        "visit": "డాక్టర్ పేజీ తెరుస్తున్నాం.",
        "guide_none": "దీనికి ఇంకా గైడ్ లేదు.",
        "guide": "ఇలా చేయండి: {title}. {summary}",
        "unclear": "క్షమించండి, అర్థం కాలేదు. “ఇప్పుడు ఏ మందు వేసుకోవాలి” లేదా “ఉదయం మాత్ర వేసుకున్నాను” అని చెప్పవచ్చు.",
        "no_audio": "ఏమీ వినిపించలేదు. మళ్లీ ప్రయత్నించండి, లేదా బటన్లు వాడండి.",
        "stale": "మీ జాబితా మారింది. దయచేసి మళ్లీ చూడండి.",
    },
}

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "te": ["జనవరి", "ఫిబ్రవరి", "మార్చి", "ఏప్రిల్", "మే", "జూన్", "జూలై", "ఆగస్టు", "సెప్టెంబరు", "అక్టోబరు", "నవంబరు", "డిసెంబరు"],
}
WEEKDAYS = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "te": ["సోమవారం", "మంగళవారం", "బుధవారం", "గురువారం", "శుక్రవారం", "శనివారం", "ఆదివారం"],
}


def say(locale: str, key: str, **kw) -> str:
    return T.get(locale, T["en"])[key].format(**kw).replace("  ", " ").strip()


def fmt_date(d: date, locale: str) -> str:
    return f"{WEEKDAYS[locale][d.weekday()]}, {d.day} {MONTHS[locale][d.month - 1]}"


def fmt_time(hhmm: str, locale: str) -> str:
    h, m = map(int, hhmm.split(":"))
    if locale == "en":
        return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"
    return f"{h}:{m:02d}"


VITAL_NAMES = {
    "en": {"bp": "BP", "sugar": "Sugar", "pulse": "Pulse", "weight": "Weight",
           "fasting": "fasting", "after_food": "after food"},
    "hi": {"bp": "बीपी", "sugar": "शुगर", "pulse": "पल्स", "weight": "वज़न",
           "fasting": "खाली पेट", "after_food": "खाने के बाद"},
    "te": {"bp": "బీపీ", "sugar": "షుగర్", "pulse": "పల్స్", "weight": "బరువు",
           "fasting": "పరగడుపున", "after_food": "భోజనం తర్వాత"},
}


def fmt_readings(readings: list[dict], locale: str) -> str:
    """"BP 130/82, Sugar 118 mg/dL (fasting)" in the reply language."""
    names = VITAL_NAMES.get(locale, VITAL_NAMES["en"])
    parts = []
    for r in readings:
        part = f"{names[r['kind']]} {r['label']}"
        if r.get("context") in ("fasting", "after_food"):
            part += f" ({names[r['context']]})"
        parts.append(part)
    return ", ".join(parts)


# What the patient hears when a relay call ends ("Ravi is on the way").
RELAY = {
    "en": {"on_the_way": "{name} is on the way.", "getting_ready": "{name} is getting ready to come.",
           "will_call": "{name} will call you.", "cannot_come": "{name} can't come right now.", "other": "{name} replied.",
           "said": "They said: {text}", "no_answer": "{name} didn't answer. Try someone else, or call 112.",
           "failed": "The call to {name} could not be placed. Please try calling directly.",
           "answered": "{name} heard your message but didn't say anything back."},
    "hi": {"on_the_way": "{name} आ रहे हैं।", "getting_ready": "{name} आने की तैयारी कर रहे हैं।",
           "will_call": "{name} आपको कॉल करेंगे।", "cannot_come": "{name} अभी नहीं आ सकते।", "other": "{name} ने जवाब दिया।",
           "said": "उन्होंने कहा: {text}", "no_answer": "{name} ने फ़ोन नहीं उठाया। किसी और को कॉल करें, या 112 पर कॉल करें।",
           "failed": "{name} को कॉल नहीं हो सकी। सीधे कॉल करके देखें।",
           "answered": "{name} ने आपका संदेश सुना, पर कुछ जवाब नहीं दिया।"},
    "te": {"on_the_way": "{name} వస్తున్నారు.", "getting_ready": "{name} రావడానికి సిద్ధమవుతున్నారు.",
           "will_call": "{name} మీకు కాల్ చేస్తారు.", "cannot_come": "{name} ఇప్పుడు రాలేరు.", "other": "{name} జవాబు ఇచ్చారు.",
           "said": "వారు చెప్పారు: {text}", "no_answer": "{name} ఫోన్ ఎత్తలేదు. వేరొకరికి కాల్ చేయండి, లేదా 112కి కాల్ చేయండి.",
           "failed": "{name}కి కాల్ కుదరలేదు. నేరుగా కాల్ చేసి చూడండి.",
           "answered": "{name} మీ సందేశం విన్నారు, కానీ జవాబు చెప్పలేదు."},
}


def relay_text(locale: str, state: str, status: str | None, name: str, said: str | None) -> str:
    t = RELAY.get(locale, RELAY["en"])
    if state == "responded":
        out = t[status or "other"].format(name=name)
        return f"{out} {t['said'].format(text=said)}" if said else out
    return t.get(state, t["failed"]).format(name=name)
