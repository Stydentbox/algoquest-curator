"""
test_retrieval.py — property-тесты + регресс-гейт (запускается и в CI).

Делится на две группы:
  PROPERTY — инварианты архитектуры (не зависят от «правильности» ранга):
      • длинный запрос (длиннее окна эмбеддера) не роняет пайплайн и деградирует
        ограниченно;
      • детерминизм: один запрос дважды → идентичный результат;
      • бюджет латентности (p95).
  REGRESSION/GATE — пороги на golden-set; именно это блокирует merge в CI.

ВАЖНО про пороги: их НЕЛЬЗЯ выставлять «на глаз» до первого зелёного baseline.
Сначала прогоните активный конфиг, посмотрите числа, и зафиксируйте FLOOR чуть
ниже достигнутого. До калибровки регресс-тесты помечены skip (FLOOR = -1).

Запуск:  pytest test_retrieval.py -v
"""
from __future__ import annotations
import os
import statistics
import time

import pytest

from eval_harness import (
    PipelineConfig, load_golden, run_config,
    recall_at_k, ndcg_at_k,
)

# ---------------------------------------------------------------------------
# КОНФИГ ТЕСТОВ  (калибруется после первого baseline-прогона)
# ---------------------------------------------------------------------------
LATENCY_P95_BUDGET_S = float(os.environ.get("LATENCY_P95_BUDGET_S", "1.5"))  # p95 SLA (GPU-target)
OVERLONG_NDCG_FLOOR  = 0.45         # средний nDCG@10 раздутых запросов (observed 0.554)
MAX_DEGRADATION      = 0.25         # допустимая доля потери среднего nDCG (observed 0.12)
OVERLONG_CORE_TOP    = 3            # карточка «найдена» коротким запросом, если она в топ-3

# Пороги регресс-гейта. Per-bucket калибровка по свежему каноническому прогону
# active_hybrid_rerank на 0d78215 (наблюдаемое − запас ~0.08–0.10; запас named расширен
# по решению владельца). -1 = не откалибровано (тест будет skip).
# observed nDCG@10:   tag 0.950 · named 0.903 · paraphrase 0.820 · crosslang 0.943 · long_ru 0.666
# observed recall@10: tag 0.957 · named 0.933 · paraphrase 0.900 · crosslang 0.950 · long_ru 0.804
RECALL10_FLOOR = {"tag": 0.88, "named": 0.85, "paraphrase": 0.82, "crosslang": 0.87, "long_ru": 0.72}
# floor якорён к active_hybrid_rerank (long_ru observed 0.666). При смене
#  prod-конфига (напр. без reranker) пороги пересчитать — иначе ложный red.
NDCG10_FLOOR   = {"tag": 0.86, "named": 0.79, "paraphrase": 0.73, "crosslang": 0.85, "long_ru": 0.57}

# ---------------------------------------------------------------------------
# PROD_FLOOR — пороги для prod-пути (retrieve_v2: bge-m3 dense-only, без reranker).
# Калиброваны 2027-01-01 на golden_set.yaml (159 запросов, 84 карточки), ближайший из векторов
# карточки и её разделов (curator/retrieval.py: best_vector_sql).
# observed bge-m3 dense: tag R=0.935/N=0.950 · named R=0.971/N=0.950 ·
#   paraphrase R=0.894/N=0.813 · crosslang R=0.983/N=0.936 · long_ru R=0.855/N=0.687
# Запас: Recall−0.08; nDCG−0.10 (tag/crosslang), −0.12 (named/paraphrase/long_ru); вниз до 0.01,
# но не ниже прежнего порога. Проверяет test_prod_floors.
PROD_RECALL10_FLOOR = {"tag": 0.85, "named": 0.89, "paraphrase": 0.81, "crosslang": 0.90, "long_ru": 0.77}
PROD_NDCG10_FLOOR   = {"tag": 0.85, "named": 0.83, "paraphrase": 0.69, "crosslang": 0.83, "long_ru": 0.56}

# Hard-negative, который не должен доминировать (история: dp-foundations).
HARD_NEG_QID  = "long_ru_dp_digit"
HARD_NEG_CARD = 10                  # id карточки dp-foundations (реальный, не placeholder)


# ---------------------------------------------------------------------------
# FIXTURES — подставьте реальные адаптеры (см. ADAPTERS в eval_harness.py).
# Пока адаптеры не подключены, тесты, требующие живого пайплайна, skip-аются.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def golden():
    return load_golden("golden_set.yaml")


@pytest.fixture(scope="session")
def pipeline() -> PipelineConfig | None:
    if not all(os.environ.get(k) for k in ("PG_DSN", "OLLAMA_HOST", "ACTIVE_EMBED_MODEL")):
        return None
    from eval_harness import build_configs
    configs, _ = build_configs()
    return next(c for c in configs if c.name == "active_hybrid_rerank")


