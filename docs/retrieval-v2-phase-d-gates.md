# Retrieval-v2 — Phase D gate calibration

Activates the regression gates in `test_retrieval.py` using thresholds calibrated from the
**GPU Phase C baseline** (`docs/retrieval-v2-phase-c-report.md`), production config
`bge-m3` hybrid + cross-encoder rerank (the pipeline the gate fixture uses).

> `eval_harness.py` metric math is **unchanged**. No tests were weakened — the hard-negative
> gate was **strengthened** (see below). Gates were inert (`FLOOR=-1`, placeholder
> `HARD_NEG_CARD=300`) until this calibration.

## Thresholds

| Gate constant | Metric | Observed (GPU baseline) | Margin | **FLOOR set** |
|---|---|---|---|---|
| `RECALL10_FLOOR["long_ru"]` | recall@10 of stage-1 | 0.804 | −0.104 | **0.70** |
| `RECALL10_FLOOR["crosslang"]` | recall@10 of stage-1 | 0.950 | −0.100 | **0.85** |
| `NDCG10_FLOOR["long_ru"]` | nDCG@10 after rerank | 0.666 | −0.116 | **0.55** |
| `HARD_NEG_CARD` | id forbidden from out-ranking the relevant card for `long_ru_dp_digit` | — | — | **10** (`dp-foundations`) |

### Margin rationale

The margin (~0.10–0.12) is approximately **one bootstrap-CI half-width** for these buckets
(e.g. long_ru ΔnDCG@10 CI was `[+0.341, +0.627]`, half-width ≈ 0.14). A floor set one
CI-half-width below the observed mean trips only on a regression that exceeds normal
run-to-run variance, not noise. Buckets are small (`long_ru` n=23, `crosslang` n=20), so the
floors are deliberately loose; tighten as more golden data accumulates. Floors are rounded
down to clean values slightly below `observed − margin` for robustness over early CI runs.

recall@10 floors use the **stage-1** recall (the reranker reorders but does not change which
cards are in the top-k of stage-1), so they gate the recall arm independently of rerank.

## Strengthened hard-negative gate (not weakened)

Previously `HARD_NEG_CARD=300` did not exist in the corpus → the check passed **vacuously**.
Now `HARD_NEG_CARD=10` (the real `dp-foundations`, the historical attractor) and the test
asserts five things, verified empirically on the GPU baseline:

1. card `10` is `dp-foundations` (DB lookup);
2. it is **retrieved in stage-1**;
3. it **remains in final**;
4. at least one **relevant** card is in final;
5. the **best relevant card ranks above** card `10`.

Empirical check (`long_ru_dp_digit`): final top-6 = `[9, 11, 10, 29, 46, 39]` — relevant
`digit-dp` (9) at rank 1, `dp-foundations` (10) retrieved at rank 3. Conditions 1–5 hold,
so the gate is meaningful and passes legitimately.

## Active gates (after this calibration)

- `test_gate_recall_floor[long_ru]` — recall@10(s1) ≥ 0.70 — **ACTIVE**
- `test_gate_recall_floor[crosslang]` — recall@10(s1) ≥ 0.85 — **ACTIVE**
- `test_gate_ndcg_floor[long_ru]` — nDCG@10 ≥ 0.55 — **ACTIVE**
- `test_gate_hard_negative_not_dominant` — 5-condition check above — **ACTIVE**

Property tests (overlong / determinism / latency) remain as-is; the latency SLA (p95 ≤ 1.5 s)
is enforced only under CUDA (GPU). Re-run `scripts/run_phase_c_gpu_eval.ps1` after corpus or
model changes; if a floor is exceeded by a real improvement, raise it (never lower to pass).
