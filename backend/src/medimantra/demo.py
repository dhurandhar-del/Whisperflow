"""Seed fictional demo accounts for hackathon judges and walkthroughs.

    python -m medimantra.demo            # create if missing (idempotent)
    python -m medimantra.demo --reset    # delete the demo patients first

Every account is fictional and signs in through the identity emulator, so
this only runs when the emulator is enabled. Data is created through the
real API (policies, request keys, audit) in-process. The one exception is
six days of past dose history, which the API cannot create (doses can only
be confirmed around their due time), so it is written with the owner
connection using the same columns the API writes.

Accounts:
  kamala.demo@example.com      patient, English, full history, notes, visit
  sunita.demo@example.com      patient, Hindi
  ravi.demo@example.com        family: Kamala's son, read access to everything
  asha.rao@clinic.example.com  clinician (seeded by migrate)
"""

from __future__ import annotations

import random
import sys
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

from .config import settings

TZ = "Asia/Kolkata"
KAMALA = "kamala.demo@example.com"
SUNITA = "sunita.demo@example.com"
RAVI = "ravi.demo@example.com"

KAMALA_MEDS = [
    {"medicine_name": "Telma 40", "dose_text": "1 tablet", "times": ["08:00"], "instructions": "Before breakfast"},
    {"medicine_name": "Glycomet 500", "dose_text": "1 tablet", "times": ["08:30", "20:30"], "instructions": "After food"},
    {"medicine_name": "Ecosprin 75", "dose_text": "1 tablet", "times": ["13:30"], "instructions": "After lunch"},
    {"medicine_name": "Atorva 10", "dose_text": "1 tablet", "times": ["21:30"], "instructions": "At bedtime"},
]
SUNITA_MEDS = [
    {"medicine_name": "Thyronorm 50", "dose_text": "1 गोली", "times": ["07:00"], "instructions": "खाली पेट"},
    {"medicine_name": "Shelcal 500", "dose_text": "1 गोली", "times": ["14:00"], "instructions": "खाने के बाद"},
    {"medicine_name": "Amlong 5", "dose_text": "1 गोली", "times": ["21:00"], "instructions": "रात को"},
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

    def confirm_due(self, skip: set[str] = frozenset()) -> int:
        """Record today's confirmable doses (taken, or skipped for names in skip)."""
        n = 0
        for it in self.get("/v2/today")["items"]:
            if it.get("can_confirm") and it.get("state") == "pending":
                kind = "skipped" if it["medicine_name"] in skip else "taken"
                r = self.c.post(f"/v2/doses/{it['id']}/events", headers={"Idempotency-Key": uuid.uuid4().hex},
                                json={"kind": kind, "expected_revision": it["revision"]})
                n += r.status_code == 200
        return n


def backfill_history(email: str, days: int, miss_rate: float, seed: int) -> int:
    """Past dose history for the demo charts (see module docstring)."""
    rnd = random.Random(seed)
    tz = ZoneInfo(TZ)
    now = datetime.now(tz)
    today = now.date()
    cutoff = now - timedelta(minutes=settings().overdue_grace_minutes)
    written = 0
    with psycopg.connect(settings().owner_database_url, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute("select p.id from patient_profiles p join accounts a on a.id = p.account_id where a.email = %s", (email,))
        pid = cur.fetchone()["id"]
        cur.execute("select a.id from accounts a where a.email = %s", (email,))
        aid = cur.fetchone()["id"]
        cur.execute("select i.* from schedule_items i join schedule_versions v on v.id = i.schedule_version_id"
                    " where v.patient_id = %s and v.valid_to is null", (pid,))
        items = cur.fetchall()
        # Includes today's doses that were already past when the schedule was
        # published (the API only creates occurrences from now - grace).
        for back in range(days, -1, -1):
            d: date = today - timedelta(days=back)
            for it in items:
                for t in it["times"]:
                    hh, mm = map(int, t.split(":"))
                    due = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)
                    if due >= cutoff:
                        continue
                    roll = rnd.random()
                    state = "pending" if roll < miss_rate * 0.4 else ("skipped" if roll < miss_rate else "taken")
                    cur.execute(
                        "insert into dose_occurrences (patient_id, schedule_item_id, due_at, local_date, local_time,"
                        " label_name, label_dose, label_instructions, state, state_at, revision)"
                        " values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
                        " on conflict (schedule_item_id, due_at) do nothing returning id",
                        (pid, it["id"], due, d, t, it["medicine_name"], it["dose_text"], it["instructions"], state,
                         None if state == "pending" else due + timedelta(minutes=rnd.randint(2, 40)),
                         1 if state == "pending" else 2),
                    )
                    row = cur.fetchone()
                    if row and state != "pending":
                        cur.execute(
                            "insert into dose_events (occurrence_id, patient_id, kind, source, actor_account,"
                            " revision_after, created_at) values (%s,%s,%s,%s,%s,2,%s)",
                            (row["id"], pid, state, rnd.choice(["touch", "touch", "voice"]), aid,
                             due + timedelta(minutes=rnd.randint(2, 40))),
                        )
                    written += bool(row)
        conn.commit()
    return written


def reset() -> None:
    with psycopg.connect(settings().owner_database_url, autocommit=True) as conn:
        for email in (KAMALA, SUNITA, RAVI):
            conn.execute("delete from sessions where account_id in (select id from accounts where email = %s)", (email,))
        rows = conn.execute("select p.id from patient_profiles p join accounts a on a.id = p.account_id"
                            " where a.email = any(%s)", ([KAMALA, SUNITA],)).fetchall()
        ids = [r[0] for r in rows]
        if not ids:
            return
        # Child tables first; the schema has no cascades by design.
        for table, col in (
            ("packet_items", "packet_id in (select id from visit_packets where appointment_id in"
                             " (select id from appointments where patient_id = any(%s)))"),
            ("visit_packets", "appointment_id in (select id from appointments where patient_id = any(%s))"),
            ("delivery_receipts", None), ("notifications", "patient_id = any(%s)"),
            ("appointments", "patient_id = any(%s)"), ("help_attempts", "patient_id = any(%s)"),
            ("help_contacts", "patient_id = any(%s)"), ("dose_events", "patient_id = any(%s)"),
            ("dose_occurrences", "patient_id = any(%s)"),
            ("schedule_items", "schedule_version_id in (select id from schedule_versions where patient_id = any(%s))"),
            ("schedule_versions", "patient_id = any(%s)"),
            ("draft_images", "draft_id in (select id from prescription_drafts where patient_id = any(%s))"),
            ("prescription_drafts", "patient_id = any(%s)"), ("health_notes", "patient_id = any(%s)"),
            ("voice_proposals", "patient_id = any(%s)"), ("voice_turns", "patient_id = any(%s)"),
            ("grants", "patient_id = any(%s)"), ("invite_tokens", "patient_id = any(%s)"),
            ("outbox", "patient_id = any(%s)"), ("audit_events", "patient_id = any(%s)"),
            ("patient_profiles", "id = any(%s)"),
        ):
            if col is None:
                continue
            try:
                with conn.transaction():
                    conn.execute(f"delete from {table} where {col}", (ids,))  # noqa: S608 - fixed identifiers
            except psycopg.errors.UndefinedColumn:
                pass
    print("demo patients removed")


def main() -> None:
    s = settings()
    if not s.idp_emulator or s.env == "production":
        raise SystemExit("demo accounts need the identity emulator (MM_ENV != production)")
    if "--reset" in sys.argv:
        reset()

    from .main import app

    kamala = Client(app, KAMALA, "Kamala Devi")
    if kamala.ensure_profile("Kamala Devi", "en"):
        kamala.publish(KAMALA_MEDS)
        print("kamala: history rows", backfill_history(KAMALA, days=6, miss_rate=0.15, seed=7))
        print("kamala: doses recorded today", kamala.confirm_due())
        kamala.note(1, "Felt dizzy for a few minutes after the morning Telma. Sat down and it passed.")
        kamala.note(3, "BP at home 138/86 in the evening.", shared=True)
        kamala.note(5, "Sugar (fasting) 142. Had sweets at the wedding the night before.", shared=True)
        kamala.note(9, "Mild knee pain when climbing stairs.")
        kamala.post("/v2/help/contacts", codes=(200, 201),
                    json={"name": "Ravi (son)", "phone": "+91 90000 00001", "auto_contact": True})
        # Family access for Ravi.
        Client(app, RAVI, "Ravi Kumar")
        inv = kamala.post("/v2/family/invites", json={"email": RAVI, "relationship": "son",
                                                      "scopes": ["doses", "schedule", "notes"]})
        ravi = Client(app, RAVI, "Ravi Kumar")
        ravi.post("/v2/family/invites/accept", json={"token": inv["accept_url"].rsplit("/", 1)[1]})
        # A doctor visit with Dr. Asha Rao, carrying the dizziness note.
        dizzy = kamala.get("/v2/notes", params={"q": "dizzy"})["notes"][0]["id"]
        slots = kamala.get("/v2/visits/slots")["slots"]
        slot = next((x for x in slots if "Asha" in x["display_name"]), slots[0] if slots else None)
        if slot:
            pv = kamala.post("/v2/visits/preview", json={"note_ids": [dizzy], "include_schedule": True,
                                                         "include_doses": True})
            kamala.post("/v2/visits", key=True, codes=(200, 201, 202), json={
                "slot_id": slot["id"], "note_ids": [dizzy], "include_schedule": True, "include_doses": True,
                "preview_hash": pv["preview_hash"]})
        print("kamala: ready")
    else:
        print("kamala: exists, skipped")

    sunita = Client(app, SUNITA, "Sunita Sharma")
    if sunita.ensure_profile("Sunita Sharma", "hi"):
        sunita.publish(SUNITA_MEDS)
        print("sunita: history rows", backfill_history(SUNITA, days=6, miss_rate=0.1, seed=11))
        print("sunita: doses recorded today", sunita.confirm_due())
        sunita.note(2, "सुबह हल्का सिरदर्द था, पानी पीने के बाद ठीक हुआ।")
        sunita.note(4, "बीपी 130/84, शाम को नापा।", shared=True)
        sunita.post("/v2/help/contacts", codes=(200, 201),
                    json={"name": "Anil (पति)", "phone": "+91 90000 00002", "auto_contact": True})
        print("sunita: ready")
    else:
        print("sunita: exists, skipped")

    Client(app, RAVI, "Ravi Kumar")
    print("ravi: ready")
    from .db import close_pools

    close_pools()


if __name__ == "__main__":
    main()
