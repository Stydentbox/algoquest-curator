def _to_pgvector(vec):
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def dense_fn_factory(conn, embedder):
    model = embedder.name

    def dense_fn(query: str, k: int):
        vec = embedder.embed(query, is_query=True)   # sets embedder.dim
        d = int(embedder.dim)
        lit = _to_pgvector(vec)
        cur = conn.cursor()
        # Order by the SAME dimension-cast the per-model HNSW index was built on
        # (vec is an unsized vector column — see curator/embed_index.py).
        cur.execute(
            f"SELECT card_id FROM embeddings WHERE model_name=%s "
            f"ORDER BY vec::vector({d}) <=> %s::vector({d}) LIMIT %s", (model, lit, k))
        out = [r[0] for r in cur.fetchall()]
        cur.close()
        return out

    return dense_fn


def sparse_fn_factory(conn):
    def sparse_fn(query: str, k: int):
        cur = conn.cursor()
        cur.execute(
            "SELECT id FROM cards WHERE tsv @@ websearch_to_tsquery('simple', %s) "
            "ORDER BY ts_rank(tsv, websearch_to_tsquery('simple', %s)) DESC LIMIT %s",
            (query, query, k))
        out = [r[0] for r in cur.fetchall()]
        cur.close()
        return out

    return sparse_fn
