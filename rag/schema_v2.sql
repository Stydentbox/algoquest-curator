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
    -- NB: NOT a GENERATED column — array_to_string is STABLE (not IMMUTABLE), which
    -- Postgres forbids in generated expressions. tsv is computed in the backfill UPSERT
    -- (see curator/backfill.py: tsv_expr) where stable functions are allowed.
    tsv           tsvector
);
CREATE INDEX IF NOT EXISTS cards_tsv_idx ON cards USING GIN (tsv);

CREATE TABLE IF NOT EXISTS embeddings (
    card_id     BIGINT REFERENCES cards(id) ON DELETE CASCADE,
    model_name  TEXT NOT NULL,
    dim         INT  NOT NULL,
    vec         vector,                            -- dim validated in app layer
    PRIMARY KEY (card_id, model_name)
);
