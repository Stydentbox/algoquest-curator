def test_reranker_dep_declared():
    req = open("requirements.txt", encoding="utf-8").read().lower()
    assert "flagembedding" in req
    assert "pyyaml" in req  # eval harness
    assert "transformers" in req  # pin <5 for FlagEmbedding compat
