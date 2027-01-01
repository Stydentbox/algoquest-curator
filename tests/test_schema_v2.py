import os, psycopg2, pytest

pytestmark = pytest.mark.skipif(not os.environ.get("PG_DSN"), reason="нужна поднятая БД (PG_DSN)")


def _cols(cur, table):
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name=%s", (table,))
    return {r[0] for r in cur.fetchall()}


def test_v2_tables_and_tsv_exist():
    con = psycopg2.connect(os.environ["PG_DSN"]); cur = con.cursor()
    cur.execute(open("rag/schema_v2.sql", encoding="utf-8").read()); con.commit()
    assert {"id", "slug", "technique", "technique_ru", "aliases", "idea_ru", "full_text", "embed_text", "tsv"} <= _cols(cur, "cards")
    assert {"card_id", "model_name", "dim", "vec"} <= _cols(cur, "embeddings")
    # tsv is a generated tsvector column
    cur.execute("SELECT data_type FROM information_schema.columns WHERE table_name='cards' AND column_name='tsv'")
    assert cur.fetchone()[0] == "tsvector"
    cur.close(); con.close()
