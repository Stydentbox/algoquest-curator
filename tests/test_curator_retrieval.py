import os, psycopg2, pytest

LIVE = os.environ.get("PG_DSN") and os.environ.get("OLLAMA_HOST") and os.environ.get("ACTIVE_EMBED_MODEL")
pytestmark = pytest.mark.skipif(not LIVE, reason="нужны БД + Ollama + ACTIVE_EMBED_MODEL")


def _slug_id(cur, slug):
    cur.execute("SELECT id FROM cards WHERE slug=%s", (slug,))
    return cur.fetchone()[0]


def test_sparse_matches_ru_name():
    from curator.retrieval import sparse_fn_factory
    con = psycopg2.connect(os.environ["PG_DSN"]); cur = con.cursor()
    sparse = sparse_fn_factory(con)
    ids = sparse("Манакер палиндром", 20)
    assert _slug_id(cur, "manacher-palindromes") in ids   # RU name hits via tsv arm
    cur.close(); con.close()


def test_dense_returns_ranked_ints():
    from curator.retrieval import dense_fn_factory
    from curator.embedder import OllamaEmbedder
    con = psycopg2.connect(os.environ["PG_DSN"])
    dense = dense_fn_factory(con, OllamaEmbedder(os.environ["ACTIVE_EMBED_MODEL"]))
    ids = dense("двоичные подъёмы k-й предок", 10)
    assert ids and all(isinstance(i, int) for i in ids) and len(ids) <= 10
    con.close()


def test_section_vector_finds_card_and_prod_path_agrees(monkeypatch):
    """Запрос словами условия находит карточку по разделу; prod-путь даёт тот же порядок."""
    monkeypatch.syspath_prepend("rag")
    import retrieve_v2
    from curator.retrieval import dense_fn_factory
    from curator.embedder import OllamaEmbedder
    con = psycopg2.connect(os.environ["PG_DSN"]); cur = con.cursor()
    q = "двое по очереди берут камни из кучек, кто выиграет"
    ids = dense_fn_factory(con, OllamaEmbedder(os.environ["ACTIVE_EMBED_MODEL"]))(q, 10)
    assert len(set(ids)) == 10                            # карточка не повторяется из-за разделов
    assert _slug_id(cur, "sprague-grundy") in ids[:3]
    found = retrieve_v2.search(q, k=10)
    assert [_slug_id(cur, r["id"]) for r in found] == ids
    assert all(a["score"] >= b["score"] for a, b in zip(found, found[1:]))
    assert all("games" in r["tags"] for r in retrieve_v2.search(q, k=5, tags=["games"], rating=2000))
    cur.close(); con.close()