@pytest.fixture(scope="session")
def gate_rows(pipeline, golden):
    """Один прогон golden-set на сессию: пороги по бакетам читают одни и те же строки,
    а не повторяют идентичный прогон (детерминизм проверяет test_determinism)."""
    return run_config(pipeline, golden) if pipeline is not None else []


def _require(pipeline):
    if pipeline is None:
        pytest.skip("Пайплайн не подключён: реализуйте адаптеры и fixture `pipeline`.")


def _golden_is_labeled(pipeline, golden) -> bool:
    """True only if golden rel-ids actually resolve in the live pipeline (real card_ids).
    The shipped golden uses placeholder ids → returns False → label-dependent asserts skip."""
    q = next((g for g in golden if g.bucket == "long_ru"), golden[0])
    _, final = pipeline.retrieve(q.text)
    return bool(set(final) & set(q.rel))


# ===========================================================================
# PROPERTY
# ===========================================================================

def test_overlong_query_does_not_crash_and_degrades_gracefully(pipeline, golden):
    """Запрос длиннее окна эмбеддера: не падаем, нужная карточка остаётся в выдаче.

    Проверяем все long_ru-запросы, а не один. Совпадение всего топ-10 не требуем:
    его хвост состоит из нерелевантных карточек и меняется без вреда для ученика."""
    _require(pipeline)
    # «Раздуваем» запрос мусорным, но тематическим хвостом — заведомо длиннее окна.
    bloat = (" Дополнительные пояснения и уточнения к условию задачи." * 400)
    queries = [q for q in golden if q.bucket == "long_ru"]
    labeled = _golden_is_labeled(pipeline, golden)
    core_nd, long_nd, lost, found = [], [], [], 0
    for q in queries:
        _, final_long = pipeline.retrieve(q.text + bloat)   # не должно бросить исключение
        assert final_long, f"Пустой результат на длинном запросе {q.qid}"
        if not labeled:
            continue
        _, final_core = pipeline.retrieve(q.text)
        top = max(q.rel.values())
        best = {c for c, grade in q.rel.items() if grade == top}
        if best & set(final_core[:OVERLONG_CORE_TOP]):
            found += 1
            if not best & set(final_long[:10]):
                lost.append(q.qid)
        core_nd.append(ndcg_at_k(final_core, q.rel, 10))
        long_nd.append(ndcg_at_k(final_long, q.rel, 10))
    if not labeled:
        pytest.skip("golden-set не размечен реальными card_id — проверка ранга откладывается")
    assert found, "ни одна карточка не найдена коротким запросом — тест был бы вакуумным"
    assert not lost, f"раздутый запрос вытеснил нужную карточку из топ-10: {lost}"
    core, long_ = statistics.mean(core_nd), statistics.mean(long_nd)
    assert long_ >= OVERLONG_NDCG_FLOOR, f"средний nDCG длинных запросов {long_:.3f}"
    assert long_ >= core * (1 - MAX_DEGRADATION), f"nDCG просел с {core:.3f} до {long_:.3f}"


def test_determinism(pipeline, golden):
    """Один и тот же запрос дважды → идентичный порядок результатов."""
    _require(pipeline)
    q = golden[0]
    _, a = pipeline.retrieve(q.text)
    _, b = pipeline.retrieve(q.text)
    assert a == b, "Недетерминированный результат — проверьте temp=0 и стабильность HNSW/реранкера"


def test_latency_budget(pipeline, golden):
    """p95 латентности retrieve() в пределах бюджета.
    SLA целится в GPU-раннер (CI: self-hosted gpu); кросс-энкодер на CPU без CUDA
    физически не уложится в 1.5s, поэтому на не-GPU пропускаем (порог не ослабляется —
    он остаётся в силе там, где применим). Бюджет переопределяется env LATENCY_P95_BUDGET_S."""
    _require(pipeline)
    try:
        import torch
        on_gpu = torch.cuda.is_available()
    except Exception:
        on_gpu = False
    if not on_gpu:
        pytest.skip(f"латентный SLA {LATENCY_P95_BUDGET_S}s целится в GPU; на CPU не меряем")
    timings = []
    for q in golden:
        t0 = time.perf_counter()
        pipeline.retrieve(q.text)
        timings.append(time.perf_counter() - t0)
    timings.sort()
    p95 = timings[int(0.95 * (len(timings) - 1))]
    assert p95 <= LATENCY_P95_BUDGET_S, f"p95={p95:.2f}s > бюджета {LATENCY_P95_BUDGET_S}s"


