# L4 Technique Graph — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Формализовать связи между приёмами как типизированный граф техник (L4): источник истины — frontmatter карточек, хранение в Postgres, интеграция в `recommend()` и самодостаточная визуализация.

**Architecture:** Чистые функции извлечения/валидации/раскладки графа живут в `rag/graph.py` (только stdlib, тестируемы). Тонкие CLI-обёртки (`build_graph.py`, `export_graph.py`) парсят карточки через `common.parse_card`, грузят рёбра в таблицу `technique_edges` Postgres и генерируют `docs/graph.html`. `recommend()` расширяется SQL-обходом графа на один шаг.

**Tech Stack:** Python 3.13 (venv `.venv`), psycopg2, PyYAML, pytest (dev), Postgres+pgvector (docker, порт 5433), Ollama (`nomic-embed-text`) для эмбеддингов в `search()`.

## Global Constraints

- Первичный язык контента — **RU**; атрибуция `source`/`license` в карточках не трогается.
- Карточки — **единый источник истины**; граф выводится из их frontmatter, не дублируется.
- `docs/graph.html` — **самодостаточный** файл: данные инлайнятся, без внешних JS-библиотек, без секретов (только при генерации читаем из БД).
- Контракт `/recommend` **не меняется по входу** — ответ только расширяется.
- Типы рёбер строго: `prerequisite`, `next-step`, `alternative`.
- Команды запускать через `.venv\Scripts\python.exe`; окружение БД — переменные `PG_DSN` (`postgresql://curator:...@localhost:5433/algoquest`), `OLLAMA_URL`, `EMBED_MODEL=nomic-embed-text`, `EMBED_DIM=768`.
- Ветка работы: `l4-technique-graph`.
- Семантика ребра `(src, dst, type)` = «у `src` связь `type` к `dst`»: `prerequisite_techniques:[Y]` карточки X → `(X,Y,prerequisite)`; `next_steps:[Z]` → `(X,Z,next-step)`; `alternatives:[W]` → `(X,W,alternative)` **и** `(W,X,alternative)`.

---

### Task 1: Frontmatter-схема рёбер + бэкфилл карточек

**Files:**
- Modify: `cards/_template.md` (frontmatter)
- Modify: `.claude/skills/pattern-card/SKILL.md` (схема карточки + гайд)
- Modify: `cards/segment-tree-point-update.md`, `cards/segment-tree-lazy-propagation.md`, `cards/segment-tree-descent.md`, `cards/fenwick-tree-bit.md` (frontmatter)
- Create: `tests/conftest.py`, `tests/test_backfill.py`

