# Retrieval-v2 — Phase C eval (CPU profile)

## Environment

- python 3.13.5 · torch 2.11.0+cu128 · transformers 4.57.6 · FlagEmbedding 1.4.0
- CUDA available: **False** · GPU: n/a
- latency SLA (p95 ≤ 1.5s): **NOT enforced (no CUDA — SLA is GPU-target)**

> ⚠️ `bge-m3_hybrid_rerank` reranked a **stratified sample of 5 queries** (CPU rerank is ~minutes/query — full rerank deferred to GPU). Its metrics are indicative only and are **excluded from bootstrap-CI**.

## Metrics by bucket

### recall@10(s1)

| bucket | n | nomic_dense | bge-m3_dense | bge-m3_hybrid | bge-m3_hybrid_rerank |
|---|---|---|---|---|---|
| tag | 23 | 0.739 | 0.957 | 0.957 | 1.000 |
| named | 15 | 0.667 | 0.933 | 0.933 | 1.000 |
| paraphrase | 20 | 0.500 | 0.900 | 0.900 | 1.000 |
| crosslang | 20 | 0.600 | 0.950 | 0.950 | 1.000 |
| long_ru | 23 | 0.348 | 0.804 | 0.804 | 1.000 |
| ALL | 101 | 0.564 | 0.906 | 0.906 | 1.000 |

### nDCG@10

| bucket | n | nomic_dense | bge-m3_dense | bge-m3_hybrid | bge-m3_hybrid_rerank |
|---|---|---|---|---|---|
| tag | 23 | 0.632 | 0.932 | 0.957 | 1.000 |
| named | 15 | 0.436 | 0.909 | 0.909 | 1.000 |
| paraphrase | 20 | 0.274 | 0.694 | 0.694 | 0.500 |
| crosslang | 20 | 0.382 | 0.864 | 0.864 | 1.000 |
| long_ru | 23 | 0.179 | 0.590 | 0.590 | 1.000 |
| ALL | 101 | 0.379 | 0.790 | 0.796 | 0.900 |

### MRR

| bucket | n | nomic_dense | bge-m3_dense | bge-m3_hybrid | bge-m3_hybrid_rerank |
|---|---|---|---|---|---|
| tag | 23 | 0.644 | 0.930 | 0.959 | 1.000 |
| named | 15 | 0.383 | 0.903 | 0.903 | 1.000 |
| paraphrase | 20 | 0.254 | 0.654 | 0.654 | 0.333 |
| crosslang | 20 | 0.342 | 0.846 | 0.846 | 1.000 |
| long_ru | 23 | 0.163 | 0.590 | 0.590 | 1.000 |
| ALL | 101 | 0.359 | 0.777 | 0.784 | 0.867 |

## Latency (production config: bge-m3_hybrid_rerank)

Per-query split (sample n=5):

| stage | p50 ms | p90 ms | p95 ms | p99 ms |
|---|---|---|---|---|
| stage1 | 246 | 253 | 253 | 253 |
| rerank | 46296 | 46654 | 46654 | 46654 |
| total | 46533 | 46911 | 46911 | 46911 |

**Latency SLA check:** p95(total)=46.91s — SLA 1.5s is GPU-target, NOT enforced on CPU

## Statistical significance — ΔnDCG@10 vs nomic_dense (bootstrap-CI)

| config | bucket | Δ | CI | verdict |
|---|---|---|---|---|
| bge-m3_dense | long_ru | +0.412 | [+0.272, +0.554] | significant |
| bge-m3_dense | crosslang | +0.481 | [+0.312, +0.649] | significant |
| bge-m3_dense | ALL | +0.410 | [+0.338, +0.482] | significant |
| bge-m3_hybrid | long_ru | +0.412 | [+0.272, +0.554] | significant |
| bge-m3_hybrid | crosslang | +0.481 | [+0.312, +0.649] | significant |
| bge-m3_hybrid | ALL | +0.416 | [+0.343, +0.488] | significant |

