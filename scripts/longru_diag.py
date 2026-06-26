"""long_ru recall@10(stage1) diagnosis — READ-ONLY over live DB.
Builds stage1 = dense(active bge-m3) + sparse, fused (rrf), exactly like the
production pipeline's stage1. For each long_ru golden query finds rel cards that
fall outside top-10, records their actual rank in stage1, and pulls signals to
categorize the miss. Prints a stdout summary and dumps longru_misses.json next
to this script (gitignored — runtime artifact, not part of the repo).

Воспроизведение диагностики из docs/retrieval-v2-longru-recall-diagnosis.md.
Конфиг — из env (PG_DSN/OLLAMA_HOST/ACTIVE_EMBED_MODEL), как и retrieval_diag.py.
Запуск:  python scripts/longru_diag.py
"""
import os, re, json, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from curator.config import settings
from curator.db import connect
from curator.embedder import OllamaEmbedder
from curator.retrieval import dense_fn_factory, sparse_fn_factory
from eval_harness import PipelineConfig, load_golden, rrf_fuse, recall_at_k

s = settings()
conn = connect()
cur = conn.cursor()

# --- introspect cards columns ---
cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='cards' ORDER BY ordinal_position")
card_cols = [r[0] for r in cur.fetchall()]
print("CARDS_COLUMNS:", card_cols)
cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='embeddings' ORDER BY ordinal_position")
print("EMBEDDINGS_COLUMNS:", [r[0] for r in cur.fetchall()])

def cyr_ratio(t):
    if not t: return 0.0
    letters = re.findall(r"[A-Za-zА-Яа-яЁё]", t)
    if not letters: return 0.0
    cyr = re.findall(r"[А-Яа-яЁё]", t)
    return len(cyr) / len(letters)

# pick a text/content column for language signal
content_col = next((c for c in ("content","idea_ru","body","text","technique") if c in card_cols), None)

def card_info(cid):
    cur.execute(f"SELECT id, slug, {content_col} FROM cards WHERE id=%s", (cid,))
    row = cur.fetchone()
    if not row: return None
    cid_, slug, content = row
    # embedded under active model?
    cur.execute("SELECT 1 FROM embeddings WHERE card_id=%s AND model_name=%s LIMIT 1", (cid, s.active_embed_model))
    embedded = cur.fetchone() is not None
    return {"id": cid_, "slug": slug, "content_len": len(content or ""),
            "cyr": round(cyr_ratio(content or ""), 2), "embedded_active": embedded}

dense = dense_fn_factory(conn, OllamaEmbedder(s.active_embed_model))
sparse = sparse_fn_factory(conn)
cfg = PipelineConfig("stage1", dense_fn=dense, sparse_fn=sparse, k_recall=100)
# separate single-source rankings for diagnosis
dense_only = PipelineConfig("dense", dense_fn=dense, k_recall=100)
sparse_only = PipelineConfig("sparse", sparse_fn=sparse, k_recall=100)

golden = [g for g in load_golden("golden_set.yaml") if g.bucket == "long_ru"]
print(f"LONGRU_QUERIES: {len(golden)}")

def rank_of(cid, ranking):
    return ranking.index(cid) if cid in ranking else None

misses = []
# @10 — гейтовая метрика (как в eval_harness, НЕ меняем гейт здесь).
# @20/@30 — ТОЛЬКО диагностика: показывают, насколько «ближние» промахи
# (все наблюдаемые rel-промахи long_ru лежат на ранге <=26).
RECALL_KS = (10, 20, 30)
recalls = {k: [] for k in RECALL_KS}
for q in golden:
    stage1, _ = cfg.retrieve(q.text)
    stage1_d, _ = dense_only.retrieve(q.text)
    stage1_s, _ = sparse_only.retrieve(q.text)
    rel_ids = [cid for cid, g in q.rel.items() if g > 0]
    top10 = set(stage1[:10])
    rec = recall_at_k(stage1, q.rel, 10)
    for k in RECALL_KS:
        recalls[k].append(recall_at_k(stage1, q.rel, k))
    missing = [cid for cid in rel_ids if cid not in top10]
    if missing:
        miss_detail = []
        for cid in missing:
            info = card_info(cid)
            miss_detail.append({
                "rel_id": cid,
                "card": info,
                "rank_fused": rank_of(cid, stage1),
                "rank_dense": rank_of(cid, stage1_d),
                "rank_sparse": rank_of(cid, stage1_s),
            })
        misses.append({
            "qid": q.qid, "text": q.text,
            "qlen_chars": len(q.text), "q_cyr": round(cyr_ratio(q.text), 2),
            "rel_ids": rel_ids, "recall10": round(rec, 3),
            "top10_returned": stage1[:10],
            "missing": miss_detail,
        })

mean = {k: sum(v) / len(v) for k, v in recalls.items()}
print(f"MEAN_RECALL10_STAGE1: {mean[10]:.4f}  (GATE metric)")
print("DIAGNOSTIC recall@k(stage1) — NOT a gate (measures how near the misses are):")
for k in RECALL_KS:
    print(f"  recall@{k}(stage1): {mean[k]:.4f}")
print(f"N_QUERIES_WITH_MISS: {len(misses)}")
outpath = os.path.join(os.path.dirname(__file__), "longru_misses.json")
with open(outpath, "w", encoding="utf-8") as f:
    json.dump({"mean_recall_stage1": {str(k): mean[k] for k in RECALL_KS},
               "mean_recall10_stage1": mean[10],
               "n_longru": len(golden), "n_with_miss": len(misses),
               "content_col": content_col, "misses": misses}, f, ensure_ascii=False, indent=1)
print("WROTE:", outpath)
cur.close(); conn.close()
