"""Key details from notes: symptoms, events, medicines and readings."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from medimantra.memory.extract import merge, rules_extract

EXAMPLE = "Today I was having knee pain, and then I went to the doctor, and my BP was also 140/110"


def today(u):
    return datetime.now(ZoneInfo(u.tz)).date().isoformat()


def note(u, body):
    r = u.post("/v2/notes", headers=u.key(), json={"observed_on": today(u), "body": body})
    assert r.status_code == 201, r.text
    return r.json()["note"]


def test_rules_find_every_key_detail():
    f = rules_extract(EXAMPLE, ["Metformin 500 mg"])
    assert [(s["kind"], s["body_part"]) for s in f["symptoms"]] == [("pain", "knee")]
    assert [e["kind"] for e in f["events"]] == ["doctor_visit"]
    assert [(v["kind"], v["value"], v["value2"]) for v in f["vitals"]] == [("bp", 140, 110)]
    hi = rules_extract("आज घुटने में दर्द था, डॉक्टर के पास गई, बीपी 140/110 था")
    assert [(s["kind"], s["body_part"]) for s in hi["symptoms"]] == [("pain", "knee")] and hi["events"][0]["kind"] == "doctor_visit"
    m = rules_extract("Forgot my Metformin last night, felt dizzy", ["Metformin 500 mg"])
    assert m["medicines"] == [{"name": "Metformin 500 mg", "action": "missed"}] and m["symptoms"][0]["kind"] == "dizziness"
    fall = rules_extract("Slipped in the bathroom, mild back pain")
    assert fall["events"][0]["kind"] == "fall" and fall["symptoms"][0] == {
        "kind": "pain", "body_part": "back", "severity": "mild", "label": None}


def test_model_only_adds_what_rules_missed():
    rules = rules_extract("knee pain, BP 140/110")
    model = {"symptoms": [{"kind": "pain", "body_part": "knee", "severity": None, "label": None},
                          {"kind": "other", "body_part": None, "severity": None, "label": "itching"}],
             "events": [], "medicines": [],
             "vitals": [{"kind": "bp", "value": 150, "value2": 90, "context": None, "unit": "mmHg", "label": "150/90"},
                        {"kind": "pulse", "value": 88, "value2": None, "context": None, "unit": "bpm", "label": "88 bpm"}]}
    out = merge(rules, model)
    assert [s.get("label") or s["kind"] for s in out["symptoms"]] == ["pain", "itching"]
    assert [(v["kind"], v["value"]) for v in out["vitals"]] == [("bp", 140), ("pulse", 88)]  # rules win for BP


def test_note_is_tagged_and_reading_saved_once(make_user, run_jobs):
    u = make_user(name="Kamala")
    n = note(u, EXAMPLE)
    # The reading is saved at once; the details follow from the worker.
    assert [(v["kind"], v["value"], v["value2"]) for v in n["vitals"]] == [("bp", 140, 110)]
    run_jobs(["note_extract"])
    facts = u.get("/v2/notes").json()["notes"][0]["facts"]
    assert facts["symptoms"][0]["kind"] == "pain" and facts["symptoms"][0]["body_part"] == "knee"
    assert facts["events"][0]["kind"] == "doctor_visit" and facts["by"] == "rules"
    readings = u.get("/v2/vitals").json()["readings"]
    assert [(r["kind"], r["value"], r["source"]) for r in readings] == [("bp", 140, "note")]  # no duplicate


def test_model_reading_in_words_is_saved(make_user, run_jobs, monkeypatch):
    import medimantra.memory.extract as ex
    import medimantra.providers.models as models

    class Model:
        name = "openai"

        def extract_note(self, text, locale, medicines):
            return {"symptoms": [], "events": [], "medicines": [],
                    "vitals": [{"kind": "bp", "value": 140, "value2": 90, "context": None},
                               {"kind": "sugar", "value": 1800, "value2": None, "context": "random"}]}  # implausible

    monkeypatch.setattr(models, "model_provider", lambda: Model())
    u = make_user(name="Words")
    note(u, "my blood pressure was one forty over ninety and sugar eighteen hundred")
    run_jobs(["note_extract"])
    readings = u.get("/v2/vitals").json()["readings"]
    assert [(r["kind"], r["value"], r["value2"]) for r in readings] == [("bp", 140, 90)]  # the implausible sugar is dropped
    assert u.get("/v2/notes").json()["notes"][0]["facts"]["by"] == "rules+model"
    _ = ex


def test_a_newer_edit_wins(make_user, run_jobs, owner):
    u = make_user(name="Edit")
    n = note(u, "knee pain")
    u.patch(f"/v2/notes/{n['id']}", json={"expected_revision": 1, "body": "fever and headache"})
    run_jobs(["note_extract"])
    facts = u.get("/v2/notes").json()["notes"][0]["facts"]
    assert {s["kind"] for s in facts["symptoms"]} == {"fever", "headache"}


@pytest.mark.parametrize("text", ["Note: I fell in the bathroom, BP 150/95"])
def test_voice_note_is_extracted(make_user, run_jobs, text):
    u = make_user(name="Voice")
    t = u.post("/v2/voice/turns", json={"text": text}).json()
    assert t["proposal"]["action"] == "save_note"
    u.post(f"/v2/voice/proposals/{t['proposal']['id']}/confirm", headers=u.key())
    run_jobs(["note_extract"])
    facts = u.get("/v2/notes").json()["notes"][0]["facts"]
    assert facts["events"][0]["kind"] == "fall" and facts["vitals"][0]["value"] == 150


def test_spoken_account_with_reading_is_saved_whole(make_user, run_jobs):
    """Not just the BP: the whole account is the note, the BP goes to Vitals
    and the details are extracted."""
    u = make_user(name="Spoken")
    t = u.post("/v2/voice/turns", json={"text": EXAMPLE}).json()
    assert t["proposal"]["action"] == "save_note"
    assert t["proposal"]["summary"]["body"] == EXAMPLE
    assert "140/110" in t["display_text"]
    u.post(f"/v2/voice/proposals/{t['proposal']['id']}/confirm", headers=u.key())
    run_jobs(["note_extract"])
    n = u.get("/v2/notes").json()["notes"][0]
    assert n["body"] == EXAMPLE
    assert n["facts"]["symptoms"][0]["body_part"] == "knee" and n["facts"]["events"][0]["kind"] == "doctor_visit"
    assert [(r["kind"], r["value"], r["value2"]) for r in u.get("/v2/vitals").json()["readings"]] == [("bp", 140, 110)]


def test_bare_reading_is_still_a_reading(make_user):
    u = make_user(name="Bare")
    t = u.post("/v2/voice/turns", json={"text": "BP 130 over 82"}).json()
    assert t["proposal"]["action"] == "save_vital"


def test_model_paraphrase_never_replaces_the_words(make_user, monkeypatch):
    import medimantra.voice.service as svc

    class Model:
        name = "openai"

        def decide(self, text, locale, medicines):
            return {"intent": "save_note", "note_text": "knee pain", "date_text": None, "medicine": None,
                    "time_of_day": None, "dose_action": None, "query": None}

    monkeypatch.setattr(svc, "model_provider", lambda: Model())
    words = "घुटने में बहुत दर्द रहा, शाम को आराम मिला"
    t = make_user(name="Para").post("/v2/voice/turns", json={"text": words}).json()
    assert t["proposal"]["summary"]["body"] == words
