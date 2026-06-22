import os, pytest

try:
    import FlagEmbedding  # noqa: F401
    HAS_FLAG = True
except Exception:
    HAS_FLAG = False


@pytest.mark.skipif(not HAS_FLAG, reason="FlagEmbedding не установлен (см. requirements.txt / R1)")
def test_reranker_orders_relevant_first():
    from curator.reranker import FlagReranker
    rr = FlagReranker()
    q = "наименьший общий предок двух вершин дерева"
    docs = [(1, "сумма по подмаскам SOS DP биты"), (2, "LCA двоичные подъёмы k-й предок дерево")]
    scored = rr.score(q, docs)
    assert {cid for cid, _ in scored} == {1, 2}
    best = max(scored, key=lambda x: x[1])[0]
    assert best == 2  # relevant doc outranks irrelevant
