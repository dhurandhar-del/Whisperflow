"""Identity, origin checks, cross-account denial, family invitations,
revocation, and the database roles themselves."""

import psycopg
import pytest
from conftest import ORIGIN, local_hhmm


def test_unauthenticated_and_forged_session(app):
    from fastapi.testclient import TestClient

    c = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    assert c.get("/v2/me").status_code == 401
    c.cookies.set("mm_sid", "forged-token-value")
    r = c.get("/v2/today")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthenticated"
    assert r.headers["cache-control"] == "no-store"


def test_invalid_id_token_rejected(app):
    from fastapi.testclient import TestClient

    from medimantra.identity import emulator

    c = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    wrong_aud = emulator.issue("s1", "x@example.com", "X", audience="someone-else")
    assert c.post("/v2/session", json={"id_token": wrong_aud}).json()["error"]["code"] == "invalid_token"
    expired = emulator.issue("s1", "x@example.com", "X", ttl=-120)
    assert c.post("/v2/session", json={"id_token": expired}).status_code == 401


def test_cross_origin_mutation_blocked(make_user):
    u = make_user(name="Origin")
    r = u.c.patch("/v2/me/preferences", json={"text_size": "xlarge"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "bad_origin"
    r = u.c.patch("/v2/me/preferences", json={"text_size": "xlarge"}, headers={"Origin": "", "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_sign_out_revokes_session(make_user):
    u = make_user(name="Leaver")
    assert u.get("/v2/me").status_code == 200
    raw = u.c.cookies.get("mm_sid")
    u.delete("/v2/session")
    u.c.cookies.set("mm_sid", raw)
    assert u.get("/v2/me").status_code == 401


def test_cross_patient_denial(make_user):
    a = make_user(name="Asha")
    b = make_user(name="Bala")
    a.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(a.tz, -5)]}])
    note = a.post("/v2/notes", headers=a.key(), json={"observed_on": "2026-01-05", "body": "Private"}).json()["note"]
    pid = a.profile["id"]
    for path in ("/v2/today", "/v2/schedule", "/v2/notes"):
        r = b.get(path, params={"patient_id": pid})
        assert r.status_code == 404, path
    assert b.get("/v2/doses", params={"patient_id": pid, "from": "2026-01-01", "to": "2026-01-10"}).status_code == 404
    occ = a.today().json()["items"][0]
    r = b.post(f"/v2/doses/{occ['id']}/events", headers=b.key(), json={"kind": "taken", "expected_revision": occ["revision"]})
    assert r.status_code == 404
    r = b.patch(f"/v2/notes/{note['id']}", json={"expected_revision": 1, "body": "x"})
    assert r.status_code == 404


def test_database_policies_with_runtime_role(make_user, owner):
    """Direct SQL as mm_api: no actor sees nothing; another actor sees nothing."""
    import os

    a = make_user(name="Dbcheck")
    a.publish([{"medicine_name": "Ecosprin", "times": [local_hhmm(a.tz, 60)]}])
    a.post("/v2/notes", headers=a.key(), json={"observed_on": "2026-01-05", "body": "secret"})
    b = make_user(name="Other")
    acct_b = b.get("/v2/me").json()["account"]["id"]
    roles = owner.execute("select rolname, rolsuper, rolbypassrls from pg_roles where rolname like 'mm\\_%'").fetchall()
    assert all(not r["rolsuper"] and not r["rolbypassrls"] for r in roles if r["rolname"] != "mm_owner")
    owners = owner.execute("select distinct tableowner from pg_tables where schemaname = 'public'").fetchall()
    assert {o["tableowner"] for o in owners} == {"mm_owner"}
    with psycopg.connect(os.environ["MM_API_DATABASE_URL"]) as c:
        for table in ("patient_profiles", "health_notes", "dose_occurrences", "schedule_items", "grants"):
            assert c.execute(f"select count(*) from {table}").fetchone()[0] == 0, table
        c.execute("select set_config('mm.actor', %s, false)", (acct_b,))
        assert c.execute("select count(*) from health_notes").fetchone()[0] == 0
        assert c.execute("select count(*) from patient_profiles").fetchone()[0] == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("select * from sessions")


def test_retrieval_role_cannot_read_patient_data():
    import os

    with psycopg.connect(os.environ["MM_RETRIEVAL_DATABASE_URL"]) as c:
        assert c.execute("select count(*) from guide_chunks").fetchone()[0] > 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("select * from health_notes")


