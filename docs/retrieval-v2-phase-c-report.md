# Retrieval-v2 — Phase C eval (GPU profile)

## Environment

- python 3.13.5 · torch 2.11.0+cu128 · transformers 4.57.6 · FlagEmbedding 1.4.0
- CUDA available: **True** · GPU: NVIDIA GeForce RTX 5070 Ti
- latency SLA (p95 ≤ 1.5s): **ENFORCED (GPU)**

## Metrics by bucket

### recall@10(s1)

| bucket | n | nomic_dense | bge-m3_dense | bge-m3_hybrid | bge-m3_hybrid_rerank |
|---|---|---|---|---|---|
| tag | 23 | 0.739 | 0.957 | 0.957 | 0.957 |
| named | 15 | 0.667 | 0.933 | 0.933 | 0.933 |
| paraphrase | 20 | 0.500 | 0.900 | 0.900 | 0.900 |
| crosslang | 20 | 0.600 | 0.950 | 0.950 | 0.950 |
| long_ru | 23 | 0.348 | 0.804 | 0.804 | 0.804 |
| ALL | 101 | 0.564 | 0.906 | 0.906 | 0.906 |

### nDCG@10

| bucket | n | nomic_dense | bge-m3_dense | bge-m3_hybrid | bge-m3_hybrid_rerank |
|---|---|---|---|---|---|
| tag | 23 | 0.632 | 0.932 | 0.957 | 0.950 |
| named | 15 | 0.436 | 0.909 | 0.909 | 0.903 |
| paraphrase | 20 | 0.274 | 0.694 | 0.694 | 0.820 |
| crosslang | 20 | 0.382 | 0.864 | 0.864 | 0.943 |
| long_ru | 23 | 0.179 | 0.590 | 0.590 | 0.666 |
| ALL | 101 | 0.379 | 0.790 | 0.796 | 0.851 |

### MRR

| bucket | n | nomic_dense | bge-m3_dense | bge-m3_hybrid | bge-m3_hybrid_rerank |
|---|---|---|---|---|---|
| tag | 23 | 0.644 | 0.930 | 0.959 | 0.933 |
| named | 15 | 0.383 | 0.903 | 0.903 | 0.903 |
| paraphrase | 20 | 0.254 | 0.654 | 0.654 | 0.775 |
| crosslang | 20 | 0.342 | 0.846 | 0.846 | 0.929 |
| long_ru | 23 | 0.163 | 0.590 | 0.590 | 0.669 |
| ALL | 101 | 0.359 | 0.777 | 0.784 | 0.836 |

## Latency (production config: bge-m3_hybrid_rerank)

Per-query split:

| stage | p50 ms | p90 ms | p95 ms | p99 ms |
|---|---|---|---|---|
| stage1 | 183 | 190 | 192 | 199 |
| rerank | 442 | 454 | 454 | 456 |
| total | 625 | 642 | 645 | 653 |

**Latency SLA check:** p95(total)=0.64s — PASS vs 1.5s SLA

## Statistical significance — ΔnDCG@10 vs nomic_dense (bootstrap-CI)

| config | bucket | Δ | CI | verdict |
|---|---|---|---|---|
| bge-m3_dense | long_ru | +0.412 | [+0.272, +0.554] | significant |
| bge-m3_dense | crosslang | +0.481 | [+0.312, +0.649] | significant |
| bge-m3_dense | ALL | +0.410 | [+0.338, +0.482] | significant |
| bge-m3_hybrid | long_ru | +0.412 | [+0.272, +0.554] | significant |
| bge-m3_hybrid | crosslang | +0.481 | [+0.312, +0.649] | significant |
| bge-m3_hybrid | ALL | +0.416 | [+0.343, +0.488] | significant |
| bge-m3_hybrid_rerank | long_ru | +0.487 | [+0.341, +0.627] | significant |
| bge-m3_hybrid_rerank | crosslang | +0.559 | [+0.390, +0.725] | significant |
| bge-m3_hybrid_rerank | ALL | +0.471 | [+0.393, +0.547] | significant |

