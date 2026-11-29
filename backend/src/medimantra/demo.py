"""Seed fictional demo accounts for hackathon judges and walkthroughs.

    python -m medimantra.demo            # create if missing (idempotent)
    python -m medimantra.demo --reset    # delete the demo patients first

Every account is fictional and signs in through the identity emulator (by
email, or by phone number with a one-time code), so this only runs when the
emulator is enabled. Data is created through the real API (policies, request
keys, audit) in-process. The exceptions, written with the owner connection
using the same columns the API writes, are:

- past dose history (doses can only be confirmed around their due time),
- the patient's birth year and the clinician-set vital targets (no API),
- (nothing else: appointment requests are made and approved through the API,
  the doctor approving as themselves).

Accounts (phone numbers work with the emulator's code sign-in):
  kamala.demo@example.com       +91 98765 43210  patient, English, the design's main persona
  sunita.demo@example.com       +91 98765 43211  patient, Hindi
  ravi.demo@example.com         +91 98765 43212  family: Kamala's son (medicines, notes, vitals)
  priya.demo@example.com        +91 98765 43213  family: Kamala's daughter (medicines only)
  ramesh.demo@example.com       +91 98765 43214  patient, Hindi, diabetes (request waiting for Dr. Qureshi)
  fatima.demo@example.com       +91 98765 43215  patient, English, knee arthritis (request waiting for Dr. Menon)
  venkat.demo@example.com       +91 98765 43216  patient, Telugu, elder care (approved with Dr. Kapoor)
  meera.rao@clinic.example.com       +91 98765 43220  clinician, general physician (seeded by migrate)
  kavita.menon@clinic.example.com    +91 98765 43221  clinician, orthopaedics
  farhan.qureshi@clinic.example.com  +91 98765 43222  clinician, diabetes & endocrinology
  neha.kapoor@clinic.example.com     +91 98765 43223  clinician, geriatric medicine
  suresh.demo@example.com, lakshmi.demo@example.com   patients with visits on Dr. Rao's list

Each doctor's calendar has requests waiting with the patient's note (approve
or decline them) and visits already approved.
"""

from __future__ import annotations

import random
import sys
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

from .config import settings

TZ = "Asia/Kolkata"
KAMALA = "kamala.demo@example.com"
SUNITA = "sunita.demo@example.com"
RAVI = "ravi.demo@example.com"
PRIYA = "priya.demo@example.com"
SURESH = "suresh.demo@example.com"
LAKSHMI = "lakshmi.demo@example.com"
RAMESH = "ramesh.demo@example.com"
FATIMA = "fatima.demo@example.com"
VENKAT = "venkat.demo@example.com"
PATIENTS = [KAMALA, SUNITA, SURESH, LAKSHMI, RAMESH, FATIMA, VENKAT]
DOCTORS = {
    "meera": ("meera.rao@clinic.example.com", "Dr. Meera Rao"),
    "kavita": ("kavita.menon@clinic.example.com", "Dr. Kavita Menon"),
    "farhan": ("farhan.qureshi@clinic.example.com", "Dr. Farhan Qureshi"),
    "neha": ("neha.kapoor@clinic.example.com", "Dr. Neha Kapoor"),
}
FAMILY = [RAVI, PRIYA]

