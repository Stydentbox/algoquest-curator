"""phase_c_eval.py — Phase C ablation + latency for retrieval-v2.

Reuses eval_harness metric functions verbatim (recall_at_k / ndcg_at_k / mrr / rrf_fuse /
aggregate_by_bucket / bootstrap_delta_ci) — it does NOT modify the metric math. It wires the
curator/ adapters into the four ablation configs, scores them on the labeled golden_set, and
profiles latency (stage1 vs reranker vs total) in a single pass over the production config.

Usage:
    python scripts/phase_c_eval.py --profile gpu --out docs/retrieval-v2-phase-c-report.md
    python scripts/phase_c_eval.py --profile cpu --out docs/retrieval-v2-cpu-dev-profile.md

Env (no hardcoded localhost): PG_DSN, OLLAMA_HOST, ACTIVE_EMBED_MODEL.
"""
from __future__ import annotations
import argparse
import sys
import time
import platform

sys.path.insert(0, ".")
from eval_harness import (PipelineConfig, load_golden, run_config, aggregate_by_bucket,  # noqa: E402
                          bootstrap_delta_ci, rrf_fuse, recall_at_k, ndcg_at_k, mrr, PerQuery)

BUCKETS = ["tag", "named", "paraphrase", "crosslang", "long_ru", "ALL"]
LATENCY_SLA_S = 1.5  # GPU-target p95 SLA (mirrors test_retrieval.LATENCY_P95_BUDGET_S)


def _env_block() -> dict:
    info = {"python": platform.python_version(), "torch": "?", "cuda": False,
            "gpu": "n/a", "transformers": "?", "flagembedding": "?"}
    import importlib.metadata as md
    for k, pkg in (("torch", "torch"), ("transformers", "transformers"), ("flagembedding", "FlagEmbedding")):
        try:
            info[k] = md.version(pkg)
        except Exception:
            info[k] = "NOT INSTALLED"
    try:
        import torch
        info["cuda"] = torch.cuda.is_available()
        if info["cuda"]:
            info["gpu"] = torch.cuda.get_device_name(0)
    except Exception:
        pass
    return info


def _pct(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p / 100 * (len(xs) - 1)))]


def build_fns(active_model: str):
    from curator.db import connect
    from curator.embedder import OllamaEmbedder
    from curator.retrieval import dense_fn_factory, sparse_fn_factory
    from curator.reranker import FlagReranker, rerank_fn_factory
    conn = connect()
    return {
        "dense_active": dense_fn_factory(conn, OllamaEmbedder(active_model)),
        "dense_nomic": dense_fn_factory(conn, OllamaEmbedder("nomic-embed-text")),
        "sparse": sparse_fn_factory(conn),
        "rerank": rerank_fn_factory(conn, FlagReranker()),
    }


def production_timed(fns, golden, k: int = 100):
    """One pass over the production config (active hybrid + rerank): per-query metrics AND
    split latency (stage1 = dense+sparse+RRF; rerank; total). Avoids re-running the reranker."""
    rows, s1_ms, rr_ms, tot_ms = [], [], [], []
    for q in golden:
        t0 = time.perf_counter()
        d = fns["dense_active"](q.text, k)
        sp = fns["sparse"](q.text, k)
        stage1 = rrf_fuse([d, sp])[:k]
        t1 = time.perf_counter()
        final = fns["rerank"](q.text, stage1)
        t2 = time.perf_counter()
        s1_ms.append((t1 - t0) * 1000)
        rr_ms.append((t2 - t1) * 1000)
        tot_ms.append((t2 - t0) * 1000)
        rows.append(PerQuery(q.qid, q.bucket, recall_at_k(stage1, q.rel, 10),
                             ndcg_at_k(final, q.rel, 10), mrr(final, q.rel)))
    lat = {name: {p: _pct(xs, p) for p in (50, 90, 95, 99)}
           for name, xs in (("stage1", s1_ms), ("rerank", rr_ms), ("total", tot_ms))}
    return rows, lat


