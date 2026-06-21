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


def _find_cycle(adj: dict[str, list[str]]) -> list[str] | None:
    """DFS-поиск цикла в ориентированном графе adj. Возвращает путь-цикл или None."""
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[str, int] = {}
    stack: list[str] = []

    def dfs(u: str) -> list[str] | None:
        color[u] = GRAY
        stack.append(u)
        for v in adj.get(u, []):
            if color.get(v, WHITE) == GRAY:
                return stack[stack.index(v):] + [v]
            if color.get(v, WHITE) == WHITE:
                r = dfs(v)
                if r:
                    return r
        stack.pop()
        color[u] = BLACK
        return None

    for node in list(adj):
        if color.get(node, WHITE) == WHITE:
            r = dfs(node)
            if r:
                return r
    return None


def validate_edges(edges: list[tuple[str, str, str]], known_slugs: set[str]) -> dict:
    """Проверка целостности: висящие dst, self-loop, ацикличность prerequisite-подграфа."""
    dangling = sorted({e for e in edges if e[1] not in known_slugs})
    self_loops = sorted({e for e in edges if e[0] == e[1]})
    adj: dict[str, list[str]] = {}
    for s, d, t in edges:
        if t == "prerequisite":
            adj.setdefault(s, []).append(d)
    cycle = _find_cycle(adj)
    ok = not dangling and not self_loops and cycle is None
    return {"dangling": dangling, "self_loops": self_loops, "cycle": cycle, "ok": ok}