KAMALA_MEDS = [
    {"medicine_name": "Amlodipine 5 mg", "dose_text": "1 tablet", "times": ["08:00"], "instructions": "Before breakfast"},
    {"medicine_name": "Metformin 500 mg", "dose_text": "1 tablet", "times": ["14:00", "20:00"], "instructions": "After food"},
    {"medicine_name": "Atorvastatin 10 mg", "dose_text": "1 tablet", "times": ["21:30"], "instructions": "At bedtime"},
]
# Kamala's last six days, one letter per dose in time order (08:00, 14:00,
# 20:00, 21:30): T taken, S skipped, N no entry. Gives the design's shape:
# a rough start to the week, then mostly full days.
KAMALA_PATTERN = {6: "TSTS", 5: "TNTS", 4: "TTTT", 3: "TTTT", 2: "TTST", 1: "TTTT"}
SUNITA_MEDS = [
    {"medicine_name": "Thyronorm 50", "dose_text": "1 गोली", "times": ["07:00"], "instructions": "खाली पेट"},
    {"medicine_name": "Shelcal 500", "dose_text": "1 गोली", "times": ["14:00"], "instructions": "खाने के बाद"},
    {"medicine_name": "Amlong 5", "dose_text": "1 गोली", "times": ["21:00"], "instructions": "रात को"},
]
SURESH_MEDS = [
    {"medicine_name": "Telmisartan 40 mg", "dose_text": "1 tablet", "times": ["08:00"], "instructions": "After breakfast"},
    {"medicine_name": "Glimepiride 1 mg", "dose_text": "1 tablet", "times": ["07:30"], "instructions": "Before breakfast"},
    {"medicine_name": "Rosuvastatin 10 mg", "dose_text": "1 tablet", "times": ["21:00"], "instructions": "At bedtime"},
]
RAMESH_MEDS = [
    {"medicine_name": "Glycomet GP 1", "dose_text": "1 गोली", "times": ["08:30", "20:30"], "instructions": "खाने के साथ"},
    {"medicine_name": "Telma 40", "dose_text": "1 गोली", "times": ["09:00"], "instructions": "नाश्ते के बाद"},
    {"medicine_name": "Ecosprin 75", "dose_text": "1 गोली", "times": ["14:00"], "instructions": "दोपहर खाने के बाद"},
]
FATIMA_MEDS = [
    {"medicine_name": "Calcium + Vitamin D3", "dose_text": "1 tablet", "times": ["14:00"], "instructions": "After lunch"},
    {"medicine_name": "Glucosamine 500 mg", "dose_text": "1 tablet", "times": ["09:00"], "instructions": "After breakfast"},
    {"medicine_name": "Paracetamol 650 mg", "dose_text": "1 tablet", "times": ["21:00"], "instructions": "Only if knee pain"},
]
VENKAT_MEDS = [
    {"medicine_name": "Donepezil 5 mg", "dose_text": "1 మాత్ర", "times": ["21:00"], "instructions": "రాత్రి పడుకునే ముందు"},
    {"medicine_name": "Amlodipine 5 mg", "dose_text": "1 మాత్ర", "times": ["08:00"], "instructions": "టిఫిన్ తర్వాత"},
    {"medicine_name": "Tamsulosin 0.4 mg", "dose_text": "1 మాత్ర", "times": ["20:00"], "instructions": "భోజనం తర్వాత"},
]
LAKSHMI_MEDS = [
    {"medicine_name": "Levothyroxine 50 mcg", "dose_text": "1 tablet", "times": ["06:30"], "instructions": "Empty stomach"},
]


