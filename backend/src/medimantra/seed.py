"""Reference data for development and the simulated pilot: fictional,
simulated clinicians and their open slots. No patient data is seeded."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .config import settings

HOURLY = [(10, 0), (11, 0), (12, 0), (15, 0), (16, 0), (17, 0)]
CLINICIANS = [
    # (name, specialty, email, slot start times each day)
    ("Dr. Meera Rao", "General physician", "meera.rao@clinic.example.com",
     [(10, 0), (10, 30), (11, 0), (11, 30), (12, 15), (15, 0), (16, 0), (17, 0)]),
    ("Dr. Asha Rao", "General physician", "asha.rao@clinic.example.com", HOURLY),
    ("Dr. Vikram Sethi", "Cardiology", "vikram.sethi@clinic.example.com", HOURLY),
]


def seed_reference_data(conn, days: int = 10) -> None:
    issuer = settings().idp_issuer
    tz = ZoneInfo("Asia/Kolkata")
    from .identity.emulator import subject_for

    for name, specialty, email, times in CLINICIANS:
        subject = subject_for(email)
        # One account per clinician email: if the issuer or subject changed
        # (e.g. a new public origin), move the existing account instead of
        # creating a second clinician with a second set of slots.
        conn.execute(
            "update accounts set issuer = %s, subject = %s, display_name = %s"
            " where id = (select id from accounts where email = %s and kind = 'clinician' order by created_at limit 1)"
            " and not exists (select 1 from accounts x where x.issuer = %s and x.subject = %s)",
            (issuer, subject, name, email, issuer, subject),
        )
        acct = conn.execute(
            "insert into accounts (issuer, subject, email, display_name, kind) values (%s,%s,%s,%s,'clinician')"
            " on conflict (issuer, subject) do update set kind = 'clinician', display_name = excluded.display_name returning id",
            (issuer, subject, email, name),
        ).fetchone()["id"]
        prov = conn.execute("update providers set display_name = %s where account_id = %s returning id",
                            (name, acct)).fetchone()
        if not prov:
            prov = conn.execute(
                "insert into providers (display_name, specialty, account_id, verified, simulated)"
                " values (%s,%s,%s,true,true) returning id",
                (name, specialty, acct),
            ).fetchone()
        today = datetime.now(tz).date()
        for d in range(days):
            day = today + timedelta(days=d)
            for hour, minute in times:
                start = datetime.combine(day, time(hour, minute), tz)
                conn.execute(
                    "insert into visit_slots (provider_id, starts_at, ends_at) values (%s,%s,%s)"
                    " on conflict do nothing",
                    (prov["id"], start, start + timedelta(minutes=20)),
                )
