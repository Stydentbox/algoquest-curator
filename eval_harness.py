"""
eval_harness.py — проверка работоспособности retrieval-архитектур AlgoQuest Curator.

Что делает:
  • грузит golden-set с бакетами (golden_set.yaml);
  • прогоняет несколько конфигов пайплайна (ablation) на ОДНОМ наборе запросов;
  • меряет Recall@K (recall стадии 1) и nDCG@K / MRR (после rerank) ПО БАКЕТАМ;
  • строит матрицу аблации и bootstrap-CI на разницу nDCG между конфигами
    (чтобы «победа» не оказалась шумом на малой выборке).

Интеграция: реализуйте 3 функции-адаптера в разделе ADAPTERS (Ollama embed,
pgvector dense, postgres sparse, bge-reranker). Остальное менять не нужно.
"""
from __future__ import annotations
import math
import random
import statistics
from dataclasses import dataclass, field
from typing import Callable, Optional, Sequence

import yaml  # pip install pyyaml

# ---------------------------------------------------------------------------
# МЕТРИКИ  (graded relevance: id -> 0..3, где 0 = нерелевантно)
# ---------------------------------------------------------------------------

def recall_at_k(retrieved: Sequence[int], rel_map: dict[int, int], k: int) -> float:
    """Доля релевантных (rel>0), попавших в top-k. Это «потолок» стадии recall."""
    relevant = {cid for cid, g in rel_map.items() if g > 0}
    if not relevant:
        return 0.0
    return len(set(retrieved[:k]) & relevant) / len(relevant)


def mrr(retrieved: Sequence[int], rel_map: dict[int, int]) -> float:
    relevant = {cid for cid, g in rel_map.items() if g > 0}
    for i, cid in enumerate(retrieved, 1):
        if cid in relevant:
            return 1.0 / i
    return 0.0


def _dcg(gains: Sequence[float]) -> float:
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(retrieved: Sequence[int], rel_map: dict[int, int], k: int) -> float:
    gains = [rel_map.get(cid, 0) for cid in retrieved[:k]]
    ideal = sorted(rel_map.values(), reverse=True)[:k]
    idcg = _dcg(ideal)
    return _dcg(gains) / idcg if idcg > 0 else 0.0


# ---------------------------------------------------------------------------
# FUSION
# ---------------------------------------------------------------------------

