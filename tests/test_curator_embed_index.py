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
    cur.execute("SELECT part, count(*) FROM embedding_parts WHERE model_name=%s GROUP BY part", (model,))
    assert dict(cur.fetchall()) == {"idea": ncards, "when": ncards}
    cur.close(); con.close()
