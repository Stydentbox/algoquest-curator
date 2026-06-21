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


def layer_nodes(slugs: list[str], prereq_edges: list[tuple[str, str]]) -> dict[str, int]:
    """Уровень узла = длина самой длинной цепочки prerequisite вниз.
    prereq_edges: (src, dst) означает 'src требует dst' => dst ниже src."""
    deps: dict[str, list[str]] = {}
    for s, d in prereq_edges:
        deps.setdefault(s, []).append(d)
    level: dict[str, int] = {}

    def lvl(n: str, stack: tuple[str, ...] = ()) -> int:
        if n in level:
            return level[n]
        if n in stack:           # защита от цикла (валидатор ловит отдельно)
            return 0
        ds = deps.get(n, [])
        v = 0 if not ds else 1 + max(lvl(d, stack + (n,)) for d in ds)
        level[n] = v
        return v

    for s in slugs:
        lvl(s)
    return level


def cluster_components(slugs: list[str], edges: list[tuple[str, str, str]]) -> list[list[str]]:
    """Связные компоненты графа (рёбра как неориентированные) = тематические кластеры.
    Возвращает список отсортированных кластеров, упорядоченных по первому slug."""
    parent = {s: s for s in slugs}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    known = set(slugs)
    for s, d, _ in edges:
        if s in known and d in known:
            parent[find(s)] = find(d)

    groups: dict[str, list[str]] = {}
    for s in slugs:
        groups.setdefault(find(s), []).append(s)
    clusters = [sorted(g) for g in groups.values()]
    clusters.sort(key=lambda c: c[0])
    return clusters


_EDGE_COLOR = {"prerequisite": "#fbbf24", "next-step": "#38bdf8", "alternative": "#a78bfa"}


def render_graph_html(nodes: list[dict], edges: list[tuple[str, str, str]]) -> str:
    """Самодостаточный HTML с inline SVG. nodes: {slug, technique, level}."""
    import html as _html
    COL_W, ROW_H, NODE_W, NODE_H, MX, MY = 360, 96, 230, 58, 70, 60
    BAND_GAP = 44
    node_by_slug = {n["slug"]: n for n in nodes}

    # Раскладка по тематическим кластерам: каждый кластер — своя горизонтальная полоса,
    # внутри полосы x = уровень prerequisite (хаб слева), y — стек узлов уровня.
    clusters = cluster_components([n["slug"] for n in nodes], edges)
    pos: dict[str, tuple[int, int]] = {}
    bands: list[tuple[int, int]] = []        # (y_top, y_bottom) каждой полосы — для разделителей
    y_cursor = MY
    max_level = 0
    for cluster in clusters:
        by_lvl: dict[int, list[dict]] = {}
        for slug in cluster:
            n = node_by_slug[slug]
            by_lvl.setdefault(n["level"], []).append(n)
        band_rows = max((len(v) for v in by_lvl.values()), default=1)
        for lvl, ns in by_lvl.items():
            max_level = max(max_level, lvl)
            # tie-break внутри уровня: по сложности (order), затем по slug (спека, разд. E)
            for i, n in enumerate(sorted(ns, key=lambda x: (x.get("order", 0), x["slug"]))):
                pos[n["slug"]] = (MX + lvl * COL_W, y_cursor + i * ROW_H)
        bands.append((y_cursor - BAND_GAP // 2, y_cursor + band_rows * ROW_H - ROW_H + NODE_H + BAND_GAP // 2))
        y_cursor += band_rows * ROW_H + BAND_GAP
    width = MX * 2 + max_level * COL_W + NODE_W
    height = y_cursor - BAND_GAP + MY

    # тонкие разделители между полосами-кластерами
    svg_bands = []
    for _, y_bottom in bands[:-1]:
        svg_bands.append(
            f'<line x1="{MX // 2}" y1="{y_bottom}" x2="{width - MX // 2}" y2="{y_bottom}" '
            f'stroke="#22304f" stroke-width="1" stroke-dasharray="2 6"/>')

    svg_edges = []
    for s, d, t in edges:
        if s not in pos or d not in pos:
            continue
        x1, y1 = pos[s][0] + NODE_W, pos[s][1] + NODE_H // 2
        x2, y2 = pos[d][0], pos[d][1] + NODE_H // 2
        dash = ' stroke-dasharray="5 4"' if t == "alternative" else ""
        svg_edges.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="{_EDGE_COLOR[t]}" stroke-width="2"{dash} opacity="0.8"/>')
    svg_nodes = []
    for n in nodes:
        x, y = pos[n["slug"]]
        label = _html.escape(n["technique"])
        if len(label) > 32:
            label = label[:31] + "…"
        svg_nodes.append(
            f'<g><rect x="{x}" y="{y}" width="{NODE_W}" height="{NODE_H}" rx="8" '
            f'fill="#121d36" stroke="#2c3c61"/>'
            f'<text x="{x + NODE_W // 2}" y="{y + NODE_H // 2 + 4}" text-anchor="middle" '
            f'fill="#e6ecf7" font-size="12" font-family="IBM Plex Sans, sans-serif">{label}'
            f'<title>{_html.escape(n["technique"])}</title></text></g>')
    legend = (
        '<div class="legend">'
        '<span><i style="background:#fbbf24"></i>prerequisite</span>'
        '<span><i style="background:#38bdf8"></i>next-step</span>'
        '<span><i style="background:#a78bfa"></i>alternative</span></div>')
    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AlgoQuest Curator — граф техник (L4)</title>
<style>
  @media (prefers-reduced-motion: reduce){{*{{transition:none!important}}}}
  body{{margin:0;background:#0b1220;color:#e6ecf7;font-family:"IBM Plex Sans",system-ui,sans-serif;padding:24px}}
  h1{{font-size:20px}} a{{color:#38bdf8}}
  .legend{{display:flex;gap:18px;margin:12px 0;font-size:13px;color:#9fb0cc}}
  .legend i{{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}}
  .wrap{{overflow:auto;border:1px solid #22304f;border-radius:12px;background:#0f1830}}
  svg{{display:block}} :focus-visible{{outline:2px solid #38bdf8}}
</style></head>
<body>
<h1>Граф техник — L4 <a href="index.html">← к автодоку</a></h1>
{legend}
<div class="wrap"><svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Граф техник">
{''.join(svg_bands)}
{''.join(svg_edges)}
{''.join(svg_nodes)}
</svg></div>
</body></html>
"""
