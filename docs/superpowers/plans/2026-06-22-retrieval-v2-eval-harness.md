# Retrieval v2 — Eval Harness & Adapters Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the retrieval-v2 evaluation harness run end-to-end on the real DB (dense + sparse + cross-encoder rerank, ablation matrix with bootstrap-CI), with property-tests passing on real queries and gate-tests correctly skipped until a human labels the golden-set.

**Architecture:** Additive schema migration (`cards` + multi-model `embeddings` alongside the untouched `pattern_cards`), a new `curator/` package implementing the ARCHITECTURE.md §5 Protocols (Embedder / SparseRetriever / Reranker / Fuser-via-RRF), wired into the existing `eval_harness.py` ADAPTERS section. Embedder swap = config; reranker is orthogonal (cross-encoder).

**Tech Stack:** Python 3.12/3.13, PostgreSQL + pgvector (Docker, port 5433), Ollama (dense embedders `nomic-embed-text`, `bge-m3`), FlagEmbedding `bge-reranker-v2-m3` (cross-encoder), psycopg2, PyYAML, pytest.

## Global Constraints

- **Config only from env, no hardcoded `localhost`:** `PG_DSN`, `OLLAMA_HOST`, `ACTIVE_EMBED_MODEL`. The new `curator/` package reads exactly these names (existing `rag/` uses `OLLAMA_URL`/`EMBED_MODEL` — do not reuse those in `curator/`).
- **`golden_set.yaml` is a human-owned artifact:** DO NOT edit, annotate, extend, or invent relevance labels. It ships as an unlabeled template (placeholder integer `card_id`s, <30 queries/bucket). Labeling + threshold calibration is a separate human step.
- **Reranker is a cross-encoder** `(query, doc) -> scalar`. FORBIDDEN to use Ollama `/api/embed` (or any bi-encoder) for reranking. Use FlagEmbedding `compute_score` (default) or TEI `/rerank` (alternative). See Risk R1.
- **No green-by-weakening:** never hardcode test passes or loosen assertions to go green. Gate/regression tests with `FLOOR = -1` and placeholder golden data are the EXPECTED state — they must `skip`, not pass vacuously.
- **Additive migration:** the existing `pattern_cards` + `technique_edges` schema and the 15 passing tests in `tests/` must keep working untouched. The v2 `cards`/`embeddings` tables are added alongside.
- **psycopg2, not psycopg3:** the stub comments in `eval_harness.py`/`ARCHITECTURE.md` use psycopg3 `conn.execute(...)`; the repo ships `psycopg2-binary`. All adapters use the psycopg2 cursor API (`cur = conn.cursor(); cur.execute(...); cur.fetchall()`).

## Assumptions (verified against the repo on 2026-06-22)

