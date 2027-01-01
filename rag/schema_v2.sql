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
    full_text     TEXT,                           -- technique | aliases | tags | «Идея»; текст для реранкера
    when_ru       TEXT,                           -- RU «Когда применять» без разметки
    embed_text    TEXT,                           -- full_text + «Когда применять»; идёт в dense-индекс
    difficulty    INT,
    difficulty_max INT,
    source        TEXT,
    representative_problems TEXT[] DEFAULT '{}', -- задачи-примеры из frontmatter карточки
    -- NB: NOT a GENERATED column — array_to_string is STABLE (not IMMUTABLE), which
    -- Postgres forbids in generated expressions. tsv is computed in the backfill UPSERT
    -- (see curator/backfill.py: tsv_expr) where stable functions are allowed.
    tsv           tsvector
);
ALTER TABLE cards ADD COLUMN IF NOT EXISTS when_ru TEXT, ADD COLUMN IF NOT EXISTS embed_text TEXT;  -- для БД, созданных раньше
CREATE INDEX IF NOT EXISTS cards_tsv_idx ON cards USING GIN (tsv);

-- Граф техник v2: slug-based, без FK (forward-references допустимы).
-- Аналог technique_edges из schema.sql, но не привязан к pattern_cards.
CREATE TABLE IF NOT EXISTS technique_edges_v2 (
    src_slug   TEXT NOT NULL,
    dst_slug   TEXT NOT NULL,
    edge_type  TEXT NOT NULL CHECK (edge_type IN ('prerequisite','next-step','alternative')),
    PRIMARY KEY (src_slug, dst_slug, edge_type)
);
CREATE INDEX IF NOT EXISTS tev2_src_idx ON technique_edges_v2(src_slug);
CREATE INDEX IF NOT EXISTS tev2_dst_idx ON technique_edges_v2(dst_slug);

CREATE TABLE IF NOT EXISTS embeddings (
    card_id     BIGINT REFERENCES cards(id) ON DELETE CASCADE,
    model_name  TEXT NOT NULL,
    dim         INT  NOT NULL,
    vec         vector,                            -- dim validated in app layer
    PRIMARY KEY (card_id, model_name)
);

-- Дополнительные векторы отдельных разделов. Расстояние до карточки = минимум по вектору всей
-- карточки (embeddings) и её разделам, см. curator/retrieval.py: best_vector_sql.
CREATE TABLE IF NOT EXISTS embedding_parts (
    card_id     BIGINT REFERENCES cards(id) ON DELETE CASCADE,
    model_name  TEXT NOT NULL,
    part        TEXT NOT NULL CHECK (part IN ('idea','when')),
    dim         INT  NOT NULL,
    vec         vector NOT NULL,
    PRIMARY KEY (card_id, model_name, part)
);
