"""Embed cards.embed_text per model into embeddings; build a per-model HNSW index."""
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
    cur.execute("SELECT id, coalesce(embed_text, full_text) FROM cards ORDER BY id")
    rows = cur.fetchall()
    n = 0
    for cid, text in rows:
        v = embedder.embed(text or "", is_query=False)
        cur.execute(UPSERT, (cid, embedder.name, len(v), _to_pgvector(v)))
        n += 1
    conn.commit()
    # Per-model partial HNSW (cosine). The column is an unsized `vector`, so the index
    # must pin a dimension via an expression cast (vec::vector(D)); the dense query uses
    # the same cast so the index is usable. D = this model's embedding dim.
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
