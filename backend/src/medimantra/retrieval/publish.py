"""Guide indexing pipeline: version, embed, project into AGE, verify,
then switch the publication pointer. A failure keeps the last published
version. Run: python -m medimantra.retrieval.publish"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

from ..db import owner_connect
from ..providers.models import embedder

SOURCE = Path(__file__).with_name("guides.json")
ID_RE = re.compile(r"^[a-z0-9-]{3,60}$")
RELS = {"EXPLAINS", "RELATED_TO", "NEXT_STEP"}
KINDS = {"HelpTopic", "GuideArticle", "AppAction"}


def _cypher(conn, query: str) -> list:
    conn.execute("load 'age'")
    conn.execute('set search_path = ag_catalog, "$user", public')
    rows = conn.execute(f"select * from cypher('guide_graph', $$ {query} $$) as (v agtype)").fetchall()
    conn.execute("set search_path = public")
    return rows


def _validate(data: dict) -> None:
    ids = set()
    for n in data["nodes"]:
        assert ID_RE.match(n["guide_id"]), n["guide_id"]
        assert n["kind"] in KINDS
        assert "en" in n["title"] and "en" in n["body"]
        ids.add(n["guide_id"])
    for s, r, d in data["edges"]:
        assert s in ids and d in ids and r in RELS, (s, r, d)


def publish(force: bool = False, verbose: bool = True) -> dict:
    data = json.loads(SOURCE.read_text())
    _validate(data)
    model, dim, provider = embedder()
    content_hash = hashlib.sha256((SOURCE.read_text() + model).encode()).hexdigest()
    with owner_connect() as conn:
        cur_ptr = conn.execute(
            "select v.* from guide_pointer p join guide_versions v on v.id = p.version_id"
        ).fetchone()
        if cur_ptr and cur_ptr["content_hash"] == content_hash and not force:
            if verbose:
                print(f"guide version {cur_ptr['version_no']} already current")
            return {"version_no": cur_ptr["version_no"], "changed": False}
        version_no = conn.execute("select coalesce(max(version_no), 0) + 1 as n from guide_versions").fetchone()["n"]
        vid = conn.execute(
            "insert into guide_versions (version_no, embedding_model, embedding_dim, content_hash)"
            " values (%s,%s,%s,%s) returning id",
            (version_no, model, dim, content_hash),
        ).fetchone()["id"]
        try:
            texts = [f"{n['title']['en']}. {n['body']['en']}" for n in data["nodes"]]
            vectors = provider.embed(texts)
            assert len(vectors) == len(texts) and all(len(v) == dim for v in vectors), "embedding shape"
            with conn.transaction():
                for n, vec in zip(data["nodes"], vectors, strict=True):
                    for loc in ("en", "hi", "te"):
                        title = n["title"].get(loc) or n["title"]["en"]
                        body = n["body"].get(loc) or n["body"]["en"]
                        conn.execute(
                            "insert into guide_chunks (version_id, guide_id, node_kind, locale, title, body, app_path,"
                            " content_hash, embedding) values (%s,%s,%s,%s,%s,%s,%s,%s,%s::vector)",
                            (vid, n["guide_id"], n["kind"], loc, title, body, n.get("app_path"),
                             hashlib.sha256((title + body).encode()).hexdigest(), str(vec)),
                        )
                for s, r, d in data["edges"]:
                    conn.execute("insert into guide_edges (version_id, src_guide_id, rel, dst_guide_id) values (%s,%s,%s,%s)",
                                 (vid, s, r, d))
            # Project into AGE. IDs are validated against ID_RE, so literals are safe.
            for n in data["nodes"]:
                _cypher(conn, f"CREATE (:{n['kind']} {{guide_id: '{n['guide_id']}', version_no: {version_no}}})")
            for s, r, d in data["edges"]:
                _cypher(conn, f"MATCH (a {{guide_id: '{s}', version_no: {version_no}}}), (b {{guide_id: '{d}', version_no: {version_no}}})"
                              f" CREATE (a)-[:{r} {{version_no: {version_no}}}]->(b)")
            conn.execute("grant usage on schema guide_graph to mm_retrieval")
            conn.execute("grant select on all tables in schema guide_graph to mm_retrieval")
            # Verify both projections against the canonical rows.
            n_nodes = len(_cypher(conn, f"MATCH (n {{version_no: {version_no}}}) RETURN n"))
            n_edges = len(_cypher(conn, f"MATCH ()-[r {{version_no: {version_no}}}]->() RETURN r"))
            n_chunks = conn.execute("select count(*) as c from guide_chunks where version_id = %s", (vid,)).fetchone()["c"]
            assert n_nodes == len(data["nodes"]), f"graph nodes {n_nodes} != {len(data['nodes'])}"
            assert n_edges == len(data["edges"]), f"graph edges {n_edges} != {len(data['edges'])}"
            assert n_chunks == 3 * len(data["nodes"]), "chunk count"
            from .search import vector_candidates_with

            for q, expected in data["sample_queries"]:
                qv = provider.embed([q])[0]
                top = vector_candidates_with(conn, vid, qv, 3)
                assert expected in [t["guide_id"] for t in top], f"sample query {q!r} missed {expected}: {top}"
            with conn.transaction():
                conn.execute("update guide_versions set status = 'retired' where status = 'published'")
                conn.execute("update guide_versions set status = 'published', published_at = now() where id = %s", (vid,))
                conn.execute(
                    "insert into guide_pointer (singleton, version_id) values (true, %s)"
                    " on conflict (singleton) do update set version_id = excluded.version_id, switched_at = now()",
                    (vid,),
                )
            # Keep the previous version's graph for rollback; prune older ones.
            _cypher(conn, f"MATCH (n) WHERE n.version_no < {version_no - 1} DETACH DELETE n")
        except Exception as e:
            conn.execute("update guide_versions set status = 'failed' where id = %s", (vid,))
            _cypher(conn, f"MATCH (n {{version_no: {version_no}}}) DETACH DELETE n")
            if verbose:
                print(f"guide publication failed, kept the previous version: {e}", file=sys.stderr)
            raise
    if verbose:
        print(f"published guide version {version_no} ({model}, dim {dim})")
    return {"version_no": version_no, "changed": True}


if __name__ == "__main__":
    publish(force="--force" in sys.argv)
