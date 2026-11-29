"""Guide retrieval: top-5 vector candidates, one AGE hop, rank, verify
against the published version, cite up to three sources. Keyword search
and canonical edge rows are the fallbacks. Patient data never enters."""

from __future__ import annotations

import logging
import re

from ..db import retrieval_tx
from ..providers.models import embedder
from ..voice import replies
from .sanitize import to_public_query

log = logging.getLogger("medimantra.retrieval")
ID_RE = re.compile(r"^[a-z0-9-]{3,60}$")
MIN_SCORE = 0.2


def vector_candidates_with(cur, version_id, qvec: list[float], k: int = 5) -> list[dict]:
    return cur.execute(
        "select guide_id, node_kind, 1 - (embedding <=> %s::vector) as score from guide_chunks"
        " where version_id = %s and locale = 'en' order by embedding <=> %s::vector limit %s",
        (str(qvec), version_id, str(qvec), k),
    ).fetchall()


def keyword_candidates(cur, version_id, query: str, k: int = 5) -> list[dict]:
    words = [w for w in re.findall(r"[a-z]+", query.lower()) if len(w) > 2 and w not in ("how",)]
    if not words:
        return []
    tsq = " | ".join(words)
    rows = cur.execute(
        "select guide_id, node_kind, ts_rank(search, to_tsquery('simple', %s)) as rank from guide_chunks"
        " where version_id = %s and locale = 'en' and search @@ to_tsquery('simple', %s)"
        " order by rank desc limit %s",
        (tsq, version_id, tsq, k),
    ).fetchall()
    top = max((r["rank"] for r in rows), default=1) or 1
    return [{"guide_id": r["guide_id"], "node_kind": r["node_kind"], "score": 0.3 + 0.6 * r["rank"] / top} for r in rows]


def graph_neighbors(cur, version_no: int, ids: list[str]) -> list[tuple[str, str, str]]:
    ids = [i for i in ids if ID_RE.match(i)]
    if not ids:
        return []
    id_list = ", ".join(f"'{i}'" for i in ids)
    cur.execute("savepoint graph")
    try:
        rows = cur.execute(
            "select * from ag_catalog.cypher('guide_graph', $$"
            f" MATCH (n)-[r]-(m) WHERE n.version_no = {int(version_no)} AND n.guide_id IN [{id_list}]"
            " RETURN n.guide_id, type(r), m.guide_id"
            " $$) as (src ag_catalog.agtype, rel ag_catalog.agtype, dst ag_catalog.agtype)"
        ).fetchall()
        cur.execute("release savepoint graph")
        return [(str(r["src"]).strip('"'), str(r["rel"]).strip('"'), str(r["dst"]).strip('"'))
                for r in rows]
    except Exception:
        cur.execute("rollback to savepoint graph")
        raise


def edge_rows(cur, version_id, ids: list[str]) -> list[tuple[str, str, str]]:
    rows = cur.execute(
        "select src_guide_id, rel, dst_guide_id from guide_edges where version_id = %s"
        " and (src_guide_id = any(%s) or dst_guide_id = any(%s))",
        (version_id, ids, ids),
    ).fetchall()
    out = []
    for r in rows:
        if r["src_guide_id"] in ids:
            out.append((r["src_guide_id"], r["rel"], r["dst_guide_id"]))
        if r["dst_guide_id"] in ids:
            out.append((r["dst_guide_id"], r["rel"], r["src_guide_id"]))
    return out


def search(utterance: str, locale: str, *, force_keyword: bool = False, force_edge_fallback: bool = False) -> dict:
    query = to_public_query(utterance)
    lanes = {"vector": False, "graph": False, "keyword": False, "edges": False}
    if not query:
        return {"query": None, "sources": [], "action": None, "lanes": lanes}
    with retrieval_tx() as cur:
        v = cur.execute(
            "select v.id, v.version_no, v.embedding_model, v.embedding_dim from guide_pointer p"
            " join guide_versions v on v.id = p.version_id where v.status = 'published'"
        ).fetchone()
        if not v:
            return {"query": query, "sources": [], "action": None, "lanes": lanes}
        cands: list[dict] = []
        model, dim, provider = embedder()
        if not force_keyword and model == v["embedding_model"]:
            try:
                cands = vector_candidates_with(cur, v["id"], provider.embed([query])[0], 5)
                lanes["vector"] = True
            except Exception as e:
                log.warning("vector lane unavailable: %s", type(e).__name__)
        if not lanes["vector"]:
            cands = keyword_candidates(cur, v["id"], query)
            lanes["keyword"] = True
        scores = {c["guide_id"]: float(c["score"]) for c in cands}
        ids = list(scores)
        try:
            if force_edge_fallback:
                raise RuntimeError("graph disabled")
            neighbors = graph_neighbors(cur, v["version_no"], ids)
            lanes["graph"] = True
        except Exception as e:
            log.warning("graph lane unavailable, using canonical edges: %s", type(e).__name__)
            neighbors = edge_rows(cur, v["id"], ids)
            lanes["edges"] = True
        actions: dict[str, str] = {}
        for src, rel, dst in neighbors:
            if rel == "NEXT_STEP":
                actions.setdefault(src, dst)
                continue
            bonus = scores.get(src, 0) * (0.85 if rel == "EXPLAINS" else 0.7)
            if bonus > scores.get(dst, 0):
                scores[dst] = bonus
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        # Verify each candidate is an active source in the published version.
        out = []
        for gid, score in ranked:
            if score < MIN_SCORE or len(out) == 3:
                break
            row = cur.execute(
                "select guide_id, node_kind, title, body, app_path from guide_chunks"
                " where version_id = %s and guide_id = %s and locale in (%s, 'en')"
                " order by (locale = %s) desc limit 1",
                (v["id"], gid, locale, locale),
            ).fetchone()
            if row and row["node_kind"] != "AppAction":
                out.append({**row, "score": round(score, 3), "version_no": v["version_no"]})
        action = None
        if out:
            act_id = actions.get(out[0]["guide_id"])
            if act_id:
                a = cur.execute(
                    "select guide_id, title, app_path from guide_chunks where version_id = %s and guide_id = %s"
                    " and locale in (%s, 'en') order by (locale = %s) desc limit 1",
                    (v["id"], act_id, locale, locale),
                ).fetchone()
                action = a
            elif out[0]["app_path"]:
                action = {"guide_id": None, "title": out[0]["title"], "app_path": out[0]["app_path"]}
    # Articles before topics when both pass.
    out.sort(key=lambda s: (s["node_kind"] != "GuideArticle", -s["score"]))
    return {"query": query, "sources": out, "action": action, "lanes": lanes}


def guide_answer(utterance: str, locale: str) -> dict:
    try:
        r = search(utterance, locale)
    except Exception as e:
        log.warning("guide search failed: %s", type(e).__name__)
        r = {"sources": [], "action": None}
    if not r["sources"]:
        return {"intent": "guide", "display_text": replies.say(locale, "guide_none"), "sources": [], "static_key": "guide_none"}
    top = r["sources"][0]
    return {
        "intent": "guide",
        "display_text": replies.say(locale, "guide", title=top["title"], summary=top["body"]),
        "sources": [{k: s[k] for k in ("guide_id", "title", "body", "app_path", "version_no")} for s in r["sources"]],
        "navigate": r["action"]["app_path"] if r.get("action") else None,
    }