def test_family_invitation_lifecycle(make_user, owner):
    patient = make_user(name="Kamala")
    son = make_user(name="Ravi", kind="family")
    stranger = make_user(name="Stranger", kind="family")
    patient.publish([{"medicine_name": "Telma 40", "times": [local_hhmm(patient.tz, -5)]}])
    shared = patient.post("/v2/notes", headers=patient.key(),
                          json={"observed_on": "2026-01-05", "body": "BP 130/85", "shared_with_family": True}).json()["note"]
    patient.post("/v2/notes", headers=patient.key(), json={"observed_on": "2026-01-06", "body": "Private note"})

    r = patient.post("/v2/family/invites", json={"email": son.email, "relationship": "son", "scopes": ["doses"]})
    assert r.status_code == 201
    token = r.json()["accept_url"].rsplit("/", 1)[1]
    # Recipient-bound.
    r = stranger.post("/v2/family/invites/accept", json={"token": token})
    assert r.status_code == 403 and r.json()["error"]["code"] == "invite_wrong_recipient"
    r = son.post("/v2/family/invites/accept", json={"token": token})
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    # Single use: a second account cannot reuse it.
    r = stranger.post("/v2/family/invites/accept", json={"token": token})
    assert r.status_code == 409 and r.json()["error"]["code"] == "invite_used"

    me = son.get("/v2/me").json()
    assert me["role"] == "family" and me["shared_with_me"][0]["display_name"] == "Kamala"
    pid = patient.profile["id"]
    t = son.today(pid)
    assert t.status_code == 200 and not t.json()["is_owner"] and len(t.json()["items"]) == 1
    # Read-only: family cannot record a dose.
    occ = t.json()["items"][0]
    r = son.post(f"/v2/doses/{occ['id']}/events", headers=son.key(), json={"kind": "taken", "expected_revision": occ["revision"]})
    assert r.status_code in (403, 404)
    # No notes scope yet.
    assert son.get("/v2/notes", params={"patient_id": pid}).status_code == 404

    # Upgrade scopes with a fresh invitation; only shared notes appear.
    r = patient.post("/v2/family/invites", json={"email": son.email, "scopes": ["doses", "notes"]})
    son.post("/v2/family/invites/accept", json={"token": r.json()["accept_url"].rsplit("/", 1)[1]})
    notes = son.get("/v2/notes", params={"patient_id": pid}).json()["notes"]
    assert [n["id"] for n in notes] == [shared["id"]]
    # Unsharing the note hides it immediately.
    patient.patch(f"/v2/notes/{shared['id']}", json={"expected_revision": 1, "shared_with_family": False})
    assert son.get("/v2/notes", params={"patient_id": pid}).json()["notes"] == []

    # Revocation blocks future reads.
    grants = patient.get("/v2/family/sharing").json()["grants"]
    assert len(grants) == 1 and grants[0]["grantee"] == "Ravi"
    assert patient.delete(f"/v2/family/grants/{grants[0]['id']}").status_code == 200
    assert son.today(pid).status_code == 404
    assert son.get("/v2/me").json()["role"] == "new"


def test_expired_and_revoked_invites(make_user, owner):
    patient = make_user(name="Expiry")
    fam = make_user(name="Fam", kind="family")
    r = patient.post("/v2/family/invites", json={"email": fam.email, "scopes": ["doses"]})
    token = r.json()["accept_url"].rsplit("/", 1)[1]
    owner.execute("update invite_tokens set expires_at = now() - interval '1 minute' where id = %s", (r.json()["invite"]["id"],))
    r2 = fam.post("/v2/family/invites/accept", json={"token": token})
    assert r2.status_code == 410 and r2.json()["error"]["code"] == "invite_expired"
    r = patient.post("/v2/family/invites", json={"email": fam.email, "scopes": ["doses"]})
    patient.delete(f"/v2/family/invites/{r.json()['invite']['id']}")
    r3 = fam.post("/v2/family/invites/accept", json={"token": r.json()["accept_url"].rsplit("/", 1)[1]})
    assert r3.json()["error"]["code"] == "invite_revoked"


def test_pooled_connections_do_not_leak_actor(make_user):
    users = [make_user(name=f"Pool{i}") for i in range(3)]
    for _ in range(5):
        for u in users:
            me = u.get("/v2/me").json()
            assert me["profile"]["display_name"] == u.profile["display_name"]


def test_sign_in_rate_limited(app, monkeypatch):
    from fastapi.testclient import TestClient

    from medimantra.config import settings
    from medimantra.identity import emulator
    from medimantra.ratelimit import client

    client().delete("rl:session:testclient")
    monkeypatch.setattr(settings(), "sign_ins_per_minute", 3)
    c = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    codes = [c.post("/v2/session", json={"id_token": emulator.issue("rl", "rl@example.com", "R")}).status_code for _ in range(5)]
    client().delete("rl:session:testclient")
    assert codes[:3] == [200, 200, 200] and codes[3] == 429


def test_api_cannot_enqueue_for_other_patients(make_user):
    import os

    a = make_user(name="Enq")
    b = make_user(name="Victim")
    acct = a.get("/v2/me").json()["account"]["id"]
    with psycopg.connect(os.environ["MM_API_DATABASE_URL"]) as c:
        c.execute("select set_config('mm.actor', %s, false)", (acct,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("select mm.enqueue('help_dispatch', 'x-' || gen_random_uuid(), %s, '{}'::jsonb, 0)", (b.profile["id"],))
