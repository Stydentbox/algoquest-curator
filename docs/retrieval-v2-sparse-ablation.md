# Retrieval-v2 — sparse / RRF ablation (diagnosis)

**Diagnosis.** On the current golden-set (101 queries, 5 buckets) the sparse
(BM25-style `tsv`/`ts_rank`) channel fused via unweighted RRF **does not add
recall**: `recall@10(s1)` is identical for `active_dense` and `active_hybrid`
across every bucket (ALL = 0.906), because bge-m3 dense already saturates the
recall ceiling (the relevant card is typically at rank 0). Sparse only mildly
re-orders `tag` (nDCG 0.932→0.957, inside the bootstrap-CI noise band) and
contributes nothing on `named`; the production pipeline `active_hybrid_rerank`
is unchanged whether sparse fires or not, since the cross-encoder re-scores the
same candidate set. A second experiment that *fixed* the obvious `sparse_fn`
bug (query analyzer mismatch: `websearch_to_tsquery('simple', …)` with AND
semantics vs. the `'russian'`-stemmed `idea_ru` in `tsv`) raised sparse hit-rate
but **slightly hurt** the intermediate hybrid (named nDCG −0.025) and still left
the production rerank metrics identical — so it was reverted. Sparse is kept in
the pipeline as cheap insurance (≈ +0 latency), not for measured gain.

**Revisit when:** queries appear with typos / verbatim IDs / OOV tokens that a
dense embedder maps poorly, or the corpus grows enough that dense recall@10
drops below ~0.9. Only one fusion configuration was tested (**unweighted RRF**);
weighted RRF or learned fusion was not explored.

## Latency p95 (GPU, RTX 5070 Ti, CUDA=True) — cost of the reranker

retrieve() over 101 golden queries, after warmup; SLA p95 ≤ 1.5s.

| config | p50 | p95 | p99 | mean |
|---|---|---|---|---|
| active_dense | 0.205 | 0.236 | 0.243 | 0.206 |
| active_hybrid | 0.201 | 0.229 | 0.238 | 0.201 |
| active_hybrid_rerank | 0.631 | 0.654 | 0.663 | 0.632 |

Sparse adds ≈ 0 (within noise). The cross-encoder reranker is the dominant cost
(~2.7× p50) but stays well inside the 1.5s budget, and it is the only stage that
produces a *measured* quality gain (paraphrase/crosslang/long_ru nDCG@10).

> Reproduce: `python scripts/retrieval_diag.py {matrix|fusion|latency}` (env:
> `PG_DSN`, `OLLAMA_HOST`, `ACTIVE_EMBED_MODEL`). Read-only over `eval_harness`
> public functions; does not touch metric math / FLOORs / tests.
