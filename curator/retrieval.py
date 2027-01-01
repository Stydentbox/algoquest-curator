def _to_pgvector(vec):
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def best_vector_sql(dim: int) -> str:
    """Subquery (card_id, dist): cosine distance to the nearest vector of each card.

    A card has one whole-card vector and one per key section; a query usually matches one
    section, so the nearest vector ranks better than the whole-card one alone.
    Params: query vector, model, query vector, model. It is an exact scan (three vectors per
    card), so the HNSW index is not used.
    """
    d = int(dim)
    return (
        f"SELECT card_id, min(dist) AS dist FROM ("
        f"SELECT card_id, vec::vector({d}) <=> %s::vector({d}) AS dist "
        f"FROM embeddings WHERE model_name = %s "
        f"UNION ALL "
        f"SELECT card_id, vec::vector({d}) <=> %s::vector({d}) "
        f"FROM embedding_parts WHERE model_name = %s) v GROUP BY card_id")


def dense_fn_factory(conn, embedder):
    model = embedder.name

    def dense_fn(query: str, k: int):
        vec = embedder.embed(query, is_query=True)   # sets embedder.dim
        lit = _to_pgvector(vec)
        cur = conn.cursor()
        cur.execute(
            f"SELECT card_id FROM ({best_vector_sql(embedder.dim)}) b ORDER BY dist, card_id LIMIT %s",
            (lit, model, lit, model, k))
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
