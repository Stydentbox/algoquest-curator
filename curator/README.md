# curator — retrieval v2

Env (no hardcoded localhost): `PG_DSN`, `OLLAMA_HOST`, `ACTIVE_EMBED_MODEL`.

Required models:
- `ollama pull bge-m3`            # ACTIVE_EMBED_MODEL (1024-dim, multilingual)
- `ollama pull nomic-embed-text`  # baseline ablation
- reranker `BAAI/bge-reranker-v2-m3` auto-downloads via FlagEmbedding (not ollama).
  Requires `transformers<5` (5.x removed `tokenizer.prepare_for_model`).

Bring-up:

    psql "$PG_DSN" -f rag/schema_v2.sql
    python -m curator.backfill                                  # cards/*.md -> cards
    python -c "from curator.db import connect; from curator.embedder import OllamaEmbedder; \
               from curator.embed_index import index_model; index_model(connect(), OllamaEmbedder('bge-m3'))"
    python -c "from curator.db import connect; from curator.embedder import OllamaEmbedder; \
               from curator.embed_index import index_model; index_model(connect(), OllamaEmbedder('nomic-embed-text'))"
    python eval_harness.py                                      # prints ablation matrix
    pytest test_retrieval.py -v                                 # property pass, gate skip

Golden-set (`golden_set.yaml`) is human-labeled — do NOT auto-fill. Gate thresholds (`FLOOR`)
stay -1 (skip) until a human labels >=30 queries/bucket and calibrates from a baseline run.
