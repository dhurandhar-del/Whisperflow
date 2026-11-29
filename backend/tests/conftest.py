"""Test harness: a dedicated database (medimantra_test), the offline model
provider, the hash embedder, and Redis db 1. Every test signs in fictional
users through the identity emulator and talks to the real API and the real
PostgreSQL roles and policies."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

BASE = "postgresql://{u}:{p}@localhost:55442/medimantra_test"
os.environ.update({
    "MM_ENV": "test",
    "MM_OWNER_DATABASE_URL": BASE.format(u="mm_owner", p="mm_owner_dev"),
    "MM_API_DATABASE_URL": BASE.format(u="mm_api", p="mm_api_dev"),
    "MM_WORKER_DATABASE_URL": BASE.format(u="mm_worker", p="mm_worker_dev"),
    "MM_RETRIEVAL_DATABASE_URL": BASE.format(u="mm_retrieval", p="mm_retrieval_dev"),
    "MM_REDIS_URL": "redis://localhost:56379/1",
    "MM_MODEL_PROVIDER": "fake",
    "MM_EMBEDDING_PROVIDER": "hash",
    "MM_PUBLIC_ORIGIN": "http://testserver",
    "MM_HELP_CANCEL_SECONDS": "10",
    "MM_VOICE_TURNS_PER_MINUTE": "1000",
    "MM_SIGN_INS_PER_MINUTE": "100000",
})

ORIGIN = "http://testserver"


def _create_db():
    with psycopg.connect("postgresql://mm_owner:mm_owner_dev@localhost:55442/medimantra", autocommit=True) as c:
        if not c.execute("select 1 from pg_database where datname = 'medimantra_test'").fetchone():
            c.execute("create database medimantra_test")
    with psycopg.connect(os.environ["MM_OWNER_DATABASE_URL"], autocommit=True) as c:
        c.execute("create extension if not exists age")
        c.execute("create extension if not exists vector")


@pytest.fixture(scope="session", autouse=True)
def database():
    _create_db()
    from medimantra.migrate import apply
    from medimantra.ratelimit import client
    from medimantra.retrieval.publish import publish

    apply(verbose=False)
    publish(verbose=False)
    with psycopg.connect(os.environ["MM_OWNER_DATABASE_URL"], autocommit=True) as c:
        c.execute("delete from outbox")
        # Bookings from earlier runs would otherwise use up the seeded slots.
        c.execute("delete from packet_items")
        c.execute("delete from visit_packets")
        c.execute("delete from appointments")
    client().flushdb()
    yield
    from medimantra.db import close_pools

    close_pools()


@pytest.fixture(scope="session")
def app():
    from medimantra.main import app as fastapi_app

    return fastapi_app


@pytest.fixture
def owner():
    with psycopg.connect(os.environ["MM_OWNER_DATABASE_URL"], autocommit=True,
                         row_factory=psycopg.rows.dict_row) as c:
        yield c


def noon_tz() -> str:
    """A fixed-offset zone where it is now close to 12:00, so tests never
    cross local midnight. Etc/GMT signs are inverted by convention."""
    utc_h = datetime.now(UTC).hour
    off = 12 - utc_h
    if off > 12:
        off -= 24
    if off < -11:
        off += 24
    off = max(-12, min(14, off))
    return "Etc/GMT" + ("+" if off <= 0 else "-") + str(abs(off)) if off != 0 else "Etc/GMT"


def local_hhmm(tz: str, minutes_from_now: int) -> str:
    from zoneinfo import ZoneInfo

    t = datetime.now(ZoneInfo(tz)) + timedelta(minutes=minutes_from_now)
    return t.strftime("%H:%M")


class User:
    def __init__(self, app, name="Test", kind="patient", locale="en", tz=None, email=None):
        from fastapi.testclient import TestClient

        self.c = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
        self.email = email or f"{name.lower()}-{uuid.uuid4().hex[:8]}@example.com"
        tok = self.c.post("/dev-idp/token", json={"email": self.email, "name": name}).json()["id_token"]
        assert self.c.post("/v2/session", json={"id_token": tok}).status_code == 200
        self.tz = tz or noon_tz()
        self.profile = None
        if kind == "patient":
            r = self.c.post("/v2/me/patient-profile", json={"display_name": name, "locale": locale, "time_zone": self.tz})
            assert r.status_code == 201, r.text
            self.profile = r.json()["profile"]

    def key(self) -> dict:
        return {"Idempotency-Key": uuid.uuid4().hex}

    def get(self, *a, **k):
        return self.c.get(*a, **k)

    def post(self, *a, **k):
        return self.c.post(*a, **k)

    def patch(self, *a, **k):
        return self.c.patch(*a, **k)

    def delete(self, *a, **k):
        return self.c.delete(*a, **k)

    def publish(self, items: list[dict], keep: list[str] | None = None) -> dict:
        d = self.post("/v2/prescriptions/drafts/manual", json={"items": items}).json()["draft"]
        r = self.post(f"/v2/prescriptions/{d['id']}/publish", headers=self.key(),
                      json={"draft_revision": d["revision"], "items": items, "keep_item_ids": keep or []})
        assert r.status_code == 200, r.text
        return r.json()

    def today(self, patient_id=None):
        r = self.get("/v2/today", params={"patient_id": patient_id} if patient_id else None)
        return r


@pytest.fixture
def make_user(app):
    def _make(**kw):
        return User(app, **kw)

    return _make


@pytest.fixture
def run_jobs():
    from medimantra.workers.runner import drain

    return lambda kinds=None, limit=2000: drain(kinds, limit)
