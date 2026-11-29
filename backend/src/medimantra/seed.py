"""Reference data for development and the simulated pilot: fictional,
simulated clinicians and their open slots. No patient data is seeded."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .config import settings

CLINICIANS = [
    ("Dr. Asha Rao (simulated)", "General physician", "asha.rao@clinic.example.com"),
    ("Dr. Vikram Sethi (simulated)", "Cardiology", "vikram.sethi@clinic.example.com"),
]


def seed_reference_data(conn, days: int = 10) -> None:
    issuer = settings().idp_issuer
    tz = ZoneInfo("Asia/Kolkata")
    from .identity.emulator import subject_for

    for name, specialty, email in CLINICIANS:
        subject = subject_for(email)
        # Earlier seeds used fixed subjects; move them to the emulator's.
        conn.execute("update accounts set subject = %s, email = %s where issuer = %s and display_name = %s and kind = 'clinician'"
                     " and subject <> %s", (subject, email, issuer, name, subject))
        acct = conn.execute(
            "insert into accounts (issuer, subject, email, display_name, kind) values (%s,%s,%s,%s,'clinician')"
            " on conflict (issuer, subject) do update set kind = 'clinician' returning id",
            (issuer, subject, email, name),
        ).fetchone()["id"]
        prov = conn.execute("select id from providers where account_id = %s", (acct,)).fetchone()
        if not prov:
            prov = conn.execute(
                "insert into providers (display_name, specialty, account_id, verified, simulated)"
                " values (%s,%s,%s,true,true) returning id",
                (name, specialty, acct),
            ).fetchone()
        today = datetime.now(tz).date()
        for d in range(days):
            day = today + timedelta(days=d)
            for hour in (10, 11, 12, 15, 16, 17):
                start = datetime.combine(day, time(hour, 0), tz)
                conn.execute(
                    "insert into visit_slots (provider_id, starts_at, ends_at) values (%s,%s,%s)"
                    " on conflict do nothing",
                    (prov["id"], start, start + timedelta(minutes=20)),
                )
