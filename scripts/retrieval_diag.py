"""
retrieval_diag.py — диагностический отчёт поверх eval_harness (НИЧЕГО в нём не меняет).

Импортирует ТОЛЬКО публичные функции eval_harness (метрики/fusion/контракт) и
адаптеры curator. Конфиг — из env (PG_DSN/OLLAMA_HOST/ACTIVE_EMBED_MODEL), как и
build_configs(). Ветка/тесты/FLOOR не затрагиваются.

Подкоманды:
  matrix   — полная ablation-матрица (5 бакетов + ALL) × 4 конфига, 3 метрики.
  fusion   — active_dense vs active_hybrid по named/tag (bootstrap-CI) + почему
             (что вернул sparse_fn, подмешал ли RRF rel-карточку).
  latency  — p50/p95/p99 retrieve() на GPU отдельно для dense/hybrid/hybrid_rerank.

Запуск (GPU-раннер):
  python scripts/retrieval_diag.py matrix
"""
from __future__ import annotations
import os
import sys
import time
import statistics

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eval_harness import (  # noqa: E402  (публичный контракт — не трогаем)
    PipelineConfig, GoldenQuery, load_golden, run_config,
    aggregate_by_bucket, bootstrap_delta_ci, ndcg_at_k,
)


# --------------------------------------------------------------------------- #
# Сборка конфигов (повторяет build_configs, но даёт доступ к отдельным fn для
# диагностики sparse/RRF и к подмножествам конфигов без лишней загрузки rerank).
# --------------------------------------------------------------------------- #
def _adapters(need_rerank: bool):
    from curator.config import settings
    from curator.db import connect
    from curator.embedder import OllamaEmbedder
    from curator.retrieval import dense_fn_factory, sparse_fn_factory

    s = settings()
    conn = connect()
    dense_active = dense_fn_factory(conn, OllamaEmbedder(s.active_embed_model))
    dense_nomic = dense_fn_factory(conn, OllamaEmbedder("nomic-embed-text"))
    sparse = sparse_fn_factory(conn)
    rerank = None
    if need_rerank:
        from curator.reranker import FlagReranker, rerank_fn_factory
        rerank = rerank_fn_factory(conn, FlagReranker())
    return conn, dense_nomic, dense_active, sparse, rerank


def _slug_map(conn) -> dict[int, str]:
    cur = conn.cursor()
    cur.execute("SELECT id, slug FROM cards")
    out = {r[0]: r[1] for r in cur.fetchall()}
    cur.close()
    return out


def _rel_ids(q: GoldenQuery) -> set[int]:
    return {cid for cid, g in q.rel.items() if g > 0}


def _fmt_pct(x: float) -> str:
    return f"{x:.3f}"


# --------------------------------------------------------------------------- #
# ШАГ 1 — полная матрица
# --------------------------------------------------------------------------- #
def cmd_matrix(golden: list[GoldenQuery]) -> None:
    conn, dense_nomic, dense_active, sparse, rerank = _adapters(need_rerank=True)
    configs = [
        PipelineConfig("nomic_dense", dense_fn=dense_nomic),
        PipelineConfig("active_dense", dense_fn=dense_active),
        PipelineConfig("active_hybrid", dense_fn=dense_active, sparse_fn=sparse),
        PipelineConfig("active_hybrid_rerank", dense_fn=dense_active, sparse_fn=sparse, rerank_fn=rerank),
    ]
    results = {c.name: aggregate_by_bucket(run_config(c, golden)) for c in configs}
    buckets = list(next(iter(results.values())))
    cfgs = [c.name for c in configs]

    for metric in ("nDCG@10", "recall@10(s1)", "MRR"):
        print(f"\n=== {metric} по бакетам (n запросов) ===")
        print(f"{'bucket':<14}{'n':>4}" + "".join(f"{c:>22}" for c in cfgs))
        for b in buckets:
            n = results[cfgs[0]][b]["n"]
            line = f"{b:<14}{n:>4}"
            for c in cfgs:
                line += f"{results[c][b][metric]:>22.3f}"
            print(line)


