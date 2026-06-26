"""query-instruct A/B для bge-m3 — ИЗОЛИРОВАННЫЙ замер поверх eval_harness.

Решение владельца #2: проверить, помогает ли query-side инструкция для bge-m3 на
естественно-языковых RU-перефразировках (бакет long_ru), НЕ трогая прод-пайплайн.

Что делает: оборачивает OllamaEmbedder так, что инструкция добавляется ТОЛЬКО к
запросу (`is_query=True`); карточные векторы в БД (model_name='bge-m3', без
префикса) НЕ меняются — это чистый query-side A/B. Сравнивает baseline против
нескольких инструкций по всем 5 бакетам с bootstrap-CI на per-query метриках.

Метрики stage1 (recall@10(s1), nDCG@10(s1), MRR) — реранк НЕ участвует, чтобы
изолировать эффект инструкции на dense-ретриве. Реранк-фаза (prod-релевантная,
для оценки сдвига FLOOR) — отдельно, флагом `--rerank`, только если stage1
показал пользу. НИЧЕГО не включает в прод и не меняет FLOOR/golden/eval_harness.

Конфиг — из env (PG_DSN/OLLAMA_HOST/ACTIVE_EMBED_MODEL), как build_configs().
Запуск (GPU-раннер):  python scripts/query_instruct_ab.py
                      python scripts/query_instruct_ab.py --rerank   # + prod-реранк
"""
from __future__ import annotations
import os
import sys
import statistics

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eval_harness import (  # noqa: E402  (публичный контракт — не трогаем)
    PipelineConfig, GoldenQuery, load_golden, run_config,
    aggregate_by_bucket, bootstrap_delta_ci,
)

# Инструкции для query-side. Пустая строка = baseline (как сейчас в проде).
# EN — каноничная инструкция семейства BGE для retrieval; RU — задачная под домен.
INSTRUCTIONS = {
    "base": "",
    "instr_en": "Represent this sentence for searching relevant passages: ",
    "instr_ru": "Найди карточку алгоритмического приёма, решающего задачу: ",
}


class InstructQueryEmbedder:
    """Делегирует OllamaEmbedder, но к ТЕКСТУ ЗАПРОСА дописывает инструкцию.
    Имя модели и dim проксируются как есть — dense_fn_factory обращается к
    embeddings WHERE model_name=<base.name>, т.е. к тем же карточным векторам."""

    def __init__(self, base, instruction: str):
        self._base = base
        self._instr = instruction

    @property
    def name(self) -> str:
        return self._base.name

    @property
    def dim(self):
        return self._base.dim

    def embed(self, text: str, *, is_query: bool):
        if is_query and self._instr:
            text = self._instr + text
        return self._base.embed(text, is_query=is_query)


def _build(with_rerank: bool):
    from curator.config import settings
    from curator.db import connect
    from curator.embedder import OllamaEmbedder
    from curator.retrieval import dense_fn_factory, sparse_fn_factory

    s = settings()
    conn = connect()
    sparse = sparse_fn_factory(conn)
    rerank = None
    if with_rerank:
        from curator.reranker import FlagReranker, rerank_fn_factory
        rerank = rerank_fn_factory(conn, FlagReranker())

    configs = []
    for tag, instr in INSTRUCTIONS.items():
        emb = OllamaEmbedder(s.active_embed_model)
        if instr:
            emb = InstructQueryEmbedder(emb, instr)
        dense = dense_fn_factory(conn, emb)
        configs.append(PipelineConfig(f"dense_{tag}", dense_fn=dense))
        configs.append(PipelineConfig(f"hybrid_{tag}", dense_fn=dense, sparse_fn=sparse))
        if with_rerank:
            emb_r = OllamaEmbedder(s.active_embed_model)
            if instr:
                emb_r = InstructQueryEmbedder(emb_r, instr)
            dense_r = dense_fn_factory(conn, emb_r)
            configs.append(PipelineConfig(
                f"rerank_{tag}", dense_fn=dense_r, sparse_fn=sparse, rerank_fn=rerank))
    return configs


METRICS = ("recall@10(s1)", "nDCG@10", "MRR")


def main(with_rerank: bool) -> None:
    golden = load_golden("golden_set.yaml")
    configs = _build(with_rerank)
    raw = {c.name: run_config(c, golden) for c in configs}
    agg = {name: aggregate_by_bucket(rows) for name, rows in raw.items()}
    buckets = list(next(iter(agg.values())))
    names = list(agg)

    print(f"\nINSTRUCTIONS: " + " | ".join(f"{k}={v!r}" for k, v in INSTRUCTIONS.items()))
    for metric in METRICS:
        print(f"\n=== {metric} по бакетам (n) ===")
        print(f"{'bucket':<12}{'n':>4}" + "".join(f"{c:>18}" for c in names))
        for b in buckets:
            n = agg[names[0]][b]["n"]
            line = f"{b:<12}{n:>4}"
            for c in names:
                line += f"{agg[c][b][metric]:>18.3f}"
            print(line)

    # bootstrap-CI: каждая инструкция vs base, по семействам (dense/hybrid[/rerank]),
    # на per-query recall@10(s1) и nDCG@10. Фокус — long_ru, плюс ALL и прочие бакеты.
    families = ["dense", "hybrid"] + (["rerank"] if with_rerank else [])
    print("\n=== bootstrap-CI Δ vs base (по бакетам; 0 в CI = ШУМ) ===")
    print("(Δ = instr − base; парно по per-query значениям)")
    for fam in families:
        base_rows = raw[f"{fam}_base"]
        for tag in INSTRUCTIONS:
            if tag == "base":
                continue
            instr_rows = raw[f"{fam}_{tag}"]
            for b in buckets:
                idx = [i for i, r in enumerate(base_rows) if (b == "ALL" or r.bucket == b)]
                for field, label in (("recall10_stage1", "recall@10s1"), ("ndcg10", "nDCG@10")):
                    a = [getattr(base_rows[i], field) for i in idx]
                    c = [getattr(instr_rows[i], field) for i in idx]
                    mean, lo, hi = bootstrap_delta_ci(a, c)
                    sig = "ЗНАЧИМО" if (lo > 0 or hi < 0) else "шум"
                    print(f"  {fam:<7}{tag:<10}{b:<11}{label:<11}"
                          f"base={statistics.mean(a):.3f} Δ={mean:+.3f} "
                          f"CI=[{lo:+.3f},{hi:+.3f}] {sig}")


if __name__ == "__main__":
    main(with_rerank="--rerank" in sys.argv[1:])
