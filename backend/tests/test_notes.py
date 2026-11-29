"""Persistent health notes."""


def test_note_crud_with_revisions(make_user):
    u = make_user(name="Crud")
    n = u.post("/v2/notes", headers=u.key(), json={"observed_on": "2026-02-01", "body": "Headache in the evening"}).json()["note"]
    assert n["revision"] == 1
    r = u.patch(f"/v2/notes/{n['id']}", json={"expected_revision": 1, "body": "Headache after lunch"})
    assert r.json()["note"]["revision"] == 2
    assert u.patch(f"/v2/notes/{n['id']}", json={"expected_revision": 1, "body": "x"}).status_code == 409
    assert u.get("/v2/notes", params={"q": "lunch"}).json()["notes"][0]["id"] == n["id"]
    assert u.get("/v2/notes", params={"on": "2026-02-01"}).json()["notes"][0]["id"] == n["id"]
    assert u.delete(f"/v2/notes/{n['id']}", params={"expected_revision": 2}).status_code == 200
    assert u.get("/v2/notes").json()["notes"] == []


def test_future_date_rejected(make_user):
    u = make_user(name="Future")
    r = u.post("/v2/notes", headers=u.key(), json={"observed_on": "2099-01-01", "body": "x"})
    assert r.json()["error"]["code"] == "date_in_future"


def test_relative_dates():
    from datetime import date

    from medimantra.memory.dates import resolve

    wed = date(2026, 11, 25)
    assert resolve("on Monday I felt dizzy", wed) == (date(2026, 11, 23), "weekday")
    assert resolve("सोमवार को चक्कर", wed) == (date(2026, 11, 23), "weekday")
    assert resolve("నిన్న తల నొప్పి", wed) == (date(2026, 11, 24), "relative")
    assert resolve("kal raat dard tha", wed) == (date(2026, 11, 24), "relative")
    assert resolve("on 12/11 sugar was high", wed) == (date(2026, 11, 12), "explicit")
    assert resolve("my knee hurts", wed) == (wed, "default")