class Client:
    def __init__(self, app, email: str, name: str):
        from fastapi.testclient import TestClient

        origin = settings().public_origin.rstrip("/")
        self.c = TestClient(app, base_url=origin, headers={"Origin": origin})
        tok = self.c.post("/dev-idp/token", json={"email": email, "name": name})
        tok.raise_for_status()
        self.ok(self.c.post("/v2/session", json={"id_token": tok.json()["id_token"]}))

    @staticmethod
    def ok(r, *codes):
        if r.status_code not in (codes or (200, 201)):
            raise SystemExit(f"{r.request.method} {r.request.url.path} -> {r.status_code} {r.text[:300]}")
        return r.json()

    def get(self, path, **kw):
        return self.ok(self.c.get(path, **kw))

    def post(self, path, *, key=False, codes=(), **kw):
        if key:
            kw.setdefault("headers", {})["Idempotency-Key"] = uuid.uuid4().hex
        return self.ok(self.c.post(path, **kw), *codes)

    def patch(self, path, **kw):
        return self.ok(self.c.patch(path, **kw))

    def me(self):
        return self.get("/v2/me")

    def ensure_profile(self, name: str, locale: str) -> dict | None:
        me = self.me()
        if me["profile"]:
            return None
        return self.post("/v2/me/patient-profile", json={"display_name": name, "locale": locale, "time_zone": TZ})

    def publish(self, items: list[dict]) -> None:
        d = self.post("/v2/prescriptions/drafts/manual", json={"items": items})["draft"]
        self.post(f"/v2/prescriptions/{d['id']}/publish", key=True,
                  json={"draft_revision": d["revision"], "items": items, "keep_item_ids": []})

    def note(self, days_ago: int, body: str, shared: bool = False) -> str:
        on = (datetime.now(ZoneInfo(TZ)).date() - timedelta(days=days_ago)).isoformat()
        return self.post("/v2/notes", key=True, json={"observed_on": on, "body": body, "shared_with_family": shared})["note"]["id"]

    def vital(self, days_ago: int, hhmm: str, kind: str, value: float, value2: float | None = None,
              context: str | None = None, source: str = "voice") -> bool:
        tz = ZoneInfo(TZ)
        d = datetime.now(tz).date() - timedelta(days=days_ago)
        when = datetime.combine(d, time.fromisoformat(hhmm), tz)
        if when > datetime.now(tz):
            return False  # not measured yet today
        self.post("/v2/vitals", key=True, json={"kind": kind, "value": value, "value2": value2, "context": context,
                                                 "measured_at": when.isoformat(), "source": source})
        return True

    def confirm_due(self, skip: set[str] = frozenset()) -> int:
        """Record today's confirmable doses (taken, or skipped for names in skip)."""
        n = 0
        for it in self.get("/v2/today")["items"]:
            if it.get("can_confirm") and it.get("state") == "pending" and it.get("status") != "upcoming":
                kind = "skipped" if it["medicine_name"] in skip else "taken"
                r = self.c.post(f"/v2/doses/{it['id']}/events", headers={"Idempotency-Key": uuid.uuid4().hex},
                                json={"kind": kind, "expected_revision": it["revision"]})
                n += r.status_code == 200
        return n

    def invite(self, family: Client, email: str, relationship: str, scopes: list[str]) -> None:
        inv = self.post("/v2/family/invites", json={"email": email, "relationship": relationship, "scopes": scopes})
        family.post("/v2/family/invites/accept", json={"token": inv["accept_url"].rsplit("/", 1)[1]})

    def book(self, slot_id: str, note_ids: list[str], note: str | None = None) -> str:
        sel = {"note_ids": note_ids, "include_schedule": True, "include_doses": True, "include_vitals": True}
        pv = self.post("/v2/visits/preview", json=sel)
        r = self.post("/v2/visits", key=True, codes=(200, 201, 202),
                      json={**sel, "slot_id": slot_id, "preview_hash": pv["preview_hash"], "note": note})
        return r["appointment"]["id"]


def owner():
    return psycopg.connect(settings().owner_database_url, row_factory=dict_row)


def patient_ids(cur, email: str) -> tuple:
    cur.execute("select p.id as pid, a.id as aid from patient_profiles p join accounts a on a.id = p.account_id"
                " where a.email = %s", (email,))
    r = cur.fetchone()
    return r["pid"], r["aid"]


def backfill_history(email: str, days: int, seed: int, miss_rate: float = 0.15,
                     pattern: dict[int, str] | None = None) -> int:
    """Past dose history for the demo charts (see module docstring). With a
    pattern, days in it follow it exactly; other days (including today's
    already-past doses) are taken unless the seeded roll says otherwise."""
    rnd = random.Random(seed)
    tz = ZoneInfo(TZ)
    now = datetime.now(tz)
    today = now.date()
    cutoff = now - timedelta(minutes=settings().overdue_grace_minutes)
    written = 0
    with owner() as conn, conn.cursor() as cur:
        pid, aid = patient_ids(cur, email)
        cur.execute("select i.* from schedule_items i join schedule_versions v on v.id = i.schedule_version_id"
                    " where v.patient_id = %s and v.valid_to is null", (pid,))
        slots = sorted(((t, it) for it in cur.fetchall() for t in it["times"]), key=lambda x: x[0])
        # Includes today's doses that were already past when the schedule was
        # published (the API only creates occurrences from now - grace).
        for back in range(days, -1, -1):
            d: date = today - timedelta(days=back)
            letters = (pattern or {}).get(back)
            for idx, (t, it) in enumerate(slots):
                hh, mm = map(int, t.split(":"))
                due = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)
                if due >= cutoff:
                    continue
                if letters and idx < len(letters):
                    state = {"T": "taken", "S": "skipped", "N": "pending"}[letters[idx]]
                elif back == 0 or pattern:
                    state = "taken"
                else:
                    roll = rnd.random()
                    state = "pending" if roll < miss_rate * 0.4 else ("skipped" if roll < miss_rate else "taken")
                at = due + timedelta(minutes=rnd.randint(2, 25))
                cur.execute(
                    "insert into dose_occurrences (patient_id, schedule_item_id, due_at, local_date, local_time,"
                    " label_name, label_dose, label_instructions, state, state_at, revision)"
                    " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
                    " on conflict (schedule_item_id, due_at) do nothing returning id",
                    (pid, it["id"], due, d, t, it["medicine_name"], it["dose_text"], it["instructions"], state,
                     None if state == "pending" else at, 1 if state == "pending" else 2),
                )
                row = cur.fetchone()
                if row and state != "pending":
                    cur.execute(
                        "insert into dose_events (occurrence_id, patient_id, kind, source, actor_account,"
                        " revision_after, created_at) values (%s,%s,%s,%s,%s,2,%s)",
                        (row["id"], pid, state, rnd.choice(["touch", "touch", "voice"]), aid, at),
                    )
                written += bool(row)
        conn.commit()
    return written