def _stratified(golden, n):
    by: dict[str, list] = {}
    for q in golden:
        by.setdefault(q.bucket, []).append(q)
    out, per = [], max(1, n // max(1, len(by)))
    for qs in by.values():
        out.extend(qs[:per])
    return out[:n] if n else out


def run(profile: str, out_path: str, rerank_mode: str = "full", sample_n: int = 12):
    import os
    active = os.environ.get("ACTIVE_EMBED_MODEL", "bge-m3")
    golden = load_golden("golden_set.yaml")
    fns = build_fns(active)

    # fast configs via the unmodified harness (always full)
    cfgs = {
        "nomic_dense": PipelineConfig("nomic_dense", dense_fn=fns["dense_nomic"]),
        f"{active}_dense": PipelineConfig(f"{active}_dense", dense_fn=fns["dense_active"]),
        f"{active}_hybrid": PipelineConfig(f"{active}_hybrid", dense_fn=fns["dense_active"], sparse_fn=fns["sparse"]),
    }
    rows = {name: run_config(c, golden) for name, c in cfgs.items()}
    order = ["nomic_dense", f"{active}_dense", f"{active}_hybrid"]

    prod_name = f"{active}_hybrid_rerank"
    lat, rerank_n = None, 0
    if rerank_mode != "off":
        sub = golden if rerank_mode == "full" else _stratified(golden, sample_n)
        rerank_n = len(sub)
        rows[prod_name], lat = production_timed(fns, sub)   # metrics + split latency in one pass
        order.append(prod_name)

    agg = {name: aggregate_by_bucket(r) for name, r in rows.items()}

    # bootstrap-CI on ΔnDCG@10 vs nomic_dense — only for configs scored on the FULL golden
    # (paired bootstrap requires equal-length per-query arrays; a sampled rerank is excluded).
    n_full = len(rows["nomic_dense"])
    ci = {}
    base = {b: [r.ndcg10 for r in rows["nomic_dense"] if b == "ALL" or r.bucket == b] for b in ("long_ru", "crosslang", "ALL")}
    for name in order[1:]:
        if len(rows[name]) != n_full:
            continue  # sampled config — CI needs the full GPU run
        ci[name] = {}
        for b in ("long_ru", "crosslang", "ALL"):
            other = [r.ndcg10 for r in rows[name] if b == "ALL" or r.bucket == b]
            ci[name][b] = bootstrap_delta_ci(base[b], other)

    _write_report(out_path, profile, _env_block(), order, agg, lat, ci, prod_name, rerank_mode, rerank_n)
    print(f"\nwrote {out_path}")
    return agg, lat, ci, prod_name


def _write_report(path, profile, env, order, agg, lat, ci, prod_name, rerank_mode, rerank_n):
    L = []
    L.append(f"# Retrieval-v2 — Phase C eval ({profile.upper()} profile)\n")
    sla_note = "ENFORCED (GPU)" if env["cuda"] else "NOT enforced (no CUDA — SLA is GPU-target)"
    L.append("## Environment\n")
    L.append(f"- python {env['python']} · torch {env['torch']} · transformers {env['transformers']} · FlagEmbedding {env['flagembedding']}")
    L.append(f"- CUDA available: **{env['cuda']}** · GPU: {env['gpu']}")
    L.append(f"- latency SLA (p95 ≤ {LATENCY_SLA_S}s): **{sla_note}**\n")

    if prod_name in order and rerank_mode == "sample":
        L.append(f"> ⚠️ `{prod_name}` reranked a **stratified sample of {rerank_n} queries** "
                 f"(CPU rerank is ~minutes/query — full rerank deferred to GPU). Its metrics are "
                 f"indicative only and are **excluded from bootstrap-CI**.\n")

    L.append("## Metrics by bucket\n")
    for metric in ("recall@10(s1)", "nDCG@10", "MRR"):
        L.append(f"### {metric}\n")
        L.append("| bucket | n | " + " | ".join(order) + " |")
        L.append("|" + "---|" * (len(order) + 2))
        for b in BUCKETS:
            if b not in agg["nomic_dense"]:
                continue
            n = agg["nomic_dense"][b]["n"]
            cells = " | ".join((f"{agg[name][b][metric]:.3f}" if b in agg[name] else "—") for name in order)
            L.append(f"| {b} | {n} | {cells} |")
        L.append("")

    L.append("## Latency (production config: " + prod_name + ")\n")
    if lat is None:
        L.append("_reranker not run (rerank-mode=off)._\n")
    else:
        note = f" (sample n={rerank_n})" if rerank_mode == "sample" else ""
        L.append(f"Per-query split{note}:\n")
        L.append("| stage | p50 ms | p90 ms | p95 ms | p99 ms |")
        L.append("|---|---|---|---|---|")
        for stage in ("stage1", "rerank", "total"):
            d = lat[stage]
            L.append(f"| {stage} | {d[50]:.0f} | {d[90]:.0f} | {d[95]:.0f} | {d[99]:.0f} |")
        p95_total_s = lat["total"][95] / 1000
        if env["cuda"]:
            verdict = f"p95(total)={p95_total_s:.2f}s — {'PASS' if p95_total_s <= LATENCY_SLA_S else 'FAIL'} vs {LATENCY_SLA_S}s SLA"
        else:
            verdict = f"p95(total)={p95_total_s:.2f}s — SLA {LATENCY_SLA_S}s is GPU-target, NOT enforced on CPU"
        L.append(f"\n**Latency SLA check:** {verdict}\n")

    L.append("## Statistical significance — ΔnDCG@10 vs nomic_dense (bootstrap-CI)\n")
    if not ci:
        L.append("_no full-golden configs beyond baseline to compare._\n")
    else:
        L.append("| config | bucket | Δ | CI | verdict |")
        L.append("|---|---|---|---|---|")
        for name, byb in ci.items():
            for b in ("long_ru", "crosslang", "ALL"):
                mean, lo, hi = byb[b]
                sig = "significant" if (lo > 0 or hi < 0) else "NOISE (0 in CI)"
                L.append(f"| {name} | {b} | {mean:+.3f} | [{lo:+.3f}, {hi:+.3f}] | {sig} |")
        L.append("")
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=["gpu", "cpu"], required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rerank-mode", choices=["full", "sample", "off"], default="full")
    ap.add_argument("--sample-n", type=int, default=12)
    a = ap.parse_args()
    run(a.profile, a.out, rerank_mode=a.rerank_mode, sample_n=a.sample_n)
