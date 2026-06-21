#!/usr/bin/env python3
"""
rag/embed_cards.py — слой L3: читает карточки приёмов из cards/, эмбеддит и
загружает в pgvector (таблица pattern_cards).

Использование:
    psql "$PG_DSN" -f rag/schema.sql        # один раз
    python rag/embed_cards.py               # индексировать все cards/*.md
    python rag/embed_cards.py cards/segment-tree-point-update.md   # точечно
"""
from __future__ import annotations
import glob
import os
import sys

from common import (parse_card, compose_embedding_text, embed, to_pgvector, connect)

UPSERT = """
INSERT INTO pattern_cards
  (id, technique, aliases, tags, rating_min, rating_max, representative_problems,
   source, license, path, content, embedding, updated_at)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, %s::vector, now())
ON CONFLICT (id) DO UPDATE SET
  technique=EXCLUDED.technique, aliases=EXCLUDED.aliases, tags=EXCLUDED.tags,
  rating_min=EXCLUDED.rating_min, rating_max=EXCLUDED.rating_max,
  representative_problems=EXCLUDED.representative_problems,
  source=EXCLUDED.source, license=EXCLUDED.license, path=EXCLUDED.path,
  content=EXCLUDED.content, embedding=EXCLUDED.embedding, updated_at=now();
"""


def index_card(cur, path: str) -> bool:
    card = parse_card(path)
    fm = card["frontmatter"]
    slug = os.path.splitext(os.path.basename(path))[0]
    if slug.startswith("_"):
        return False  # шаблоны не индексируем
    text = compose_embedding_text(card)
    if not text:
        print(f"skip (пустой текст): {path}")
        return False
    rng = fm.get("difficulty_range") or [None, None]
    vec = to_pgvector(embed(text))
    cur.execute(UPSERT, (
        slug, fm.get("technique"), fm.get("aliases") or [], fm.get("tags") or [],
        rng[0], rng[1], fm.get("representative_problems") or [],
        fm.get("source"), fm.get("license"), path, text, vec,
    ))
    print(f"indexed: {slug}")
    return True


def main() -> None:
    paths = sys.argv[1:] or sorted(glob.glob("cards/*.md"))
    con = connect()
    cur = con.cursor()
    n = 0
    for p in paths:
        try:
            if index_card(cur, p):
                n += 1
        except Exception as e:
            print(f"error on {p}: {e}", file=sys.stderr)
    con.commit()
    cur.close()
    con.close()
    print(f"done: {n} карточек проиндексировано")


if __name__ == "__main__":
    main()