def set_profile_facts(email: str, birth_year: int, targets: list[tuple] = ()) -> None:
    """Birth year and clinician-set targets have no patient-facing API."""
    with owner() as conn, conn.cursor() as cur:
        pid, _ = patient_ids(cur, email)
        cur.execute("update patient_profiles set birth_year = %s where id = %s", (birth_year, pid))
        for kind, low, high, low2, high2, set_by in targets:
            cur.execute(
                "insert into vital_targets (patient_id, kind, low, high, low2, high2, set_by) values (%s,%s,%s,%s,%s,%s,%s)"
                " on conflict (patient_id, kind) do update set low = excluded.low, high = excluded.high,"
                " low2 = excluded.low2, high2 = excluded.high2, set_by = excluded.set_by, updated_at = now()",
                (pid, kind, low, high, low2, high2, set_by),
            )
        conn.commit()


def doctor_slot(doctor_email: str, days_ahead: int, hh: int, mm: int) -> str | None:
    tz = ZoneInfo(TZ)
    start = datetime.combine(datetime.now(tz).date() + timedelta(days=days_ahead), time(hh, mm), tz)
    with owner() as conn, conn.cursor() as cur:
        cur.execute(
            "select s.id from visit_slots s join providers p on p.id = s.provider_id"
            " join accounts a on a.id = p.account_id where a.email = %s and s.starts_at = %s"
            " and not exists (select 1 from appointments x where x.slot_id = s.id and x.status in ('requested', 'confirmed'))",
            (doctor_email, start),
        )
        r = cur.fetchone()
    return str(r["id"]) if r else None


def meera_slot(days_ahead: int, hh: int, mm: int) -> str | None:
    return doctor_slot(DOCTORS["meera"][0], days_ahead, hh, mm)


def has_live_visit(patient_email: str, doctor_email: str) -> bool:
    with owner() as conn, conn.cursor() as cur:
        cur.execute(
            "select 1 from appointments x join patient_profiles p on p.id = x.patient_id"
            " join accounts pa on pa.id = p.account_id join providers pr on pr.id = x.provider_id"
            " join accounts da on da.id = pr.account_id join visit_slots s on s.id = x.slot_id"
            " where pa.email = %s and da.email = %s and x.status in ('requested', 'confirmed') and s.starts_at > now()",
            (patient_email, doctor_email),
        )
        return cur.fetchone() is not None


def request_visit(app, patient: Client | None, patient_email: str, patient_name: str, doctor: str,
                  when: tuple[int, int, int], note: str | None, approve: bool = False, note_ids=()) -> None:
    """The patient requests a time with a doctor (optionally with a note);
    with approve, the doctor signs in and approves it. Skipped if the patient
    already has an upcoming visit with that doctor, so reruns add nothing."""
    email, name = DOCTORS[doctor]
    if has_live_visit(patient_email, email):
        return
    slot = doctor_slot(email, *when)
    if not slot:
        return
    patient = patient or Client(app, patient_email, patient_name)
    appt = patient.book(slot, list(note_ids), note)
    if approve:
        Client(app, email, name).post(f"/v2/clinician/visits/{appt}/decision", json={"approve": True})
    print(f"{patient_name} -> {name}: {'approved' if approve else 'waiting for the doctor'}")