# ===========================================================================
# REGRESSION / GATE
# ===========================================================================

def _bucket_mean(rows, bucket, attr):
    vals = [getattr(r, attr) for r in rows if r.bucket == bucket]
    return statistics.mean(vals) if vals else 0.0


@pytest.mark.parametrize("bucket,floor", list(RECALL10_FLOOR.items()))
def test_gate_recall_floor(pipeline, gate_rows, bucket, floor):
    """Recall@10 стадии 1 не ниже порога на критичных бакетах (потолок recall)."""
    _require(pipeline)
    if floor < 0:
        pytest.skip(f"RECALL10_FLOOR[{bucket}] не откалиброван")
    got = _bucket_mean(gate_rows, bucket, "recall10_stage1")
    assert got >= floor, f"recall@10(s1) {bucket}={got:.3f} < {floor}"


@pytest.mark.parametrize("bucket,floor", list(NDCG10_FLOOR.items()))
def test_gate_ndcg_floor(pipeline, gate_rows, bucket, floor):
    """nDCG@10 после rerank не ниже порога на целевом бакете."""
    _require(pipeline)
    if floor < 0:
        pytest.skip(f"NDCG10_FLOOR[{bucket}] не откалиброван")
    got = _bucket_mean(gate_rows, bucket, "ndcg10")
    assert got >= floor, f"nDCG@10 {bucket}={got:.3f} < {floor}"


def test_prod_floors(golden):
    """Prod-путь (dense без reranker) держит пороги по каждому бакету."""
    if not (os.environ.get("PG_DSN") and os.environ.get("OLLAMA_HOST")):
        pytest.skip("нужны БД + Ollama")
    from curator.db import connect
    from curator.embedder import OllamaEmbedder
    from curator.retrieval import dense_fn_factory
    conn = connect()
    rows = run_config(PipelineConfig("prod", dense_fn=dense_fn_factory(conn, OllamaEmbedder("bge-m3"))), golden)
    conn.close()
    got = {b: (_bucket_mean(rows, b, "recall10_stage1"), _bucket_mean(rows, b, "ndcg10"))
           for b in PROD_RECALL10_FLOOR}
    low = {b: v for b, v in got.items() if v[0] < PROD_RECALL10_FLOOR[b] or v[1] < PROD_NDCG10_FLOOR[b]}
    assert not low, f"ниже порога (Recall@10, nDCG@10): {low}"


def test_gate_hard_negative_not_dominant(pipeline, golden):
    """dp-foundations не должен доминировать. НЕвакуумный гейт: доказываем, что приманка
    реально извлекается и присутствует в выдаче, но релевантная карточка ранжируется выше.

    Проверяет: (1) HARD_NEG_CARD — это dp-foundations; (2) она извлечена в stage1;
    (3) осталась в final; (4) в final есть хотя бы одна релевантная карточка;
    (5) лучшая релевантная стоит ВЫШЕ приманки."""
    _require(pipeline)
    if not _golden_is_labeled(pipeline, golden):
        pytest.skip("golden-set не размечен реальными card_id — gate откладывается")
    q = next((g for g in golden if g.qid == HARD_NEG_QID), None)
    if q is None:
        pytest.skip(f"Нет запроса {HARD_NEG_QID} в golden-set")

    # (1) HARD_NEG_CARD действительно dp-foundations (иначе гейт бессмыслен)
    import psycopg2
    con = psycopg2.connect(os.environ["PG_DSN"]); cur = con.cursor()
    cur.execute("SELECT slug FROM cards WHERE id=%s", (HARD_NEG_CARD,))
    row = cur.fetchone(); cur.close(); con.close()
    assert row and row[0] == "dp-foundations", f"HARD_NEG_CARD={HARD_NEG_CARD} != dp-foundations"

    stage1, final = pipeline.retrieve(q.text)
    # (2)/(3) приманка реально извлечена и присутствует в выдаче (иначе тест вакуумный)
    assert HARD_NEG_CARD in stage1, "dp-foundations не извлечена в stage1 — гейт был бы вакуумным"
    assert HARD_NEG_CARD in final, "dp-foundations выпала из final — гейт был бы вакуумным"
    # (4) есть релевантная карточка в final
    rel_in_final = [c for c in final if c in q.rel]
    assert rel_in_final, "нет ни одной релевантной карточки в final"
    # (5) лучшая релевантная ранжируется ВЫШЕ приманки
    best_rel = min(rel_in_final, key=lambda c: final.index(c))
    assert final.index(best_rel) < final.index(HARD_NEG_CARD), (
        f"dp-foundations (idx {final.index(HARD_NEG_CARD)}) доминирует над "
        f"релевантной {best_rel} (idx {final.index(best_rel)})")
