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
    cur.execute("SELECT count(*) FROM cards WHERE tsv IS NULL")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT slug FROM cards WHERE slug='lca-binary-lifting'")
    assert cur.fetchone() is not None
    # idempotent: second run does not duplicate
    assert backfill(con) == n
    cur.execute("SELECT count(*) FROM cards"); assert cur.fetchone()[0] == n
    cur.close(); con.close()
