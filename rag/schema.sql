-- rag/schema.sql — хранилище эмбеддингов карточек приёмов (слой L3)
-- Размерность 768 рассчитана на nomic-embed-text. Сменишь модель эмбеддера —
-- поменяй размерность здесь и EMBED_DIM в окружении.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS pattern_cards (
    id                      text PRIMARY KEY,   -- slug = имя файла карточки
    technique               text,
    aliases                 text[],
    tags                    text[],
    rating_min              int,
    rating_max              int,
    representative_problems  text[],
    source                  text,
    license                 text,
    path                    text,
    content                 text,               -- текст, который реально эмбеддился
    embedding               vector(768),
    updated_at              timestamptz DEFAULT now()
);

-- Поиск по косинусной близости. HNSW требует pgvector >= 0.5.0.
-- Если версия старее — заменить на:
--   CREATE INDEX ... USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
CREATE INDEX IF NOT EXISTS idx_cards_embedding
    ON pattern_cards USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_cards_tags
    ON pattern_cards USING gin (tags);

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
