#!/usr/bin/env python3
"""rag/build_graph.py — слой L4: строит граф техник из frontmatter карточек и
заливает рёбра в Postgres (таблица technique_edges_v2 — её читает prod-путь retrieve_v2).

    python rag/build_graph.py            # пересобрать граф из cards/*.md
Зависит от: rag/graph.py, rag/common.py. БД и схема (rag/schema_v2.sql) должны быть готовы.
"""
from __future__ import annotations
import glob
import os
import sys

from graph import extract_edges, validate_edges
from common import parse_card, connect


def load_cards(card_dir: str = "cards") -> list[tuple[str, dict]]:
    """Список (slug, frontmatter) по всем карточкам, кроме шаблонов (_*)."""
    out: list[tuple[str, dict]] = []
    for path in sorted(glob.glob(os.path.join(card_dir, "*.md"))):
        slug = os.path.splitext(os.path.basename(path))[0]
        if slug.startswith("_"):
            continue
        out.append((slug, parse_card(path)["frontmatter"]))
    return out


def main() -> int:
    cards = load_cards()
    known = {slug for slug, _ in cards}
    edges = extract_edges(cards)
    report = validate_edges(edges, known)

    for e in report["dangling"]:
        print(f"WARN dangling dst: {e}", file=sys.stderr)
    if report["self_loops"]:
        print(f"ERROR self-loops: {report['self_loops']}", file=sys.stderr)
    if report["cycle"]:
        print(f"ERROR prerequisite cycle: {' -> '.join(report['cycle'])}", file=sys.stderr)
    if not report["ok"]:
        print("граф НЕ консистентен — заливка отменена", file=sys.stderr)
        return 1

    con = connect()
    cur = con.cursor()
    cur.execute("DELETE FROM technique_edges_v2")
    cur.executemany(
        "INSERT INTO technique_edges_v2 (src_slug, dst_slug, edge_type) VALUES (%s, %s, %s)", edges)
    con.commit()
    cur.close()
    con.close()
    print(f"граф собран: {len(known)} узлов, {len(edges)} рёбер -> technique_edges_v2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