# --------------------------------------------------------------------------- #
# ШАГ 2 — fusion: dense vs hybrid на named/tag + почему
# --------------------------------------------------------------------------- #
def cmd_fusion(golden: list[GoldenQuery]) -> None:
    conn, _dn, dense_active, sparse, _rr = _adapters(need_rerank=False)
    slug = _slug_map(conn)

    dense_cfg = PipelineConfig("active_dense", dense_fn=dense_active)
    hybrid_cfg = PipelineConfig("active_hybrid", dense_fn=dense_active, sparse_fn=sparse)

    rows_d = run_config(dense_cfg, golden)   # выровнены по порядку golden
    rows_h = run_config(hybrid_cfg, golden)

    print("\n=== active_dense vs active_hybrid: bootstrap-CI ΔnDCG@10 по бакетам ===")
    print("(Δ = hybrid − dense; '0 в CI' = разница незначима)")
    for bucket in ("tag", "named", "ALL"):
        if bucket == "ALL":
            a = [r.ndcg10 for r in rows_d]
            b = [r.ndcg10 for r in rows_h]
        else:
            a = [r.ndcg10 for r in rows_d if r.bucket == bucket]
            b = [r.ndcg10 for r in rows_h if r.bucket == bucket]
        if not a:
            continue
        mean, lo, hi = bootstrap_delta_ci(a, b)
        sig = "значимо" if (lo > 0 or hi < 0) else "ШУМ (0 в CI)"
        print(f"  {bucket:<8} n={len(a):<3} dense={statistics.mean(a):.3f} "
              f"hybrid={statistics.mean(b):.3f}  Δ={mean:+.3f} CI=[{lo:+.3f},{hi:+.3f}] → {sig}")

    print("\n=== Почему: вклад sparse_fn и RRF по named/tag ===")
    print(f"{'qid':<16}{'rel':<6}{'sparse_hits':<12}{'rel∈sparse':<11}"
          f"{'rank_dense':<11}{'rank_hybrid':<12}")
    K = dense_cfg.k_recall
    empty_named = empty_tag = 0
    for q in golden:
        if q.bucket not in ("named", "tag"):
            continue
        rel = _rel_ids(q)
        sp = sparse(q.text, K)
        rel_in_sp = sorted(set(sp) & rel)
        d_stage1, _ = dense_cfg.retrieve(q.text)
        h_stage1, _ = hybrid_cfg.retrieve(q.text)
        best = min(rel, key=lambda c: (d_stage1.index(c) if c in d_stage1 else 10**9))
        rd = d_stage1.index(best) if best in d_stage1 else -1
        rh = h_stage1.index(best) if best in h_stage1 else -1
        if not sp:
            if q.bucket == "named":
                empty_named += 1
            else:
                empty_tag += 1
        rel_str = ",".join(slug.get(c, str(c)) for c in sorted(rel))
        print(f"{q.qid:<16}{rel_str[:5]:<6}{len(sp):<12}"
              f"{(str(rel_in_sp) if rel_in_sp else '-'):<11}{rd:<11}{rh:<12}")

    n_named = sum(1 for q in golden if q.bucket == "named")
    n_tag = sum(1 for q in golden if q.bucket == "tag")
    print(f"\nsparse_fn вернул ПУСТО: named {empty_named}/{n_named}, tag {empty_tag}/{n_tag}")
    print("Если на named sparse часто пуст → hybrid≡dense не из-за RRF, а из-за того,")
    print("что подмешивать нечего (корень — конфиг tsquery в sparse_fn, не fusion).")


# --------------------------------------------------------------------------- #
# ШАГ 3 — latency p95 на GPU
# --------------------------------------------------------------------------- #
def cmd_latency(golden: list[GoldenQuery]) -> None:
    try:
        import torch
        cuda = torch.cuda.is_available()
        dev = torch.cuda.get_device_name(0) if cuda else "CPU"
    except Exception:
        cuda, dev = False, "CPU"
    print(f"CUDA={cuda} device={dev}")
    if not cuda:
        print("ВНИМАНИЕ: CUDA недоступна — числа не репрезентативны для GPU-SLA.")

    conn, _dn, dense_active, sparse, rerank = _adapters(need_rerank=True)
    configs = [
        PipelineConfig("active_dense", dense_fn=dense_active),
        PipelineConfig("active_hybrid", dense_fn=dense_active, sparse_fn=sparse),
        PipelineConfig("active_hybrid_rerank", dense_fn=dense_active, sparse_fn=sparse, rerank_fn=rerank),
    ]

    print(f"\n=== latency retrieve() по {len(golden)} запросам (после warmup) ===")
    print(f"{'config':<22}{'p50':>9}{'p95':>9}{'p99':>9}{'mean':>9}{'max':>9}")
    for cfg in configs:
        for q in golden[:3]:               # warmup: первый вызов реранкера грузит модель
            cfg.retrieve(q.text)
        timings = []
        for q in golden:
            t0 = time.perf_counter()
            cfg.retrieve(q.text)
            timings.append(time.perf_counter() - t0)
        timings.sort()
        n = len(timings)

        def pct(p):
            return timings[int(p * (n - 1))]
        print(f"{cfg.name:<22}{pct(0.50):>9.3f}{pct(0.95):>9.3f}{pct(0.99):>9.3f}"
              f"{statistics.mean(timings):>9.3f}{timings[-1]:>9.3f}")


CMDS = {"matrix": cmd_matrix, "fusion": cmd_fusion, "latency": cmd_latency}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "matrix"
    if cmd not in CMDS:
        print(f"usage: python scripts/retrieval_diag.py [{'|'.join(CMDS)}]")
        sys.exit(2)
    golden = load_golden("golden_set.yaml")
    CMDS[cmd](golden)
