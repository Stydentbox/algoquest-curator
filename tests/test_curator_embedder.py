import os, pytest

HAS_OLLAMA = bool(os.environ.get("OLLAMA_HOST"))


def test_prefix_rules_pure():
    from curator.embedder import _prefix
    assert _prefix("multilingual-e5-base", is_query=True) == "query: "
    assert _prefix("multilingual-e5-base", is_query=False) == "passage: "
    assert _prefix("bge-m3", is_query=True) == ""
    assert _prefix("nomic-embed-text", is_query=False) == ""


@pytest.mark.skipif(not (HAS_OLLAMA and os.environ.get("ACTIVE_EMBED_MODEL")), reason="нужен живой Ollama + модель")
def test_embed_returns_vector():
    from curator.embedder import OllamaEmbedder
    e = OllamaEmbedder(os.environ["ACTIVE_EMBED_MODEL"])
    v = e.embed("наименьший общий предок", is_query=True)
    assert isinstance(v, list) and len(v) == e.dim and all(isinstance(x, float) for x in v)
