#!/usr/bin/env python3
"""
rag/retrieve.py — слой L3: семантический поиск по карточкам приёмов в pgvector.

Две функции:
  search(query, k, tags, rating)        — общий поиск «как решать X»
  recommend(tags, rating, exclude, k)   — рекомендация под профиль решённой задачи

CLI:
  python rag/retrieve.py search "сумма на отрезке с обновлением"
  python rag/retrieve.py recommend --tags "segment tree" --rating 1700
"""
from __future__ import annotations
import argparse
import json

from common import embed, to_pgvector, connect


def search(query: str, k: int = 5, tags: list[str] | None = None,
           rating: int | None = None) -> list[dict]:
    """Топ-k карточек по косинусной близости; мягкие фильтры по тегам/рейтингу."""
    qvec = to_pgvector(embed(query))
    where, params = [], [qvec]
    if tags:
        where.append("tags && %s")
        params.append(tags)
    if rating is not None:
        # карточки, чей диапазон сложности накрывает уровень ученика (с запасом вверх)
        where.append("(rating_min IS NULL OR rating_min <= %s + 300)")
        params.append(rating)
    sql = ("SELECT id, technique, tags, rating_min, rating_max, representative_problems, "
           "1 - (embedding <=> %s::vector) AS score FROM pattern_cards")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY embedding <=> %s::vector LIMIT %s"
    params.append(qvec)
    params.append(k)
    con = connect(); cur = con.cursor()
    cur.execute(sql, params)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    cur.close(); con.close()
    return rows


def _next_step_techniques(card_ids: list[str]) -> list[dict]:
    """Карточки, на которые ведёт ребро next-step из заданных (обход графа на 1 шаг)."""
    if not card_ids:
        return []
    con = connect(); cur = con.cursor()
    cur.execute(
        "SELECT DISTINCT c.id, c.technique, c.representative_problems "
        "FROM technique_edges e JOIN pattern_cards c ON c.id = e.dst "
        "WHERE e.edge_type = 'next-step' AND e.src = ANY(%s) AND e.dst <> ALL(%s)",
        (card_ids, card_ids))
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    cur.close(); con.close()
    return rows


def recommend(tags: list[str], rating: int | None = None,
              exclude: list[str] | None = None, k: int = 1) -> dict:
    """
    L5-ядро: по профилю последней решённой задачи (теги + рейтинг) подобрать
    приём и задачи на закрепление. Запрос строится из тегов; векторный поиск
    фильтруется по перекрытию тегов и уровню. Граф «следующего шага» — TODO L4.
    """
    exclude = set(exclude or [])
    query = "приём для задачи по темам: " + ", ".join(tags)
    cards = search(query, k=max(k, 3), tags=tags, rating=rating)
    if not cards:
        # запасной путь — без фильтра по тегам
        cards = search(query, k=max(k, 3), rating=rating)
    top = cards[:k]
    next_techniques = _next_step_techniques([c["id"] for c in top])
    next_problems: list[str] = []
    for c in top:
        for p in (c.get("representative_problems") or []):
            if p not in exclude and p not in next_problems:
                next_problems.append(p)
    for nt in next_techniques:
        for p in (nt.get("representative_problems") or []):
            if p not in exclude and p not in next_problems:
                next_problems.append(p)
    return {
        "recommended_cards": top,
        "next_techniques": [{"id": nt["id"], "technique": nt["technique"]} for nt in next_techniques],
        "next_problems": next_problems[:5],
        "note": "next_techniques — обход графа техник (next-step); next_problems дополнены их representative_problems.",
    }


def main() -> None:
    p = argparse.ArgumentParser(description="L3 retrieval по карточкам приёмов")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("query"); s.add_argument("-k", type=int, default=5)
    s.add_argument("--tags", default=""); s.add_argument("--rating", type=int)
    r = sub.add_parser("recommend"); r.add_argument("--tags", required=True)
    r.add_argument("--rating", type=int); r.add_argument("--exclude", default=""); r.add_argument("-k", type=int, default=1)
    a = p.parse_args()
    tags = [t.strip() for t in a.tags.split(",") if t.strip()] if getattr(a, "tags", "") else None
    if a.cmd == "search":
        out = search(a.query, k=a.k, tags=tags, rating=a.rating)
    else:
        exclude = [e.strip() for e in a.exclude.split(",") if e.strip()]
        out = recommend(tags or [], rating=a.rating, exclude=exclude, k=a.k)
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
