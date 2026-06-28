#!/usr/bin/env python3
"""
rag/retrieve_v2.py — retrieval v2: cards+embeddings (bge-m3) + technique_edges_v2.

Замена retrieve.py для prod-пути: те же сигнатуры search/recommend, те же ключи
ответа, но backend — таблицы cards+embeddings (bge-m3, 1024-dim) вместо
pattern_cards (nomic, 768-dim). Идентификатор карточки — slug (text);
Coach-контракт совместим без правок на стороне Coach.

CLI:
  python rag/retrieve_v2.py search "сумма на отрезке с обновлением"
  python rag/retrieve_v2.py recommend --tags "segment tree" --rating 1700

Env:
  PG_DSN             postgresql://...
  OLLAMA_HOST        http://172.23.0.1:11434   (WSL2: Windows host)
  OLLAMA_URL         fallback если OLLAMA_HOST не задан (legacy .env)
  ACTIVE_EMBED_MODEL bge-m3  (default)
"""
from __future__ import annotations
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from curator.db import connect
from curator.embedder import OllamaEmbedder


def _embedder() -> OllamaEmbedder:
    model = os.environ.get("ACTIVE_EMBED_MODEL", "bge-m3")
    host = (os.environ.get("OLLAMA_HOST") or os.environ.get("OLLAMA_URL") or "").rstrip("/")
    if not host:
        raise RuntimeError("Set OLLAMA_HOST or OLLAMA_URL in .env")
    return OllamaEmbedder(model, host=host)


def _pgvec(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def search(query: str, k: int = 5, tags: list[str] | None = None,
           rating: int | None = None) -> list[dict]:
    """Топ-k карточек по cosine (bge-m3); мягкие фильтры по тегам/рейтингу.
    Возвращает slug как 'id' для совместимости с Coach-контрактом."""
    emb = _embedder()
    vec = emb.embed(query, is_query=True)
    d = int(emb.dim)
    lit = _pgvec(vec)

    # params order must match left-to-right %s positions in final SQL
    where = ["e.model_name = %s"]
    where_params: list = [emb.name]
    if tags:
        where.append("c.tags && %s")
        where_params.append(tags)
    if rating is not None:
        where.append("(c.difficulty IS NULL OR c.difficulty <= %s + 300)")
        where_params.append(rating)

    sql = (
        f"SELECT c.slug AS id, c.technique, c.tags, "
        f"c.difficulty AS rating_min, c.difficulty_max AS rating_max, "
        f"c.representative_problems, "
        f"1 - (e.vec::vector({d}) <=> %s::vector({d})) AS score "
        f"FROM embeddings e JOIN cards c ON c.id = e.card_id "
        f"WHERE {' AND '.join(where)} "
        f"ORDER BY e.vec::vector({d}) <=> %s::vector({d}) LIMIT %s"
    )
    # %s order: 1=lit (SELECT score), WHERE params..., 2=lit (ORDER BY), 3=k
    params = [lit] + where_params + [lit, k]

    con = connect(); cur = con.cursor()
    cur.execute(sql, params)
    cols = [desc[0] for desc in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    cur.close(); con.close()
    return rows


def _next_step_techniques(slugs: list[str]) -> list[dict]:
    """Карточки, на которые ведёт ребро next-step (technique_edges_v2, slug-based)."""
    if not slugs:
        return []
    con = connect(); cur = con.cursor()
    cur.execute(
        "SELECT DISTINCT c.slug AS id, c.technique, c.representative_problems "
        "FROM technique_edges_v2 e JOIN cards c ON c.slug = e.dst_slug "
        "WHERE e.edge_type = 'next-step' AND e.src_slug = ANY(%s) "
        "AND e.dst_slug <> ALL(%s)",
        (slugs, slugs))
    cols = [desc[0] for desc in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    cur.close(); con.close()
    return rows


def recommend(tags: list[str], rating: int | None = None,
              exclude: list[str] | None = None, k: int = 1) -> dict:
    """L5-ядро — контракт идентичен retrieve.py, совместим с coach_hook.py."""
    exclude_set = set(exclude or [])
    query = "приём для задачи по темам: " + ", ".join(tags)
    cards = search(query, k=max(k, 3), tags=tags, rating=rating)
    if not cards:
        cards = search(query, k=max(k, 3), rating=rating)
    top = cards[:k]
    next_tech = _next_step_techniques([c["id"] for c in top])
    next_problems: list[str] = []
    for c in top:
        for p in (c.get("representative_problems") or []):
            if p not in exclude_set and p not in next_problems:
                next_problems.append(p)
    for nt in next_tech:
        for p in (nt.get("representative_problems") or []):
            if p not in exclude_set and p not in next_problems:
                next_problems.append(p)
    return {
        "recommended_cards": top,
        "next_techniques": [{"id": nt["id"], "technique": nt["technique"]} for nt in next_tech],
        "next_problems": next_problems[:5],
        "note": "next_techniques — обход графа техник (next-step); next_problems дополнены их representative_problems.",
    }


def main() -> None:
    p = argparse.ArgumentParser(description="L3 retrieval v2 (bge-m3 + cards+embeddings)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("query"); s.add_argument("-k", type=int, default=5)
    s.add_argument("--tags", default=""); s.add_argument("--rating", type=int)
    r = sub.add_parser("recommend"); r.add_argument("--tags", required=True)
    r.add_argument("--rating", type=int); r.add_argument("--exclude", default="")
    r.add_argument("-k", type=int, default=1)
    a = p.parse_args()
    tags = [t.strip() for t in a.tags.split(",") if t.strip()] if getattr(a, "tags", "") else None
    if a.cmd == "search":
        out = search(a.query, k=a.k, tags=tags, rating=a.rating)
    else:
        out = recommend(tags or [], rating=a.rating,
                        exclude=[e.strip() for e in a.exclude.split(",") if e.strip()], k=a.k)
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