def reset() -> None:
    with psycopg.connect(settings().owner_database_url, autocommit=True) as conn:
        for email in PATIENTS + FAMILY:
            conn.execute("delete from sessions where account_id in (select id from accounts where email = %s)", (email,))
        rows = conn.execute("select p.id from patient_profiles p join accounts a on a.id = p.account_id"
                            " where a.email = any(%s)", (PATIENTS,)).fetchall()
        ids = [r[0] for r in rows]
        if not ids:
            return
        # Child tables first; the schema has no cascades by design.
        for table, col in (
            ("packet_items", "packet_id in (select id from visit_packets where appointment_id in"
                             " (select id from appointments where patient_id = any(%s)))"),
            ("visit_packets", "appointment_id in (select id from appointments where patient_id = any(%s))"),
            ("notifications", "patient_id = any(%s)"),
            ("appointments", "patient_id = any(%s)"), ("help_attempts", "patient_id = any(%s)"),
            ("help_contacts", "patient_id = any(%s)"), ("dose_events", "patient_id = any(%s)"),
            ("dose_occurrences", "patient_id = any(%s)"),
            ("schedule_items", "schedule_version_id in (select id from schedule_versions where patient_id = any(%s))"),
            ("schedule_versions", "patient_id = any(%s)"),
            ("draft_images", "draft_id in (select id from prescription_drafts where patient_id = any(%s))"),
            ("prescription_drafts", "patient_id = any(%s)"),
            ("vital_readings", "patient_id = any(%s)"), ("vital_targets", "patient_id = any(%s)"),
            ("health_notes", "patient_id = any(%s)"),
            ("voice_proposals", "patient_id = any(%s)"), ("voice_turns", "patient_id = any(%s)"),
            ("grants", "patient_id = any(%s)"), ("invite_tokens", "patient_id = any(%s)"),
            ("outbox", "patient_id = any(%s)"), ("audit_events", "patient_id = any(%s)"),
            ("patient_profiles", "id = any(%s)"),
        ):
            try:
                with conn.transaction():
                    conn.execute(f"delete from {table} where {col}", (ids,))  # noqa: S608 - fixed identifiers
            except (psycopg.errors.UndefinedColumn, psycopg.errors.UndefinedTable):
                pass
    print("demo patients removed")


# Two weeks of morning readings for Kamala: (days ago, systolic, diastolic, pulse, fasting sugar).
KAMALA_READINGS = [
    (13, 136, 86, 78, 124), (12, 134, 85, 80, 121), (11, 138, 88, 79, 126), (10, 131, 84, 77, None),
    (9, 135, 86, 78, 122), (8, 133, 85, 76, 119), (7, 130, 84, 77, 117), (5, 129, 83, 75, 121),
    (4, 131, 84, 77, 116), (3, 127, 82, 74, 114), (2, 130, 83, 76, 120), (1, 126, 81, 75, 115),
    (0, 128, 82, 76, 118),
]


