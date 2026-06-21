"""rag/graph.py — чистые функции графа техник (L4). Только stdlib, без IO/БД."""
from __future__ import annotations

EDGE_TYPES = ("prerequisite", "next-step", "alternative")

_FIELD_TO_TYPE = {
    "prerequisite_techniques": "prerequisite",
    "next_steps": "next-step",
    "alternatives": "alternative",
}


def extract_edges(cards: list[tuple[str, dict]]) -> list[tuple[str, str, str]]:
    """Из (slug, frontmatter) -> отсортированный список рёбер (src, dst, type).
    alternative хранится симметрично (оба направления)."""
    edges: set[tuple[str, str, str]] = set()
    for slug, fm in cards:
        for field, etype in _FIELD_TO_TYPE.items():
            for dst in (fm.get(field) or []):
                edges.add((slug, dst, etype))
                if etype == "alternative":
                    edges.add((dst, slug, etype))
    return sorted(edges)