**Interfaces:**
- Produces: каждая из 4 карточек содержит во frontmatter ключи `prerequisite_techniques`, `next_steps`, `alternatives` (списки slug'ов; могут быть пустыми).

- [ ] **Step 1: Добавить pytest в venv и зафиксировать в requirements**

Run:
```bash
.venv/Scripts/python.exe -m pip install "pytest>=8.0"
```
Затем добавить в `requirements.txt` в конец секции L2 строку:
```
# dev / тесты
pytest>=8.0
```

- [ ] **Step 2: Создать conftest для импорта модулей из rag/**

Create `tests/conftest.py`:
```python
import sys, pathlib
# rag/ модули импортируются как в скриптах (sys.path[0] = rag/)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rag"))
```

- [ ] **Step 3: Написать падающий тест бэкфилла**

Create `tests/test_backfill.py`:
```python
import pathlib
from common import parse_card

CARDS = pathlib.Path(__file__).resolve().parents[1] / "cards"
EXPECTED = {
    "segment-tree-point-update": {
        "prerequisite_techniques": [],
        "next_steps": ["segment-tree-lazy-propagation", "segment-tree-descent"],
        "alternatives": ["fenwick-tree-bit"],
    },
    "segment-tree-lazy-propagation": {
        "prerequisite_techniques": ["segment-tree-point-update"],
        "next_steps": [],
        "alternatives": [],
    },
    "segment-tree-descent": {
        "prerequisite_techniques": ["segment-tree-point-update"],
        "next_steps": ["segment-tree-lazy-propagation"],
        "alternatives": [],
    },
    "fenwick-tree-bit": {
        "prerequisite_techniques": [],
        "next_steps": [],
        "alternatives": ["segment-tree-point-update"],
    },
}

def test_cards_have_graph_fields():
    for slug, exp in EXPECTED.items():
        fm = parse_card(str(CARDS / f"{slug}.md"))["frontmatter"]
        for key, val in exp.items():
            assert fm.get(key, []) == val, f"{slug}.{key}: {fm.get(key)} != {val}"
```

- [ ] **Step 4: Запустить тест — убедиться, что падает**

Run: `.venv/Scripts/python.exe -m pytest tests/test_backfill.py -v`
Expected: FAIL (полей ещё нет, значения не совпадают).

- [ ] **Step 5: Обновить шаблон карточки**

В `cards/_template.md` в блок frontmatter (после `representative_problems`) добавить:
```yaml
prerequisite_techniques: []   # slug'и техник, которые надо знать ДО этой (граф L4)
next_steps: []                # slug'и усложнений/продолжений (граф L4)
alternatives: []              # slug'и альтернативных приёмов для похожих задач (граф L4)
```

- [ ] **Step 6: Обновить скилл pattern-card**

В `.claude/skills/pattern-card/SKILL.md`, в раздел «Схема карточки», после строки `representative_problems: [...]` добавить те же три ключа с комментариями, и в текст добавить абзац:
> Поля `prerequisite_techniques` / `next_steps` / `alternatives` — рёбра графа техник (L4),
> это списки **slug'ов карточек** (в отличие от `prerequisites` — строк-концептов).
> Значения берутся из раздела «Похожие задачи / следующий шаг»; не выдумывать новые техники.

- [ ] **Step 7: Бэкфилл 4 карточек**

В каждой карточке добавить во frontmatter (после `representative_problems`) значения из `EXPECTED` (Step 3). Пример для `segment-tree-point-update.md`:
```yaml
prerequisite_techniques: []
next_steps: ["segment-tree-lazy-propagation", "segment-tree-descent"]
alternatives: ["fenwick-tree-bit"]
```

- [ ] **Step 8: Запустить тест — убедиться, что проходит**

Run: `.venv/Scripts/python.exe -m pytest tests/test_backfill.py -v`
Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add requirements.txt tests/conftest.py tests/test_backfill.py cards/_template.md .claude/skills/pattern-card/SKILL.md cards/segment-tree-point-update.md cards/segment-tree-lazy-propagation.md cards/segment-tree-descent.md cards/fenwick-tree-bit.md
git commit -m "feat(l4): поля рёбер графа во frontmatter + бэкфилл карточек"
```

---

### Task 2: Чистое извлечение рёбер (`rag/graph.py`)

**Files:**
- Create: `rag/graph.py`
- Test: `tests/test_graph_extract.py`

**Interfaces:**
- Produces: `EDGE_TYPES: tuple[str,...]`; `extract_edges(cards: list[tuple[str, dict]]) -> list[tuple[str,str,str]]` — на вход список `(slug, frontmatter)`, на выход отсортированный дедуплицированный список рёбер `(src, dst, edge_type)`, включая симметричные `alternative`.

- [ ] **Step 1: Написать падающий тест**

Create `tests/test_graph_extract.py`:
```python
from graph import extract_edges, EDGE_TYPES

def test_edge_types_are_canonical():
    assert EDGE_TYPES == ("prerequisite", "next-step", "alternative")

def test_extract_directed_and_symmetric():
    cards = [
        ("a", {"next_steps": ["b"], "alternatives": ["c"]}),
        ("b", {"prerequisite_techniques": ["a"]}),
        ("c", {}),
    ]
    edges = extract_edges(cards)
    assert ("a", "b", "next-step") in edges
    assert ("b", "a", "prerequisite") in edges
    assert ("a", "c", "alternative") in edges
    assert ("c", "a", "alternative") in edges   # симметрия
    assert edges == sorted(set(edges))           # отсортировано и без дублей

def test_missing_fields_yield_no_edges():
    assert extract_edges([("x", {})]) == []
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `.venv/Scripts/python.exe -m pytest tests/test_graph_extract.py -v`
Expected: FAIL with "No module named 'graph'".

- [ ] **Step 3: Реализовать extract_edges**

Create `rag/graph.py`:
```python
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
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `.venv/Scripts/python.exe -m pytest tests/test_graph_extract.py -v`
Expected: PASS (3 теста).

- [ ] **Step 5: Commit**

```bash
git add rag/graph.py tests/test_graph_extract.py
git commit -m "feat(l4): чистое извлечение рёбер графа extract_edges"
```

---

### Task 3: Валидация графа (dangling / self-loop / DAG)

**Files:**
- Modify: `rag/graph.py`
- Test: `tests/test_graph_validate.py`

**Interfaces:**
- Consumes: `extract_edges` (Task 2).
- Produces: `validate_edges(edges: list[tuple[str,str,str]], known_slugs: set[str]) -> dict` с ключами `dangling: list`, `self_loops: list`, `cycle: list[str] | None`, `ok: bool`.

- [ ] **Step 1: Написать падающий тест**

Create `tests/test_graph_validate.py`:
```python
from graph import validate_edges

KNOWN = {"a", "b", "c"}

def test_clean_graph_is_ok():
    edges = [("b", "a", "prerequisite"), ("a", "b", "next-step")]
    rep = validate_edges(edges, KNOWN)
    assert rep["ok"] is True
    assert rep["dangling"] == [] and rep["self_loops"] == [] and rep["cycle"] is None

def test_dangling_dst_flagged():
    rep = validate_edges([("a", "zzz", "next-step")], KNOWN)
    assert ("a", "zzz", "next-step") in rep["dangling"]
    assert rep["ok"] is False

def test_self_loop_flagged():
    rep = validate_edges([("a", "a", "alternative")], KNOWN)
    assert ("a", "a", "alternative") in rep["self_loops"]
    assert rep["ok"] is False

def test_prerequisite_cycle_detected():
    edges = [("a", "b", "prerequisite"), ("b", "a", "prerequisite")]
    rep = validate_edges(edges, KNOWN)
    assert rep["cycle"] is not None
    assert rep["ok"] is False

def test_non_prerequisite_cycle_is_allowed():
    # next-step туда и prerequisite обратно — НЕ цикл в prerequisite-подграфе
    edges = [("a", "b", "next-step"), ("b", "a", "prerequisite")]
    rep = validate_edges(edges, KNOWN)
    assert rep["cycle"] is None and rep["ok"] is True
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `.venv/Scripts/python.exe -m pytest tests/test_graph_validate.py -v`
Expected: FAIL with "cannot import name 'validate_edges'".

- [ ] **Step 3: Реализовать validate_edges**

В `rag/graph.py` добавить:
```python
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
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `.venv/Scripts/python.exe -m pytest tests/test_graph_validate.py -v`
Expected: PASS (5 тестов).

- [ ] **Step 5: Commit**

```bash
git add rag/graph.py tests/test_graph_validate.py
git commit -m "feat(l4): валидация графа — dangling, self-loop, ацикличность prerequisite"
```

---

### Task 4: Таблица `technique_edges` в схеме БД

**Files:**
- Modify: `rag/schema.sql`

**Interfaces:**
- Produces: таблица `technique_edges(src, dst, edge_type)` с индексами `idx_edges_src`, `idx_edges_dst`.

- [ ] **Step 1: Дополнить схему**

В конец `rag/schema.sql` добавить:
```sql
-- Граф техник (L4): рёбра между карточками-приёмами.
-- src — существующая карточка (каскад при удалении); dst — slug (может быть forward-ref).
CREATE TABLE IF NOT EXISTS technique_edges (
    src       text NOT NULL REFERENCES pattern_cards(id) ON DELETE CASCADE,
    dst       text NOT NULL,
    edge_type text NOT NULL CHECK (edge_type IN ('prerequisite','next-step','alternative')),
    PRIMARY KEY (src, dst, edge_type)
);
CREATE INDEX IF NOT EXISTS idx_edges_src ON technique_edges(src);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON technique_edges(dst);
```

- [ ] **Step 2: Поднять БД (если не запущена) и применить схему**

Run:
```bash
docker compose up -d curator-db
Get-Content rag/schema.sql -Raw | docker exec -i algoquest-curator-db psql -U curator -d algoquest -v ON_ERROR_STOP=1
```
Expected: `CREATE TABLE` / `CREATE INDEX` без ошибок (идемпотентно для уже существующих объектов).

- [ ] **Step 3: Проверить объект**

Run:
```bash
docker exec algoquest-curator-db psql -U curator -d algoquest -c "\d technique_edges"
```
Expected: таблица с колонками `src, dst, edge_type`, PK и CHECK.

- [ ] **Step 4: Commit**

```bash
git add rag/schema.sql
git commit -m "feat(l4): таблица technique_edges в схеме pgvector"
```

---

### Task 5: `rag/build_graph.py` — извлечение + валидация + заливка в БД

**Files:**
- Create: `rag/build_graph.py`
- Test: `tests/test_build_graph_cli.py`

**Interfaces:**
- Consumes: `extract_edges`, `validate_edges` (graph.py); `parse_card`, `connect` (common.py).
- Produces: CLI `python rag/build_graph.py`; функция `load_cards(card_dir="cards") -> list[tuple[str,dict]]`; функция `main() -> int` (0 при ok, 1 при ошибке целостности).

- [ ] **Step 1: Написать тест загрузчика карточек**

Create `tests/test_build_graph_cli.py`:
```python
from build_graph import load_cards

def test_load_cards_returns_slug_and_frontmatter():
    cards = dict(load_cards())
    assert "segment-tree-point-update" in cards
    fm = cards["segment-tree-point-update"]
    assert fm["next_steps"] == ["segment-tree-lazy-propagation", "segment-tree-descent"]
    # шаблон _template не индексируется
    assert "_template" not in cards
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `.venv/Scripts/python.exe -m pytest tests/test_build_graph_cli.py -v`
Expected: FAIL with "No module named 'build_graph'".

- [ ] **Step 3: Реализовать build_graph.py**

Create `rag/build_graph.py`:
```python
#!/usr/bin/env python3
"""rag/build_graph.py — слой L4: строит граф техник из frontmatter карточек и
заливает рёбра в Postgres (таблица technique_edges).

    python rag/build_graph.py            # пересобрать граф из cards/*.md
Зависит от: rag/graph.py, rag/common.py. БД и схема (rag/schema.sql) должны быть готовы.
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
    cur.execute("DELETE FROM technique_edges")
    cur.executemany(
        "INSERT INTO technique_edges (src, dst, edge_type) VALUES (%s, %s, %s)", edges)
    con.commit()
    cur.close()
    con.close()
    print(f"граф собран: {len(known)} узлов, {len(edges)} рёбер -> technique_edges")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `.venv/Scripts/python.exe -m pytest tests/test_build_graph_cli.py -v`
Expected: PASS.

- [ ] **Step 5: Прогнать build_graph против БД (интеграция)**

Run (env заранее экспортированы — см. Global Constraints):
```bash
.venv/Scripts/python.exe rag/build_graph.py
```
Expected: `граф собран: 4 узлов, N рёбер -> technique_edges`, код возврата 0, без ERROR.

- [ ] **Step 6: Проверить содержимое таблицы**

Run:
```bash
docker exec algoquest-curator-db psql -U curator -d algoquest -c "SELECT edge_type, count(*) FROM technique_edges GROUP BY edge_type ORDER BY 1;"
```
Expected: строки по `alternative` (симметрично, чётное число), `next-step`, `prerequisite`.

- [ ] **Step 7: Commit**

```bash
git add rag/build_graph.py tests/test_build_graph_cli.py
git commit -m "feat(l4): build_graph.py — сборка и заливка графа в technique_edges"
```

---

### Task 6: Интеграция графа в `recommend()`

**Files:**
- Modify: `rag/retrieve.py` (функция `recommend`, ~47-70)

**Interfaces:**
- Consumes: таблица `technique_edges`, `connect` (common).
- Produces: `recommend(...)` возвращает дополнительно `next_techniques: list[dict]` (`{id, technique}`) и обновлённый `next_problems`; вход не меняется.

- [ ] **Step 1: Написать падающий интеграционный тест**

Create `tests/test_recommend_graph.py`:
```python
import os
import pytest
from retrieve import recommend

pytestmark = pytest.mark.skipif(
    not os.environ.get("PG_DSN"), reason="нужна поднятая БД (PG_DSN)")

def test_recommend_returns_next_techniques():
    res = recommend(tags=["segment tree"], rating=1700, exclude=[], k=1)
    assert "next_techniques" in res
    ids = {c["id"] for c in res["next_techniques"]}
    # у point-update next-step ведёт к lazy и descent
    assert ids & {"segment-tree-lazy-propagation", "segment-tree-descent"}
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `.venv/Scripts/python.exe -m pytest tests/test_recommend_graph.py -v` (с экспортированным `PG_DSN`)
Expected: FAIL (ключа `next_techniques` ещё нет).

- [ ] **Step 3: Добавить графовый обход в recommend**

В `rag/retrieve.py`, внутри `recommend(...)`, заменить финальный блок формирования результата. Найти:
```python
    top = cards[:k]
    next_problems: list[str] = []
    for c in top:
        for p in (c.get("representative_problems") or []):
            if p not in exclude and p not in next_problems:
                next_problems.append(p)
    return {
        "recommended_cards": top,
        "next_problems": next_problems[:5],
        "note": "next_problems — из representative_problems карточки; граф-навигация «следующего шага» появится на L4.",
    }
```
и заменить на:
```python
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
```

- [ ] **Step 4: Добавить helper `_next_step_techniques`**

В `rag/retrieve.py` (после функции `search`, до `recommend`) добавить:
```python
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
```

- [ ] **Step 5: Запустить тест — убедиться, что проходит**

Run: `.venv/Scripts/python.exe -m pytest tests/test_recommend_graph.py -v`
Expected: PASS.

- [ ] **Step 6: Дымовая проверка CLI**

Run:
```bash
.venv/Scripts/python.exe rag/retrieve.py recommend --tags "segment tree" --rating 1700 -k 1
```
Expected: в JSON присутствует непустой `next_techniques`.

- [ ] **Step 7: Commit**

```bash
git add rag/retrieve.py tests/test_recommend_graph.py
git commit -m "feat(l4): обход графа next-step в recommend()"
```

---

### Task 7: Раскладка + рендер `docs/graph.html` + статус L4

**Files:**
- Modify: `rag/graph.py` (раскладка + рендер)
- Create: `rag/export_graph.py`
- Create: `docs/graph.html` (генерируется)
- Modify: `docs/index.html` (статус L4 + карта файлов + ссылка)
- Test: `tests/test_graph_layout.py`

**Interfaces:**
- Consumes: `technique_edges`, `pattern_cards` (через export_graph); чистые функции из graph.py.
- Produces: `layer_nodes(slugs, prereq_edges) -> dict[str,int]`; `render_graph_html(nodes, edges) -> str` (полный HTML); CLI `python rag/export_graph.py`.

- [ ] **Step 1: Написать падающий тест раскладки и рендера**

Create `tests/test_graph_layout.py`:
```python
from graph import layer_nodes, render_graph_html

def test_layer_levels_by_prerequisite_depth():
    # b и c требуют a => a на уровне 0, b/c на уровне 1
    prereq = [("b", "a"), ("c", "a")]
    levels = layer_nodes(["a", "b", "c"], prereq)
    assert levels["a"] == 0
    assert levels["b"] == 1 and levels["c"] == 1

def test_render_html_is_selfcontained_and_labels_nodes():
    nodes = [{"slug": "a", "technique": "Техника А", "level": 0},
             {"slug": "b", "technique": "Техника Б", "level": 1}]
    edges = [("b", "a", "prerequisite")]
    html = render_graph_html(nodes, edges)
    assert html.lstrip().startswith("<!DOCTYPE html>")
    assert "Техника А" in html and "Техника Б" in html
    assert "<svg" in html
    assert "http://" not in html.replace("http://www.w3.org", "")  # без внешних ресурсов, кроме SVG-namespace
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `.venv/Scripts/python.exe -m pytest tests/test_graph_layout.py -v`
Expected: FAIL with "cannot import name 'layer_nodes'".

- [ ] **Step 3: Реализовать layer_nodes и render_graph_html**

В `rag/graph.py` добавить:
```python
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


_EDGE_COLOR = {"prerequisite": "#fbbf24", "next-step": "#38bdf8", "alternative": "#a78bfa"}


def render_graph_html(nodes: list[dict], edges: list[tuple[str, str, str]]) -> str:
    """Самодостаточный HTML с inline SVG. nodes: {slug, technique, level}."""
    import html as _html
    COL_W, ROW_H, NODE_W, NODE_H, MX, MY = 260, 90, 200, 48, 40, 40
    by_level: dict[int, list[dict]] = {}
    for n in nodes:
        by_level.setdefault(n["level"], []).append(n)
    pos: dict[str, tuple[int, int]] = {}
    for lvl, ns in by_level.items():
        # tie-break внутри уровня: по сложности (order), затем по slug (спека, разд. E)
        for i, n in enumerate(sorted(ns, key=lambda x: (x.get("order", 0), x["slug"]))):
            x = MX + lvl * COL_W
            y = MY + i * ROW_H
            pos[n["slug"]] = (x, y)
    width = MX * 2 + (max(by_level) if by_level else 0) * COL_W + NODE_W
    height = MY * 2 + (max((len(v) for v in by_level.values()), default=1) - 1) * ROW_H + NODE_H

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
        if len(label) > 28:
            label = label[:27] + "…"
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
{''.join(svg_edges)}
{''.join(svg_nodes)}
</svg></div>
</body></html>
"""
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `.venv/Scripts/python.exe -m pytest tests/test_graph_layout.py -v`
Expected: PASS (2 теста).

- [ ] **Step 5: Реализовать export_graph.py**

Create `rag/export_graph.py`:
```python
#!/usr/bin/env python3
"""rag/export_graph.py — слой L4: читает узлы и рёбра из Postgres и генерирует
самодостаточный docs/graph.html (inline SVG).

    python rag/export_graph.py            # -> docs/graph.html
Зависит от: rag/graph.py, rag/common.py; БД с заполненными pattern_cards/technique_edges.
"""
from __future__ import annotations
import os

from graph import layer_nodes, render_graph_html
from common import connect

OUT = os.path.join("docs", "graph.html")


def main() -> int:
    con = connect(); cur = con.cursor()
    cur.execute("SELECT id, technique, rating_min FROM pattern_cards")
    cards = cur.fetchall()
    cur.execute("SELECT src, dst, edge_type FROM technique_edges")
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
```

- [ ] **Step 6: Сгенерировать docs/graph.html**

Run (env с PG_DSN):
```bash
.venv/Scripts/python.exe rag/export_graph.py
```
Expected: `граф визуализирован: 4 узлов, N рёбер -> docs/graph.html`. Открыть файл в браузере — видны 4 узла по уровням, рёбра трёх цветов, легенда.

- [ ] **Step 7: Обновить docs/index.html (статус L4 + карта файлов)**

В `docs/index.html`:
1. У слоя L4 заменить бейдж `<span class="badge b-todo">TODO · вторая волна</span>` на `<span class="badge b-done">готово</span>` и в `.lbody` добавить пункт со ссылкой:
```html
<li>Граф собран в Postgres (<span class="mono">technique_edges</span>), визуализация — <a href="graph.html">graph.html</a>; <span class="mono">recommend()</span> отдаёт <span class="mono">next_techniques</span>.</li>
```
2. В карту файлов (`section#map`, блок `rag/`) добавить строки:
```
│   ├── build_graph.py · export_graph.py   <span class="c"># L4: граф техник + визуализация</span>
│   └── graph.py        <span class="c"># L4: чистые функции графа</span>
```
и в блок `docs/` добавить `graph.html  <span class="c"># L4: визуализация графа техник</span>`.

- [ ] **Step 8: Прогнать весь тест-сьют**

Run: `.venv/Scripts/python.exe -m pytest tests/ -v`
Expected: все тесты PASS (backfill, extract, validate, build_graph CLI, layout; recommend — PASS при поднятой БД).

- [ ] **Step 9: Commit**

```bash
git add rag/graph.py rag/export_graph.py docs/graph.html docs/index.html tests/test_graph_layout.py
git commit -m "feat(l4): раскладка и визуализация графа docs/graph.html + статус L4"
```

---

## Финальная проверка и PR

- [ ] **Прогнать всё:** `.venv/Scripts/python.exe -m pytest tests/ -v` — зелено.
- [ ] **Идемпотентность:** повторно `build_graph.py` и `export_graph.py` — тот же результат, без ошибок.
- [ ] **Артефакты вне git:** убедиться, что `corpus/*.sqlite`, `.env`, `.venv/`, `data/` не в индексе (`git status`).
- [ ] **Push + PR:** `git push -u origin l4-technique-graph` и `gh pr create --base main` с описанием реализованного L4 (по спеке `docs/superpowers/specs/2026-06-21-l4-technique-graph-design.md`).

## Замечание по docs/graph.html и git

`docs/graph.html` генерируется из БД, но это часть документации (как `docs/index.html`) — коммитится. При изменении карточек/графа перегенерировать `build_graph.py` → `export_graph.py` и закоммитить обновлённый файл.