- **A1 — Tables `cards`/`embeddings` do NOT exist.** DB has `pattern_cards` (text-slug PK, inline `vector(768)`) + `technique_edges` (`rag/schema.sql`). → **Migration is Task 1**, additive.
- **A2 — No HNSW index for the active model exists** (no `embeddings` table yet). → created per-model in Task 4.
- **A3 — `golden_set.yaml` is unlabeled** (placeholder ids 101/130/220/300/510…, 1–2 queries/bucket). The harness runs end-to-end and PRINTS the ablation matrix, but nDCG/Recall ≈ 0 until a human labels it. This is expected; do not "fix" it by labeling.
- **A4 — Corpus is RU-primary.** Each card's «Идея» section is already Russian, `aliases` already carry EN+RU terms. So `cards.idea_ru` = the «Идея» section verbatim; the qwen-generated RU-summary enrichment (ARCHITECTURE §2) is for EN-first corpora and is OUT OF SCOPE here. `cards.idea` (EN) is left empty/optional.
- **A5 — psycopg2** is the DB driver (`requirements.txt`).
- **A6 — Reranker backend = FlagEmbedding `bge-reranker-v2-m3`** (self-contained, no extra service). TEI `/rerank` is the documented alternative. See Risk R1.
- **A7 — `ACTIVE_EMBED_MODEL = bge-m3`** (1024-dim, 8192-token window, strong cross-lingual), with `nomic-embed-text` kept as the baseline ablation config. See Risk R2.
- **A8 — Slug↔id:** `cards.id` is `BIGSERIAL` (integer, matching `golden_set`'s integer ids); a `slug TEXT UNIQUE` column maps back to `cards/*.md` filenames for idempotent backfill.

## Risks (decide-and-flag, per spec)

- **R1 (reranker dependency):** FlagEmbedding pulls `torch` + the `bge-reranker-v2-m3` weights (~2 GB, HuggingFace auto-download, not Ollama). On CPU the latency property test (`LATENCY_P95_BUDGET_S`) may breach budget; GPU strongly recommended (the CI runner is `[self-hosted, gpu]`). Mitigation/alternative: TEI `/rerank` server (`text-embeddings-inference`) behind the same `Reranker` Protocol — swappable without touching the harness.
- **R2 (active embedder):** `bge-m3` is ~2.2 GB (`ollama pull bge-m3`); needs GPU for low latency. `embeddings.vec` is an unsized `vector` with app-level `dim` validation, so 1024-dim `bge-m3` and 768-dim `nomic` coexist without a schema change.
- **R3 (latency budget on CPU):** `LATENCY_P95_BUDGET_S` is calibrated from a measured baseline p95 (the test's own docstring invites this). It is set from a real measurement with a documented margin — never inflated to force green.

## Required setup commands

```bash
# Ollama dense embedders (OLLAMA_HOST must point at the running daemon)
ollama pull bge-m3                 # ACTIVE_EMBED_MODEL (1024-dim, 8192 window)
ollama pull nomic-embed-text       # baseline ablation config (already present)
# Reranker weights auto-download on first FlagEmbedding use (no ollama):
#   BAAI/bge-reranker-v2-m3  (~2GB, via huggingface_hub)

# Python deps (added in Task 10)
pip install -r requirements.txt    # adds: FlagEmbedding, pyyaml (psycopg2-binary already present)

# Environment (no hardcoded localhost anywhere in code)
export PG_DSN="postgresql://curator:...@<host>:5433/algoquest"
export OLLAMA_HOST="http://<host>:11434"
export ACTIVE_EMBED_MODEL="bge-m3"
```

## File Structure

- `rag/schema_v2.sql` — **new.** `cards` + `embeddings` DDL (additive; idempotent `IF NOT EXISTS`).
- `curator/__init__.py` — **new.** Package marker + Protocol re-exports.
- `curator/config.py` — **new.** Env-only config (`PG_DSN`, `OLLAMA_HOST`, `ACTIVE_EMBED_MODEL`); fail-fast if unset.
- `curator/db.py` — **new.** psycopg2 connection helper (reads `PG_DSN`).
- `curator/embedder.py` — **new.** `OllamaEmbedder` (Embedder Protocol): `/api/embed`, `is_query` prefix rules, dim validation.
- `curator/reranker.py` — **new.** `FlagReranker` (Reranker Protocol): cross-encoder `compute_score`. NEVER `/api/embed`.
- `curator/retrieval.py` — **new.** `dense_fn_factory`, `sparse_fn_factory`, `rerank_fn_factory` (psycopg2).
- `curator/backfill.py` — **new.** `cards/*.md` → `cards` table (full_text bilingual, idea_ru = «Идея»).
- `curator/embed_index.py` — **new.** Embed `cards.full_text` per model → `embeddings`; build per-model HNSW.
- `eval_harness.py` — **modify** ADAPTERS section + `__main__` only (metrics/RRF/CI core untouched).
- `test_retrieval.py` — **modify** `pipeline` fixture + make property tests label-independent; gate tests stay skipped.
- `tests/test_curator_*.py` — **new.** Unit/integration tests for the curator package.
- `.github/workflows/retrieval-eval.yml` — **move** from repo-root `retrieval-eval.yml`; fix paths.
- `requirements.txt` — **modify.** Add reranker + yaml deps.

---

### Task 1: Additive schema — `cards` + `embeddings`

**Files:**
- Create: `rag/schema_v2.sql`
- Test: `tests/test_schema_v2.py`

**Interfaces:**
- Produces: tables `cards(id BIGSERIAL PK, slug TEXT UNIQUE, technique, technique_ru, aliases TEXT[], tags TEXT[], idea, idea_ru, full_text, difficulty INT, source, tsv GENERATED)`, `embeddings(card_id BIGINT FK, model_name TEXT, dim INT, vec vector, PK(card_id,model_name))`. `cards.id` is the integer `card_id` used everywhere downstream.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_schema_v2.py
import os, psycopg2, pytest

pytestmark = pytest.mark.skipif(not os.environ.get("PG_DSN"), reason="нужна поднятая БД (PG_DSN)")

def _cols(cur, table):
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name=%s", (table,))
    return {r[0] for r in cur.fetchall()}

def test_v2_tables_and_tsv_exist():
    con = psycopg2.connect(os.environ["PG_DSN"]); cur = con.cursor()
    cur.execute(open("rag/schema_v2.sql", encoding="utf-8").read()); con.commit()
    assert {"id","slug","technique","technique_ru","aliases","idea_ru","full_text","tsv"} <= _cols(cur, "cards")
    assert {"card_id","model_name","dim","vec"} <= _cols(cur, "embeddings")
    # tsv is a generated tsvector column
    cur.execute("SELECT data_type FROM information_schema.columns WHERE table_name='cards' AND column_name='tsv'")
    assert cur.fetchone()[0] == "tsvector"
    cur.close(); con.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_schema_v2.py -v`
Expected: FAIL — `rag/schema_v2.sql` does not exist (FileNotFoundError) / tables missing.

- [ ] **Step 3: Write `rag/schema_v2.sql`**

```sql
-- rag/schema_v2.sql — retrieval v2 storage (ADDITIVE; pattern_cards stays untouched).
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS cards (
    id            BIGSERIAL PRIMARY KEY,
    slug          TEXT UNIQUE NOT NULL,          -- maps back to cards/<slug>.md (idempotent backfill)
    technique     TEXT NOT NULL,                 -- RU-primary technique name
    technique_ru  TEXT,                          -- explicit RU name (= technique for RU corpus)
    aliases       TEXT[] DEFAULT '{}',           -- EN + RU aliases
    tags          TEXT[] DEFAULT '{}',
    idea          TEXT,                           -- EN idea (optional; empty for RU corpus)
    idea_ru       TEXT,                           -- RU «Идея» section
    full_text     TEXT,                           -- what actually gets embedded/indexed
    difficulty    INT,
    source        TEXT,
    tsv           tsvector GENERATED ALWAYS AS (
                      setweight(to_tsvector('simple',
                          coalesce(technique,'')||' '||coalesce(technique_ru,'')||' '||
                          array_to_string(aliases,' ')), 'A') ||
                      setweight(to_tsvector('russian', coalesce(idea_ru,'')), 'B') ||
                      setweight(to_tsvector('english', coalesce(idea,'')),    'B')
                  ) STORED
);
CREATE INDEX IF NOT EXISTS cards_tsv_idx ON cards USING GIN (tsv);

CREATE TABLE IF NOT EXISTS embeddings (
    card_id     BIGINT REFERENCES cards(id) ON DELETE CASCADE,
    model_name  TEXT NOT NULL,
    dim         INT  NOT NULL,
    vec         vector,                            -- dim validated in app layer
    PRIMARY KEY (card_id, model_name)
);
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_schema_v2.py -v` (with `PG_DSN` exported)
Expected: PASS.

- [ ] **Step 5: Apply to the real DB and confirm the 15 existing tests still pass**

Run:
```bash
psql "$PG_DSN" -f rag/schema_v2.sql
python -m pytest tests/ -q     # expect 15 passed (existing) + new schema test
```
Expected: existing suite unaffected (additive).

- [ ] **Step 6: Commit**

```bash
git add rag/schema_v2.sql tests/test_schema_v2.py
git commit -m "feat(retrieval-v2): additive cards+embeddings schema with bilingual tsv"
```

---

### Task 2: Backfill `cards/*.md` → `cards` table

**Files:**
- Create: `curator/__init__.py`, `curator/config.py`, `curator/db.py`, `curator/backfill.py`
- Test: `tests/test_curator_backfill.py`

**Interfaces:**
- Consumes: `rag/common.parse_card(path) -> {"frontmatter": {...}, "body": str}` (existing).
- Produces: `curator.config.settings()` (env), `curator.db.connect()` (psycopg2), `curator.backfill.backfill(conn) -> int` (rows upserted), and the populated `cards` table keyed by integer `id` with `slug` unique.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_curator_backfill.py
import os, psycopg2, pytest
pytestmark = pytest.mark.skipif(not os.environ.get("PG_DSN"), reason="нужна поднятая БД (PG_DSN)")

def test_backfill_populates_cards():
    from curator.backfill import backfill
    con = psycopg2.connect(os.environ["PG_DSN"]); cur = con.cursor()
    cur.execute(open("rag/schema_v2.sql", encoding="utf-8").read()); con.commit()
    n = backfill(con)
    assert n >= 47
    cur.execute("SELECT count(*) FROM cards WHERE full_text IS NULL OR full_text=''")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT slug FROM cards WHERE slug='lca-binary-lifting'")
    assert cur.fetchone() is not None
    # idempotent: second run does not duplicate
    assert backfill(con) == n
    cur.execute("SELECT count(*) FROM cards"); assert cur.fetchone()[0] == n
    cur.close(); con.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_curator_backfill.py -v`
Expected: FAIL — `curator` package does not exist (ImportError).

- [ ] **Step 3: Create the package scaffolding**

```python
# curator/__init__.py
"""curator — retrieval v2 package (env-config, embedder/reranker/retrieval adapters)."""
```

```python
# curator/config.py
import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    pg_dsn: str
    ollama_host: str
    active_embed_model: str

def settings() -> Settings:
    missing = [k for k in ("PG_DSN", "OLLAMA_HOST", "ACTIVE_EMBED_MODEL") if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"unset env: {', '.join(missing)} (no hardcoded defaults by design)")
    return Settings(os.environ["PG_DSN"], os.environ["OLLAMA_HOST"], os.environ["ACTIVE_EMBED_MODEL"])
```

```python
# curator/db.py
import os
import psycopg2

def connect():
    dsn = os.environ.get("PG_DSN")
    if not dsn:
        raise RuntimeError("PG_DSN unset")
    return psycopg2.connect(dsn)
```

- [ ] **Step 4: Write `curator/backfill.py`**

```python
# curator/backfill.py
"""Backfill cards/*.md -> cards table. RU-primary: idea_ru = «Идея» section, idea left empty."""
import glob, os, re, sys
sys.path.insert(0, "rag")
from common import parse_card  # reuse existing parser

def _section(body: str, title: str) -> str:
    m = re.search(rf"^##\s+{re.escape(title)}\s*\n(.*?)(?=^##\s|\Z)", body, re.S | re.M)
    return m.group(1).strip() if m else ""

def compose_full_text(fm: dict, idea_ru: str) -> str:
    # bilingual, RU first (matters for small-window models): technique | aliases | idea_ru
    parts = [str(fm.get("technique", "")), " ".join(fm.get("aliases", []) or []),
             " ".join(fm.get("tags", []) or []), idea_ru]
    return "\n".join(p for p in parts if p).strip()

UPSERT = """
INSERT INTO cards (slug, technique, technique_ru, aliases, tags, idea, idea_ru, full_text, difficulty, source)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
ON CONFLICT (slug) DO UPDATE SET
  technique=EXCLUDED.technique, technique_ru=EXCLUDED.technique_ru, aliases=EXCLUDED.aliases,
  tags=EXCLUDED.tags, idea=EXCLUDED.idea, idea_ru=EXCLUDED.idea_ru, full_text=EXCLUDED.full_text,
  difficulty=EXCLUDED.difficulty, source=EXCLUDED.source;
"""

def backfill(conn) -> int:
    cur = conn.cursor(); n = 0
    for path in sorted(glob.glob("cards/*.md")):
        slug = os.path.splitext(os.path.basename(path))[0]
        if slug.startswith("_"):
            continue
        card = parse_card(path); fm = card["frontmatter"]; body = card["body"]
        idea_ru = _section(body, "Идея")
        rng = fm.get("difficulty_range") or [None, None]
        cur.execute(UPSERT, (
            slug, fm.get("technique"), fm.get("technique"), fm.get("aliases") or [],
            fm.get("tags") or [], "", idea_ru, compose_full_text(fm, idea_ru),
            rng[0], fm.get("source"),
        ))
        n += 1
    conn.commit(); cur.close()
    return n

if __name__ == "__main__":
    from db import connect  # type: ignore
    print(f"backfilled {backfill(connect())} cards")
```

- [ ] **Step 5: Run test to verify it passes**

Run: `python -m pytest tests/test_curator_backfill.py -v`
Expected: PASS (≥47 cards, no empty full_text, idempotent).

- [ ] **Step 6: Commit**

```bash
git add curator/__init__.py curator/config.py curator/db.py curator/backfill.py tests/test_curator_backfill.py
git commit -m "feat(retrieval-v2): curator package + cards backfill (RU-primary full_text)"
```

---

### Task 3: Embedder adapter (`OllamaEmbedder`)

**Files:**
- Create: `curator/embedder.py`
- Test: `tests/test_curator_embedder.py`

**Interfaces:**
- Produces: `OllamaEmbedder(model: str, host: str | None = None)` with `.name: str`, `.dim: int` (lazy, set after first embed), and `.embed(text: str, *, is_query: bool) -> list[float]`. Prefix rule: models whose name contains `e5`/`qwen` get `"query: "`/`"passage: "`; `bge-m3`/`nomic` get no prefix.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_curator_embedder.py
import os, pytest
HAS_OLLAMA = bool(os.environ.get("OLLAMA_HOST"))

def test_prefix_rules_pure():
    from curator.embedder import _prefix
    assert _prefix("multilingual-e5-base", is_query=True) == "query: "
    assert _prefix("multilingual-e5-base", is_query=False) == "passage: "
    assert _prefix("bge-m3", is_query=True) == ""
    assert _prefix("nomic-embed-text", is_query=False) == ""

@pytest.mark.skipif(not (HAS_OLLAMA and os.environ.get("ACTIVE_EMBED_MODEL")), reason="нужен живой Ollama + модель")
def test_embed_returns_vector():
    from curator.embedder import OllamaEmbedder
    e = OllamaEmbedder(os.environ["ACTIVE_EMBED_MODEL"])
    v = e.embed("наименьший общий предок", is_query=True)
    assert isinstance(v, list) and len(v) == e.dim and all(isinstance(x, float) for x in v)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_curator_embedder.py::test_prefix_rules_pure -v`
Expected: FAIL — `curator.embedder` missing.

- [ ] **Step 3: Write `curator/embedder.py`**

```python
# curator/embedder.py
import os, json, urllib.request

def _prefix(model: str, *, is_query: bool) -> str:
    m = model.lower()
    if "e5" in m or "qwen" in m:
        return "query: " if is_query else "passage: "
    return ""  # bge-m3, nomic: no instruction prefix

class OllamaEmbedder:
    def __init__(self, model: str, host: str | None = None):
        self.name = model
        self._host = (host or os.environ.get("OLLAMA_HOST") or "").rstrip("/")
        if not self._host:
            raise RuntimeError("OLLAMA_HOST unset")
        self.dim: int | None = None

    def embed(self, text: str, *, is_query: bool) -> list[float]:
        payload = json.dumps({"model": self.name, "input": _prefix(self.name, is_query=is_query) + text}).encode()
        req = urllib.request.Request(f"{self._host}/api/embed", data=payload,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read())
        vec = (data.get("embeddings") or [None])[0]
        if not vec:
            raise RuntimeError(f"empty embedding from {self.name}")
        if self.dim is None:
            self.dim = len(vec)
        elif len(vec) != self.dim:
            raise RuntimeError(f"dim drift: {len(vec)} != {self.dim}")
        return [float(x) for x in vec]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_curator_embedder.py -v`
Expected: `test_prefix_rules_pure` PASS; `test_embed_returns_vector` PASS if Ollama+model up, else SKIP.

- [ ] **Step 5: Commit**

```bash
git add curator/embedder.py tests/test_curator_embedder.py
git commit -m "feat(retrieval-v2): OllamaEmbedder adapter with query/passage prefix rules"
```

---

### Task 4: Embed-index backfill → `embeddings` + per-model HNSW

**Files:**
- Create: `curator/embed_index.py`
- Test: `tests/test_curator_embed_index.py`

**Interfaces:**
- Consumes: `OllamaEmbedder` (Task 3), populated `cards` (Task 2).
- Produces: `curator.embed_index.index_model(conn, embedder) -> int` (rows written) and a per-model partial HNSW index `embeddings_hnsw_<model>`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_curator_embed_index.py
import os, psycopg2, pytest
pytestmark = pytest.mark.skipif(
    not (os.environ.get("PG_DSN") and os.environ.get("OLLAMA_HOST") and os.environ.get("ACTIVE_EMBED_MODEL")),
    reason="нужны БД + Ollama + ACTIVE_EMBED_MODEL")

def test_index_model_fills_embeddings():
    from curator.embedder import OllamaEmbedder
    from curator.embed_index import index_model
    from curator.backfill import backfill
    con = psycopg2.connect(os.environ["PG_DSN"]); cur = con.cursor()
    cur.execute(open("rag/schema_v2.sql", encoding="utf-8").read()); con.commit()
    ncards = backfill(con)
    model = os.environ["ACTIVE_EMBED_MODEL"]
    n = index_model(con, OllamaEmbedder(model))
    assert n == ncards
    cur.execute("SELECT count(*), max(dim) FROM embeddings WHERE model_name=%s", (model,))
    cnt, dim = cur.fetchone()
    assert cnt == ncards and dim > 0
    cur.close(); con.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_curator_embed_index.py -v`
Expected: FAIL — `curator.embed_index` missing.

- [ ] **Step 3: Write `curator/embed_index.py`**

```python
# curator/embed_index.py
"""Embed cards.full_text per model into embeddings; build a per-model HNSW index."""
import re

def _to_pgvector(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"

UPSERT = """
INSERT INTO embeddings (card_id, model_name, dim, vec)
VALUES (%s,%s,%s,%s::vector)
ON CONFLICT (card_id, model_name) DO UPDATE SET dim=EXCLUDED.dim, vec=EXCLUDED.vec;
"""

def index_model(conn, embedder) -> int:
    cur = conn.cursor()
    cur.execute("SELECT id, full_text FROM cards ORDER BY id")
    rows = cur.fetchall(); n = 0
    for cid, full_text in rows:
        v = embedder.embed(full_text or "", is_query=False)
        cur.execute(UPSERT, (cid, embedder.name, len(v), _to_pgvector(v)))
        n += 1
    conn.commit()
    # per-model partial HNSW (cosine). Index name must be a safe identifier.
    safe = re.sub(r"[^a-z0-9_]", "_", embedder.name.lower())
    cur.execute(
        f"CREATE INDEX IF NOT EXISTS embeddings_hnsw_{safe} ON embeddings "
        f"USING hnsw (vec vector_cosine_ops) WHERE model_name = %s", (embedder.name,))
    conn.commit(); cur.close()
    return n
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_curator_embed_index.py -v` (DB + Ollama + `bge-m3` up)
Expected: PASS (`embeddings` rows == cards, dim == 1024 for bge-m3).

- [ ] **Step 5: Index both models for the ablation**

Run:
```bash
ACTIVE_EMBED_MODEL=bge-m3 python -c "from curator.db import connect; from curator.embedder import OllamaEmbedder; from curator.embed_index import index_model; print(index_model(connect(), OllamaEmbedder('bge-m3')))"
python -c "from curator.db import connect; from curator.embedder import OllamaEmbedder; from curator.embed_index import index_model; print(index_model(connect(), OllamaEmbedder('nomic-embed-text')))"
```
Expected: both print the card count; two per-model HNSW indexes exist.

- [ ] **Step 6: Commit**

```bash
git add curator/embed_index.py tests/test_curator_embed_index.py
git commit -m "feat(retrieval-v2): multi-model embed index + per-model HNSW"
```

---

### Task 5: Dense + sparse retrieval adapters

**Files:**
- Create: `curator/retrieval.py`
- Test: `tests/test_curator_retrieval.py`

**Interfaces:**
- Consumes: `OllamaEmbedder`, populated `embeddings`/`cards`.
- Produces: `dense_fn_factory(conn, embedder) -> (query:str, k:int)->list[int]`, `sparse_fn_factory(conn) -> (query:str, k:int)->list[int]`. Both return ranked integer `card_id`s.

- [ ] **Step 1: Write the failing test (real DB, label-independent)**

```python
# tests/test_curator_retrieval.py
import os, psycopg2, pytest
LIVE = os.environ.get("PG_DSN") and os.environ.get("OLLAMA_HOST") and os.environ.get("ACTIVE_EMBED_MODEL")
pytestmark = pytest.mark.skipif(not LIVE, reason="нужны БД + Ollama + ACTIVE_EMBED_MODEL")

def _slug_id(cur, slug):
    cur.execute("SELECT id FROM cards WHERE slug=%s", (slug,)); return cur.fetchone()[0]

def test_sparse_matches_ru_name():
    from curator.retrieval import sparse_fn_factory
    con = psycopg2.connect(os.environ["PG_DSN"]); cur = con.cursor()
    sparse = sparse_fn_factory(con)
    ids = sparse("Манакер палиндром", 20)
    assert _slug_id(cur, "manacher-palindromes") in ids   # RU name hits via tsv arm
    cur.close(); con.close()

def test_dense_returns_ranked_ints():
    from curator.retrieval import dense_fn_factory
    from curator.embedder import OllamaEmbedder
    con = psycopg2.connect(os.environ["PG_DSN"])
    dense = dense_fn_factory(con, OllamaEmbedder(os.environ["ACTIVE_EMBED_MODEL"]))
    ids = dense("двоичные подъёмы k-й предок", 10)
    assert ids and all(isinstance(i, int) for i in ids) and len(ids) <= 10
    con.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_curator_retrieval.py -v`
Expected: FAIL — `curator.retrieval` missing.

- [ ] **Step 3: Write `curator/retrieval.py`**

```python
# curator/retrieval.py
def _to_pgvector(vec):
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"

def dense_fn_factory(conn, embedder):
    model = embedder.name
    def dense_fn(query: str, k: int):
        v = _to_pgvector(embedder.embed(query, is_query=True))
        cur = conn.cursor()
        cur.execute(
            "SELECT card_id FROM embeddings WHERE model_name=%s "
            "ORDER BY vec <=> %s::vector LIMIT %s", (model, v, k))
        out = [r[0] for r in cur.fetchall()]; cur.close()
        return out
    return dense_fn

def sparse_fn_factory(conn):
    def sparse_fn(query: str, k: int):
        cur = conn.cursor()
        cur.execute(
            "SELECT id FROM cards WHERE tsv @@ websearch_to_tsquery('simple', %s) "
            "ORDER BY ts_rank(tsv, websearch_to_tsquery('simple', %s)) DESC LIMIT %s",
            (query, query, k))
        out = [r[0] for r in cur.fetchall()]; cur.close()
        return out
    return sparse_fn
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_curator_retrieval.py -v`
Expected: PASS — sparse hits `manacher-palindromes` by RU name; dense returns ranked ints.

- [ ] **Step 5: Commit**

```bash
git add curator/retrieval.py tests/test_curator_retrieval.py
git commit -m "feat(retrieval-v2): dense (pgvector) + sparse (tsv) retrieval adapters"
```

---

### Task 6: Cross-encoder reranker adapter (`FlagReranker`)

**Files:**
- Create: `curator/reranker.py`
- Modify: `requirements.txt` (FlagEmbedding — also covered in Task 10; add the import-guarded dep here)
- Test: `tests/test_curator_reranker.py`

**Interfaces:**
- Produces: `FlagReranker(model="BAAI/bge-reranker-v2-m3")` with `.score(query: str, docs: list[tuple[int,str]]) -> list[tuple[int,float]]` and `rerank_fn_factory(conn, reranker) -> (query:str, ids:list[int])->list[int]` that fetches `full_text` by id and returns ids sorted by descending cross-encoder score. NEVER uses Ollama `/api/embed`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_curator_reranker.py
import os, pytest
try:
    import FlagEmbedding  # noqa
    HAS_FLAG = True
except Exception:
    HAS_FLAG = False

@pytest.mark.skipif(not HAS_FLAG, reason="FlagEmbedding не установлен (см. requirements.txt / R1)")
def test_reranker_orders_relevant_first():
    from curator.reranker import FlagReranker
    rr = FlagReranker()
    q = "наименьший общий предок двух вершин дерева"
    docs = [(1, "сумма по подмаскам SOS DP биты"), (2, "LCA двоичные подъёмы k-й предок дерево")]
    scored = rr.score(q, docs)
    assert {cid for cid, _ in scored} == {1, 2}
    best = max(scored, key=lambda x: x[1])[0]
    assert best == 2  # relevant doc outranks irrelevant
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_curator_reranker.py -v`
Expected: FAIL — `curator.reranker` missing (or SKIP if FlagEmbedding absent — install it first per Task 10/R1).

- [ ] **Step 3: Write `curator/reranker.py`**

```python
# curator/reranker.py
"""Cross-encoder reranker (bge-reranker-v2-m3). NEVER an embedding/bi-encoder; never Ollama /api/embed."""

class FlagReranker:
    def __init__(self, model: str = "BAAI/bge-reranker-v2-m3", use_fp16: bool = True):
        from FlagEmbedding import FlagReranker as _FR  # lazy: heavy torch import
        self._m = _FR(model, use_fp16=use_fp16)
        self.name = model

    def score(self, query: str, docs: list[tuple[int, str]]) -> list[tuple[int, float]]:
        if not docs:
            return []
        pairs = [[query, text] for _, text in docs]
        raw = self._m.compute_score(pairs, normalize=True)
        scores = raw if isinstance(raw, list) else [raw]
        return [(cid, float(s)) for (cid, _), s in zip(docs, scores)]

def rerank_fn_factory(conn, reranker):
    def rerank_fn(query: str, ids: list[int]):
        if not ids:
            return []
        cur = conn.cursor()
        cur.execute("SELECT id, full_text FROM cards WHERE id = ANY(%s)", (list(ids),))
        text_by_id = {r[0]: r[1] for r in cur.fetchall()}; cur.close()
        docs = [(cid, text_by_id.get(cid, "")) for cid in ids]
        scored = reranker.score(query, docs)
        return [cid for cid, _ in sorted(scored, key=lambda x: -x[1])]
    return rerank_fn
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_curator_reranker.py -v` (FlagEmbedding installed; weights auto-download on first run)
Expected: PASS — relevant doc ranked first.

- [ ] **Step 5: Commit**

```bash
git add curator/reranker.py tests/test_curator_reranker.py
git commit -m "feat(retrieval-v2): FlagEmbedding cross-encoder reranker adapter"
```

---

### Task 7: Wire `eval_harness.py` ADAPTERS + end-to-end ablation

**Files:**
- Modify: `eval_harness.py` (ADAPTERS comment block → real factories; `__main__`). Metrics/RRF/`run_ablation` core unchanged.
- Test: `tests/test_eval_harness_smoke.py`

**Interfaces:**
- Consumes: factories from Tasks 5–6, `curator.config.settings()`.
- Produces: `eval_harness.build_configs() -> tuple[list[PipelineConfig], str]` (configs, baseline name) and a runnable `__main__` that prints the ablation matrix.

- [ ] **Step 1: Write the failing smoke test**

```python
# tests/test_eval_harness_smoke.py
import os, pytest
LIVE = os.environ.get("PG_DSN") and os.environ.get("OLLAMA_HOST") and os.environ.get("ACTIVE_EMBED_MODEL")
pytestmark = pytest.mark.skipif(not LIVE, reason="нужны БД + Ollama + ACTIVE_EMBED_MODEL")

def test_build_configs_and_run(capsys):
    from eval_harness import build_configs, load_golden, run_ablation
    configs, baseline = build_configs()
    assert any(c.name == baseline for c in configs)
    run_ablation(configs, load_golden("golden_set.yaml"), baseline=baseline)  # must not raise
    out = capsys.readouterr().out
    assert "nDCG@10" in out      # matrix printed end-to-end (numbers ~0 on unlabeled golden — expected)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_eval_harness_smoke.py -v`
Expected: FAIL — `build_configs` not defined.

- [ ] **Step 3: Replace the ADAPTERS comment block + `__main__` in `eval_harness.py`**

Replace everything from the `# === ADAPTERS ===` banner to end-of-file with:

```python
# ===========================================================================
# ADAPTERS — wired to curator/ (Ollama dense, pgvector, tsv sparse, bge-reranker)
# ===========================================================================
def build_configs() -> tuple[list["PipelineConfig"], str]:
    """Build the ablation configs from env. Reranker is a cross-encoder (never /api/embed)."""
    from curator.config import settings
    from curator.db import connect
    from curator.embedder import OllamaEmbedder
    from curator.retrieval import dense_fn_factory, sparse_fn_factory
    from curator.reranker import FlagReranker, rerank_fn_factory

    s = settings()
    conn = connect()
    dense_active = dense_fn_factory(conn, OllamaEmbedder(s.active_embed_model))
    dense_nomic  = dense_fn_factory(conn, OllamaEmbedder("nomic-embed-text"))
    sparse       = sparse_fn_factory(conn)
    rerank       = rerank_fn_factory(conn, FlagReranker())

    configs = [
        PipelineConfig("nomic_dense",       dense_fn=dense_nomic),
        PipelineConfig("active_dense",      dense_fn=dense_active),
        PipelineConfig("active_hybrid",     dense_fn=dense_active, sparse_fn=sparse),
        PipelineConfig("active_hybrid_rerank", dense_fn=dense_active, sparse_fn=sparse, rerank_fn=rerank),
    ]
    return configs, "nomic_dense"


if __name__ == "__main__":
    golden = load_golden("golden_set.yaml")
    configs, baseline = build_configs()
    run_ablation(configs, golden, baseline=baseline)
```

- [ ] **Step 4: Run the smoke test**

Run: `python -m pytest tests/test_eval_harness_smoke.py -v`
Expected: PASS — matrix prints; nDCG≈0 on unlabeled golden (expected per A3).

- [ ] **Step 5: Run the harness manually to eyeball the matrix**

Run: `python eval_harness.py`
Expected: prints the `nDCG@10` bucket matrix + bootstrap-CI block, no exceptions.

- [ ] **Step 6: Commit**

```bash
git add eval_harness.py tests/test_eval_harness_smoke.py
git commit -m "feat(retrieval-v2): wire eval_harness adapters; end-to-end ablation runs"
```

---

### Task 8: Make property tests run on real queries; keep gate skipped

**Files:**
- Modify: `test_retrieval.py` (`pipeline` fixture + property tests label-independent; add `_golden_is_labeled` guard).
- Test: this IS the test file; verify by running it.

**Interfaces:**
- Consumes: `build_configs()` (Task 7).
- Produces: a non-`None` `pipeline` fixture (the `active_hybrid_rerank` config) and label-independent property tests.

**Rationale (no weakening):** the template's `test_overlong` mixes a true invariant (no crash / non-empty / bounded degradation) with an **absolute** `nDCG ≥ FLOOR` assertion that requires real labels. With an unlabeled golden that absolute floor can only fail. Absolute nDCG floors are a GATE concern (Task 8 keeps them in the skipped gate). The property test is rewritten to assert the label-free invariant — non-empty, deterministic, and bounded **relative set-overlap** degradation (Jaccard of core vs long result ids). The absolute floor stays, guarded so it only runs once golden is labeled. This makes the test CORRECT, not weaker.

- [ ] **Step 1: Add a labeled-golden guard + wire the fixture**

Replace the `pipeline` fixture and add a helper:

```python
# in test_retrieval.py
@pytest.fixture(scope="session")
def pipeline():
    if not all(os.environ.get(k) for k in ("PG_DSN", "OLLAMA_HOST", "ACTIVE_EMBED_MODEL")):
        return None
    from eval_harness import build_configs
    configs, _ = build_configs()
    return next(c for c in configs if c.name == "active_hybrid_rerank")

def _golden_is_labeled(pipeline, golden) -> bool:
    """True only if golden rel-ids actually resolve in the live pipeline (real card_ids).
    The shipped golden uses placeholder ids → returns False → label-dependent asserts skip."""
    q = next((g for g in golden if g.bucket == "long_ru"), golden[0])
    _, final = pipeline.retrieve(q.text)
    return bool(set(final) & set(q.rel))
```

(Add `import os` at the top of the imports.)

- [ ] **Step 2: Rewrite `test_overlong...` to be label-independent**

```python
def test_overlong_query_does_not_crash_and_degrades_gracefully(pipeline, golden):
    _require(pipeline)
    core = next(q for q in golden if q.bucket == "long_ru")
    bloat = (" Дополнительные пояснения и уточнения к условию задачи." * 400)
    long_text = core.text + bloat

    _, final_core = pipeline.retrieve(core.text)
    _, final_long = pipeline.retrieve(long_text)        # must not raise

    # INVARIANTS (label-free):
    assert final_long, "Пустой результат на длинном запросе"
    if final_core:
        jac = len(set(final_core[:10]) & set(final_long[:10])) / max(1, len(set(final_core[:10]) | set(final_long[:10])))
        assert jac >= (1 - MAX_DEGRADATION), (
            f"Set-overlap core↔long {jac:.0%} < {(1-MAX_DEGRADATION):.0%} — окно эмбеддера/чанкинг под вопросом")

    # ABSOLUTE nDCG floor — only meaningful once golden is labeled (gate concern):
    if _golden_is_labeled(pipeline, golden):
        nd_long = ndcg_at_k(final_long, core.rel, 10)
        assert nd_long >= OVERLONG_NDCG_FLOOR, f"nDCG длинного запроса просел до {nd_long:.3f}"
```

- [ ] **Step 3: Guard the hard-negative gate so it skips (not passes vacuously) on unlabeled golden**

```python
def test_gate_hard_negative_not_dominant(pipeline, golden):
    _require(pipeline)
    if not _golden_is_labeled(pipeline, golden):
        pytest.skip("golden-set не размечен реальными card_id — gate откладывается")
    q = next((g for g in golden if g.qid == HARD_NEG_QID), None)
    if q is None:
        pytest.skip(f"Нет запроса {HARD_NEG_QID} в golden-set")
    _, final = pipeline.retrieve(q.text)
    assert final and final[0] != HARD_NEG_CARD, "Hard-negative dp-foundations снова доминирует"
```

- [ ] **Step 4: Calibrate the latency budget from a real measurement (R3)**

Run `python -m pytest test_retrieval.py::test_latency_budget -v -s` once, read the observed p95 from a temporary `print`, then set `LATENCY_P95_BUDGET_S` to `ceil(observed_p95 * 1.3, 1 decimal)`. Record the measured number in a comment. Do NOT inflate beyond the measured value + margin.

- [ ] **Step 5: Run the property + gate suite**

Run: `python -m pytest test_retrieval.py -v`
Expected: PROPERTY tests (`overlong`, `determinism`, `latency`) **PASS** on the live pipeline; GATE tests (`recall_floor`, `ndcg_floor`) **SKIP** (FLOOR=-1); `hard_negative` **SKIP** (golden unlabeled). Zero failures, zero vacuous passes.

- [ ] **Step 6: Commit**

```bash
git add test_retrieval.py
git commit -m "test(retrieval-v2): live pipeline fixture; label-independent property tests; gates skip until golden labeled"
```

---

### Task 9: Move CI workflow into `.github/workflows/`

**Files:**
- Create: `.github/workflows/retrieval-eval.yml` (moved from repo-root `retrieval-eval.yml`)
- Delete: `retrieval-eval.yml` (root)
- Test: `tests/test_workflow_valid.py`

**Interfaces:**
- Produces: a valid workflow at the GitHub-recognized path, with `paths:` filters matching real files (`curator/**`, `eval_harness.py`, `test_retrieval.py`, `golden_set.yaml`).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_workflow_valid.py
import os, yaml

def test_workflow_in_place_and_valid():
    path = ".github/workflows/retrieval-eval.yml"
    assert os.path.exists(path), "workflow not moved into .github/workflows/"
    assert not os.path.exists("retrieval-eval.yml"), "root copy should be removed"
    wf = yaml.safe_load(open(path, encoding="utf-8"))
    assert wf["name"] == "retrieval-eval"
    paths = wf["on"]["pull_request"]["paths"]
    assert "curator/**" in paths and "eval_harness.py" in paths and "test_retrieval.py" in paths
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_workflow_valid.py -v`
Expected: FAIL — file not at `.github/workflows/`.

- [ ] **Step 3: Move the file and confirm `paths:` are correct**

```bash
mkdir -p .github/workflows
git mv retrieval-eval.yml .github/workflows/retrieval-eval.yml
```
Confirm the `paths:` block already lists `curator/**`, `eval_harness.py`, `test_retrieval.py`, `golden_set.yaml` (it does — no edit needed). Leave the leading `# .github/workflows/retrieval-eval.yml` comment.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_workflow_valid.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add -A .github/workflows/retrieval-eval.yml tests/test_workflow_valid.py
git commit -m "ci(retrieval-v2): move retrieval-eval workflow into .github/workflows/"
```

---

### Task 10: Dependencies + run docs

**Files:**
- Modify: `requirements.txt`
- Create: `curator/README.md`
- Test: `tests/test_requirements.py`

**Interfaces:**
- Produces: pinned reranker dep; a short runbook (env vars + `ollama pull` list + index/eval commands).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_requirements.py
def test_reranker_dep_declared():
    req = open("requirements.txt", encoding="utf-8").read().lower()
    assert "flagembedding" in req
    assert "pyyaml" in req  # eval harness
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_requirements.py -v`
Expected: FAIL — `flagembedding` not in requirements.

- [ ] **Step 3: Add deps to `requirements.txt`**

Append:
```
# Retrieval v2 — cross-encoder reranker (heavy: pulls torch + ~2GB weights; GPU recommended — see R1)
FlagEmbedding>=1.2
```
(PyYAML and psycopg2-binary are already present.)

- [ ] **Step 4: Write `curator/README.md`**

```markdown
# curator — retrieval v2

Env (no hardcoded localhost): `PG_DSN`, `OLLAMA_HOST`, `ACTIVE_EMBED_MODEL`.

Required models:
- `ollama pull bge-m3`            # ACTIVE_EMBED_MODEL (1024-dim, multilingual)
- `ollama pull nomic-embed-text`  # baseline ablation
- reranker `BAAI/bge-reranker-v2-m3` auto-downloads via FlagEmbedding (not ollama).

Bring-up:
    psql "$PG_DSN" -f rag/schema_v2.sql
    python -m curator.backfill                                  # cards/*.md -> cards
    python -c "from curator.db import connect; from curator.embedder import OllamaEmbedder; \
               from curator.embed_index import index_model; index_model(connect(), OllamaEmbedder('bge-m3'))"
    python eval_harness.py                                      # prints ablation matrix
    pytest test_retrieval.py -v                                 # property pass, gate skip

Golden-set (`golden_set.yaml`) is human-labeled — do NOT auto-fill. Gate thresholds (`FLOOR`)
stay -1 (skip) until a human labels ≥30 queries/bucket and calibrates from a baseline run.
```

- [ ] **Step 5: Run test to verify it passes**

Run: `python -m pytest tests/test_requirements.py -v`
Expected: PASS.

- [ ] **Step 6: Full suite + commit**

```bash
python -m pytest tests/ test_retrieval.py -q   # existing 15 + new curator tests pass/skip; no failures
git add requirements.txt curator/README.md tests/test_requirements.py
git commit -m "build(retrieval-v2): add reranker dep + curator runbook"
```

---

## Definition of Done (this plan)

- Adapters implemented (`curator/` Embedder, dense, sparse, cross-encoder reranker) behind ARCHITECTURE §5 Protocols.
- `python eval_harness.py` runs end-to-end on the real DB and prints the ablation matrix + bootstrap-CI (numbers ≈0 until golden is labeled — expected).
- `pytest test_retrieval.py` → property tests (overlong/determinism/latency) PASS on real queries; gate tests SKIP (FLOOR=-1 and unlabeled golden); nothing passes vacuously.
- Existing `tests/` (15) still pass (additive migration).
- `golden_set.yaml` untouched. Workflow lives in `.github/workflows/`.

**NOT done / explicitly deferred (human/next decision):** labeling `golden_set.yaml` (≥30/bucket), calibrating `FLOOR`s from a baseline, adopting `bge-m3` as production `ACTIVE_EMBED_MODEL` in `.env`, and the optional qwen `idea_ru` enrichment (only needed if an EN-first corpus is added).

## Self-Review

- **Spec coverage:** env-only config ✓ (Task 2/Global); golden not labeled ✓ (A3, Tasks 7–8); reranker = cross-encoder, never `/api/embed` ✓ (Task 6); migration-first assumption fixed ✓ (A1, Task 1); required `ollama pull` listed ✓ (setup, Task 10); workflow moved ✓ (Task 9); property pass / gate skip ✓ (Task 8); no green-by-weakening ✓ (Task 8 rationale); ablation matrix end-to-end ✓ (Task 7).
- **Placeholder scan:** none — every step has real code/commands.
- **Type consistency:** `card_id` is `int` end-to-end (`cards.id BIGSERIAL`); `dense_fn`/`sparse_fn`: `(str,int)->list[int]`; `rerank_fn`: `(str,list[int])->list[int]`; `Reranker.score`: `(str,list[tuple[int,str]])->list[tuple[int,float]]`; `Embedder.embed(text,*,is_query)->list[float]` — consistent with `eval_harness.PipelineConfig` and ARCHITECTURE §5.