def seed_kamala(app) -> Client | None:
    kamala = Client(app, KAMALA, "Kamala Devi")
    if not kamala.ensure_profile("Kamala Devi", "en"):
        print("kamala: exists, skipped")
        return None
    kamala.patch("/v2/me/preferences", json={"text_size": "large", "voice_speed": "slow"})
    set_profile_facts(KAMALA, 1958, [
        ("bp", 90, 140, 60, 90, "Dr. Meera Rao"),
        ("sugar", 80, 130, None, None, "Dr. Meera Rao"),
    ])
    kamala.publish(KAMALA_MEDS)
    print("kamala: history rows", backfill_history(KAMALA, days=6, seed=7, pattern=KAMALA_PATTERN))
    print("kamala: doses recorded today", kamala.confirm_due())

    # Notes, newest first in the list. The BP note becomes a reading.
    kamala.note(12, "Started Atorvastatin at bedtime as advised.", shared=True)
    dizzy = kamala.note(8, "Felt dizzy after standing up quickly. Once only.")
    bp_note = kamala.note(6, "BP at home 132/84 in the morning.")
    knee = kamala.note(2, "Knee pain after evening walk. Mild, went away after rest.", shared=True)

    for back, sys_, dia, pulse, sugar in KAMALA_READINGS:
        typed = back in (10, 4)
        kamala.vital(back, "08:00", "bp", sys_, dia, source="typed" if typed else "voice")
        kamala.vital(back, "08:00", "pulse", pulse, source="typed" if typed else "voice")
        if sugar:
            kamala.vital(back, "07:30", "sugar", sugar, context="fasting", source="voice")
    kamala.vital(8, "07:15", "weight", 61.8, source="typed")
    kamala.vital(1, "07:15", "weight", 61.5, source="typed")

    kamala.post("/v2/help/contacts", codes=(200, 201),
                json={"name": "Ravi (son)", "phone": "+91 98765 00210", "auto_contact": True})

    ravi = Client(app, RAVI, "Ravi Kumar")
    kamala.invite(ravi, RAVI, "Son", ["doses", "schedule", "notes", "vitals"])
    priya = Client(app, PRIYA, "Priya Kumar")
    kamala.invite(priya, PRIYA, "Daughter", ["doses", "schedule"])

    request_visit(None, kamala, KAMALA, "Kamala Devi", "meera", (5, 11, 0),
                  "Routine BP and sugar review. Knee hurts after walks.", approve=True, note_ids=[knee, bp_note])
    _ = dizzy  # kept private: not shared with family or the doctor
    print("kamala: ready")
    return kamala


def seed_other_patient(app, email, name, locale, meds, birth_year, notes, readings, visit=None, approve=True,
                       visit_note=None):
    c = Client(app, email, name)
    if not c.ensure_profile(name, locale):
        print(f"{name}: exists, skipped")
        return None
    set_profile_facts(email, birth_year)
    c.publish(meds)
    print(f"{name}: history rows", backfill_history(email, days=6, seed=sum(email.encode()), miss_rate=0.1))
    c.confirm_due()
    note_ids = [c.note(back, body, shared) for back, body, shared in notes]
    for back, hhmm, kind, v, v2, ctx in readings:
        c.vital(back, hhmm, kind, v, v2, ctx)
    if visit:
        request_visit(app, c, email, name, "meera", visit, visit_note, approve=approve, note_ids=note_ids)
    print(f"{name}: ready")
    return c


