#!/usr/bin/env python3
"""rag/export_graph.py — слой L4: читает узлы и рёбра из Postgres и генерирует
самодостаточный docs/graph.html (inline SVG).

    python rag/export_graph.py            # -> docs/graph.html
Зависит от: rag/graph.py, rag/common.py; БД с заполненными cards/technique_edges_v2.
"""
from __future__ import annotations
import os

from graph import layer_nodes, render_graph_html
from common import connect

OUT = os.path.join("docs", "graph.html")


def main() -> int:
    con = connect(); cur = con.cursor()
    cur.execute("SELECT slug, technique, difficulty FROM cards ORDER BY id")
    cards = cur.fetchall()
    cur.execute("SELECT src_slug, dst_slug, edge_type FROM technique_edges_v2 ORDER BY 1, 2, 3")
    edges = [(s, d, t) for s, d, t in cur.fetchall()]
    cur.close(); con.close()

    slugs = [c[0] for c in cards]
    prereq = [(s, d) for s, d, t in edges if t == "prerequisite" and d in set(slugs)]
    levels = layer_nodes(slugs, prereq)
    nodes = [{"slug": cid, "technique": tech, "level": levels.get(cid, 0), "order": rmin or 0}
             for cid, tech, rmin in cards]

    html = render_graph_html(nodes, edges)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"граф визуализирован: {len(nodes)} узлов, {len(edges)} рёбер -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
