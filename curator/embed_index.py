"""Embed each card (embeddings) and its key sections (embedding_parts) per model."""
import re


def _to_pgvector(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


UPSERT = """
INSERT INTO embeddings (card_id, model_name, dim, vec)
VALUES (%s,%s,%s,%s::vector)
ON CONFLICT (card_id, model_name) DO UPDATE SET dim=EXCLUDED.dim, vec=EXCLUDED.vec;
"""


PART_UPSERT = """
INSERT INTO embedding_parts (card_id, model_name, part, dim, vec)
VALUES (%s,%s,%s,%s,%s::vector)
ON CONFLICT (card_id, model_name, part) DO UPDATE SET dim=EXCLUDED.dim, vec=EXCLUDED.vec;
"""


def _part_texts(technique: str, idea_ru: str | None, when_ru: str | None) -> dict[str, str]:
    """Section texts prefixed with the technique name; empty sections get no vector."""
    parts = {"idea": (idea_ru, ". "), "when": (when_ru, "\n")}
    return {name: f"{technique}{sep}{text}" for name, (text, sep) in parts.items() if text}


def index_model(conn, embedder) -> int:
    cur = conn.cursor()
    cur.execute("SELECT id, coalesce(embed_text, full_text), technique, idea_ru, when_ru FROM cards ORDER BY id")
    rows = cur.fetchall()
    n = 0
    for cid, text, technique, idea_ru, when_ru in rows:
        v = embedder.embed(text or "", is_query=False)
        cur.execute(UPSERT, (cid, embedder.name, len(v), _to_pgvector(v)))
        cur.execute("DELETE FROM embedding_parts WHERE card_id=%s AND model_name=%s",
                    (cid, embedder.name))               # раздел могли убрать из карточки
        for part, part_text in _part_texts(technique, idea_ru, when_ru).items():
            pv = embedder.embed(part_text, is_query=False)
            cur.execute(PART_UPSERT, (cid, embedder.name, part, len(pv), _to_pgvector(pv)))
        n += 1
    conn.commit()
    # Per-model partial HNSW (cosine). The column is an unsized `vector`, so the index
    # must pin a dimension via an expression cast (vec::vector(D)). The dense query is an exact
    # scan over sections now (retrieval.py); the index is kept for a future candidate stage. D = this model's embedding dim.
    cur.execute("SELECT max(dim) FROM embeddings WHERE model_name=%s", (embedder.name,))
    dim = cur.fetchone()[0]
    safe = re.sub(r"[^a-z0-9_]", "_", embedder.name.lower())
    cur.execute(
        f"CREATE INDEX IF NOT EXISTS embeddings_hnsw_{safe} ON embeddings "
        f"USING hnsw ((vec::vector({int(dim)})) vector_cosine_ops) WHERE model_name = %s",
        (embedder.name,))
    conn.commit()
    cur.close()
    return n