def rrf_fuse(rankings: list[list[int]], k: int = 60) -> list[int]:
    """Reciprocal Rank Fusion — не требует нормализации score между моделями."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(ranking):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank + 1)
    return [cid for cid, _ in sorted(scores.items(), key=lambda x: -x[1])]


# ---------------------------------------------------------------------------
# ПАЙПЛАЙН  (конфигурируемый — это и есть единица аблации)
# ---------------------------------------------------------------------------

@dataclass
class PipelineConfig:
    name: str
    dense_fn: Optional[Callable[[str, int], list[int]]] = None   # (query, k) -> ranked card_ids
    sparse_fn: Optional[Callable[[str, int], list[int]]] = None  # (query, k) -> ranked card_ids
    rerank_fn: Optional[Callable[[str, list[int]], list[int]]] = None  # (query, ids) -> reranked
    k_recall: int = 100

    def retrieve(self, query: str) -> tuple[list[int], list[int]]:
        """Возвращает (stage1_candidates, final). stage1 нужен для recall-диагностики."""
        rankings = []
        if self.dense_fn:
            rankings.append(self.dense_fn(query, self.k_recall))
        if self.sparse_fn:
            rankings.append(self.sparse_fn(query, self.k_recall))

        if len(rankings) > 1:
            stage1 = rrf_fuse(rankings)[: self.k_recall]
        elif rankings:
            stage1 = rankings[0][: self.k_recall]
        else:
            stage1 = []

        final = self.rerank_fn(query, stage1) if self.rerank_fn else stage1
        return stage1, final


# ---------------------------------------------------------------------------
# GOLDEN-SET
# ---------------------------------------------------------------------------

@dataclass
class GoldenQuery:
    qid: str
    bucket: str
    text: str
    rel: dict[int, int]  # card_id -> graded relevance 0..3


def load_golden(path: str) -> list[GoldenQuery]:
    raw = yaml.safe_load(open(path, encoding="utf-8"))
    out = []
    for q in raw["queries"]:
        rel = {int(cid): int(g) for cid, g in q["relevant"].items()}
        out.append(GoldenQuery(q["id"], q["bucket"], q["text"], rel))
    return out


# ---------------------------------------------------------------------------
# ПРОГОН + АГРЕГАЦИЯ ПО БАКЕТАМ
# ---------------------------------------------------------------------------

@dataclass
class PerQuery:
    qid: str
    bucket: str
    recall10_stage1: float
    ndcg10: float
    mrr: float


def run_config(cfg: PipelineConfig, golden: list[GoldenQuery]) -> list[PerQuery]:
    rows = []
    for q in golden:
        stage1, final = cfg.retrieve(q.text)
        rows.append(PerQuery(
            qid=q.qid, bucket=q.bucket,
            recall10_stage1=recall_at_k(stage1, q.rel, 10),  # потолок recall
            ndcg10=ndcg_at_k(final, q.rel, 10),              # качество ранга
            mrr=mrr(final, q.rel),
        ))
    return rows


def aggregate_by_bucket(rows: list[PerQuery]) -> dict[str, dict[str, float]]:
    buckets: dict[str, list[PerQuery]] = {}
    for r in rows:
        buckets.setdefault(r.bucket, []).append(r)
    buckets["ALL"] = rows
    agg = {}
    for b, rs in buckets.items():
        agg[b] = {
            "n": len(rs),
            "recall@10(s1)": statistics.mean(r.recall10_stage1 for r in rs),
            "nDCG@10": statistics.mean(r.ndcg10 for r in rs),
            "MRR": statistics.mean(r.mrr for r in rs),
        }
    return agg


# ---------------------------------------------------------------------------
# СТАТИСТИЧЕСКАЯ ЗНАЧИМОСТЬ  (на 7–30 запросах разница часто = шум)
# ---------------------------------------------------------------------------

def bootstrap_delta_ci(a: list[float], b: list[float],
                       n_boot: int = 5000, alpha: float = 0.05,
                       seed: int = 0) -> tuple[float, float, float]:
    """CI на (mean(b) - mean(a)) по парным per-query значениям. Если 0 в CI —
    разница незначима."""
    assert len(a) == len(b)
    rng = random.Random(seed)
    idx = range(len(a))
    deltas = []
    for _ in range(n_boot):
        sample = [rng.randrange(len(a)) for _ in idx]
        deltas.append(statistics.mean(b[i] for i in sample)
                      - statistics.mean(a[i] for i in sample))
    deltas.sort()
    return (statistics.mean(deltas),
            deltas[int(alpha / 2 * n_boot)],
            deltas[int((1 - alpha / 2) * n_boot)])


# ---------------------------------------------------------------------------
# ВЫВОД
# ---------------------------------------------------------------------------

def print_matrix(results: dict[str, dict[str, dict[str, float]]]) -> None:
    cfgs = list(results)
    buckets = list(next(iter(results.values())))
    print("\n=== nDCG@10 по бакетам ===")
    header = f"{'bucket':<22}" + "".join(f"{c:>20}" for c in cfgs)
    print(header)
    for b in buckets:
        line = f"{b:<22}"
        for c in cfgs:
            line += f"{results[c][b]['nDCG@10']:>20.3f}"
        print(line)


def run_ablation(configs: list[PipelineConfig], golden: list[GoldenQuery],
                 baseline: str) -> None:
    raw_rows = {cfg.name: run_config(cfg, golden) for cfg in configs}
    results = {name: aggregate_by_bucket(rows) for name, rows in raw_rows.items()}
    print_matrix(results)

    print(f"\n=== Значимость vs '{baseline}' (bootstrap-CI на ΔnDCG@10, ALL) ===")
    base = [r.ndcg10 for r in raw_rows[baseline]]
    for cfg in configs:
        if cfg.name == baseline:
            continue
        other = [r.ndcg10 for r in raw_rows[cfg.name]]
        mean, lo, hi = bootstrap_delta_ci(base, other)
        sig = "значимо" if (lo > 0 or hi < 0) else "ШУМ (0 в CI)"
        print(f"  {cfg.name:<22} Δ={mean:+.3f}  CI=[{lo:+.3f}, {hi:+.3f}]  → {sig}")


# ===========================================================================
# ADAPTERS — wired to curator/ (Ollama dense, pgvector, tsv sparse, bge-reranker)
# ===========================================================================
def build_configs() -> tuple[list["PipelineConfig"], str]:
    """Build the ablation configs from env. Reranker is a cross-encoder (never /api/embed)."""
    from curator.config import settings
    from curator.db import connect
    from curator.embedder import OllamaEmbedder
    from curator.retrieval import dense_fn_factory, sparse_fn_factory
    from curator.reranker import FlagReranker, rerank_fn_factory

    s = settings()
    conn = connect()
    dense_active = dense_fn_factory(conn, OllamaEmbedder(s.active_embed_model))
    dense_nomic = dense_fn_factory(conn, OllamaEmbedder("nomic-embed-text"))
    sparse = sparse_fn_factory(conn)
    rerank = rerank_fn_factory(conn, FlagReranker())

    configs = [
        PipelineConfig("nomic_dense", dense_fn=dense_nomic),
        PipelineConfig("active_dense", dense_fn=dense_active),
        PipelineConfig("active_hybrid", dense_fn=dense_active, sparse_fn=sparse),
        PipelineConfig("active_hybrid_rerank", dense_fn=dense_active, sparse_fn=sparse, rerank_fn=rerank),
    ]
    return configs, "nomic_dense"


if __name__ == "__main__":
    golden = load_golden("golden_set.yaml")
    configs, baseline = build_configs()
    run_ablation(configs, golden, baseline=baseline)