def main() -> None:
    s = settings()
    if not s.idp_emulator or s.env == "production":
        raise SystemExit("demo accounts need the identity emulator (MM_ENV != production)")
    if "--reset" in sys.argv:
        reset()

    from .main import app

    seed_kamala(app)
    seed_other_patient(
        app, SURESH, "Suresh Reddy", "te", SURESH_MEDS, 1954,
        notes=[(1, "Sugar after lunch 168. Ate sweets at a function.", False),
               (3, "Tingling in both feet at night.", False),
               (6, "Walked 30 minutes every morning this week.", False)],
        readings=[(b, "07:00", "sugar", v, None, "fasting") for b, v in ((6, 132), (4, 128), (2, 136), (0, 130))]
                 + [(b, "08:00", "bp", s_, d_, None) for b, s_, d_ in ((5, 138, 88), (3, 136, 86), (1, 134, 86))],
        visit=(5, 11, 30), visit_note="Feet tingle at night. Sugar high after functions.",
    )
    seed_other_patient(
        app, LAKSHMI, "Lakshmi Iyer", "en", LAKSHMI_MEDS, 1961,
        notes=[(4, "Feeling tired in the afternoons for two weeks.", False)],
        readings=[(3, "08:00", "weight", 58.2, None, None), (3, "08:00", "pulse", 68, None, None)],
        visit=(5, 12, 15), approve=False, visit_note="Tired every afternoon for two weeks. Is it my thyroid?",
    )
    sunita = seed_other_patient(
        app, SUNITA, "Sunita Sharma", "hi", SUNITA_MEDS, 1963,
        notes=[(2, "सुबह हल्का सिरदर्द था, पानी पीने के बाद ठीक हुआ।", False),
               (4, "बीपी 130/84, शाम को नापा।", True)],
        readings=[(b, "08:00", "bp", s_, d_, None) for b, s_, d_ in ((3, 128, 82), (1, 126, 80), (0, 124, 80))],
    )
    if sunita:
        sunita.post("/v2/help/contacts", codes=(200, 201),
                    json={"name": "Anil (पति)", "phone": "+91 90000 00002", "auto_contact": True})

    seed_other_patient(
        app, RAMESH, "Ramesh Gupta", "hi", RAMESH_MEDS, 1952,
        notes=[(1, "खाने के बाद शुगर 224 आई। पैरों में जलन रहती है।", False),
               (3, "सुबह खाली पेट शुगर 148, बीपी 142/90", False),
               (5, "रात को दो बार पेशाब के लिए उठना पड़ा।", False)],
        readings=[(b, "07:00", "sugar", v, None, "fasting") for b, v in ((6, 152), (4, 146), (2, 150), (0, 144))]
                 + [(b, "13:30", "sugar", v, None, "after_food") for b, v in ((5, 210), (1, 224))]
                 + [(b, "08:00", "bp", s_, d_, None) for b, s_, d_ in ((5, 144, 92), (3, 142, 90), (1, 140, 88))]
                 + [(2, "07:15", "weight", 78.4, None, None)],
    )
    seed_other_patient(
        app, FATIMA, "Fatima Sheikh", "en", FATIMA_MEDS, 1966,
        notes=[(1, "Right knee swollen again after climbing stairs. Pain 6/10 by evening.", False),
               (4, "Knee pain eased with a hot compress. Took Paracetamol at night.", False),
               (6, "Walked 20 minutes in the park, mild knee stiffness in the morning.", False)],
        readings=[(b, "08:30", "bp", s_, d_, None) for b, s_, d_ in ((5, 124, 80), (2, 122, 78))]
                 + [(3, "08:00", "weight", 71.2, None, None), (0, "08:00", "pulse", 74, None, None)],
    )
    seed_other_patient(
        app, VENKAT, "Venkat Rao", "te", VENKAT_MEDS, 1946,
        notes=[(1, "రాత్రి నిద్ర సరిగా పట్టలేదు, మందులు వేసుకున్నాను.", False),
               (3, "ఉదయం నడిచేటప్పుడు కొంచెం తల తిరిగింది. బీపీ 150/88", False)],
        readings=[(b, "08:00", "bp", s_, d_, None) for b, s_, d_ in ((6, 152, 90), (4, 148, 88), (3, 150, 88), (1, 146, 86))]
                 + [(b, "08:00", "pulse", v, None, None) for b, v in ((4, 70), (1, 72))],
    )

    # Requests on the newer doctors' calendars: some waiting, some approved.
    # (patient email, name, doctor, (days ahead, hh, mm), note for the doctor, approve)
    for p_email, p_name, doc, when, note, ok in (
        (FATIMA, "Fatima Sheikh", "kavita", (1, 14, 0),
         "Right knee swells after stairs for a week. Pain 6/10 by evening.", False),
        (KAMALA, "Kamala Devi", "kavita", (2, 10, 30), "Knee pain after evening walks. Should I change shoes?", False),
        (RAMESH, "Ramesh Gupta", "farhan", (2, 14, 0), "खाने के बाद शुगर 224 तक जा रही है, दवा बदलनी है क्या?", False),
        (SURESH, "Suresh Reddy", "farhan", (3, 11, 0), "Sugar after lunch 168. Feet tingle at night.", True),
        (SUNITA, "Sunita Sharma", "farhan", (4, 15, 30), "थायरॉइड की रिपोर्ट दिखानी है।", False),
        (VENKAT, "Venkat Rao", "neha", (1, 10, 0), "నాన్నగారికి మతిమరుపు ఎక్కువైంది. రాత్రి నిద్ర పట్టడం లేదు.", True),
        (LAKSHMI, "Lakshmi Iyer", "neha", (3, 14, 30), None, False),
        (VENKAT, "Venkat Rao", "kavita", (4, 11, 30), "Back pain when standing long.", False),
    ):
        request_visit(app, None, p_email, p_name, doc, when, note, approve=ok)

    for email, name in ((RAVI, "Ravi Kumar"), (PRIYA, "Priya Kumar")):
        Client(app, email, name)
    print("family: ready")
    from .db import close_pools

    close_pools()


if __name__ == "__main__":
    main()
