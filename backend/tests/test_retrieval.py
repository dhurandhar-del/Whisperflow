"""Graph RAG: vector candidates, one AGE hop, verification, fallbacks."""

from medimantra.retrieval.sanitize import to_public_query
from medimantra.retrieval.search import guide_answer, search


def test_sanitized_query_drops_personal_detail():
    q = to_public_query("How do I share my note about Telma 40 and my BP 150 with my son Ravi?")
    assert q == "how to share family note"
    assert to_public_query("Ravi 9876543210") is None


def test_vector_and_graph_lanes():
    r = search("how can I share a note with my family", "en")
    assert r["lanes"]["vector"] and r["lanes"]["graph"]
    ids = [s["guide_id"] for s in r["sources"]]
    assert ids[0] == "article-share-note" and len(ids) <= 3
    assert r["action"]["app_path"] == "/notes"
    assert all(s["version_no"] >= 1 for s in r["sources"])


def test_localized_sources():
    r = search("नोट परिवार के साथ साझा कैसे करें", "hi")
    assert r["sources"][0]["guide_id"] == "article-share-note"
    assert "साझा" in r["sources"][0]["title"]


def test_keyword_fallback():
    r = search("how to book a doctor appointment", "en", force_keyword=True)
    assert r["lanes"]["keyword"] and not r["lanes"]["vector"]
    assert r["sources"][0]["guide_id"] == "article-book-visit"


def test_canonical_edge_fallback_when_graph_unavailable():
    r = search("how to stop sharing with family", "en", force_edge_fallback=True)
    assert r["lanes"]["edges"] and not r["lanes"]["graph"]
    assert "article-revoke" in [s["guide_id"] for s in r["sources"]]


def test_no_source_suppresses_guidance():
    a = guide_answer("tell me a joke", "en")
    assert a["sources"] == [] and "don’t have a guide" in a["display_text"]


def test_voice_guide_turn(make_user):
    u = make_user(name="Guide", locale="te")
    r = u.post("/v2/voice/turns", json={"text": "కుటుంబాన్ని ఎలా ఆహ్వానించాలి?"}).json()
    assert r["intent"] == "guide" and r["sources"][0]["guide_id"] == "article-invite-family"
    assert r["navigate"] == "/family"


def test_failed_publication_keeps_previous_version(monkeypatch, owner):
    import pytest

    from medimantra.retrieval import publish as pub

    before = owner.execute("select version_id from guide_pointer").fetchone()["version_id"]
    data = pub.json.loads(pub.SOURCE.read_text())
    data["sample_queries"].append(["how to share note family", "action-open-doctor"])
    real = pub.json.loads
    monkeypatch.setattr(pub.json, "loads", lambda s: data if s == pub.SOURCE.read_text() else real(s))
    with pytest.raises(AssertionError):
        pub.publish(force=True, verbose=False)
    assert owner.execute("select version_id from guide_pointer").fetchone()["version_id"] == before
    assert search("how to share note with family", "en")["sources"]
