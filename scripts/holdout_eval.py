#!/usr/bin/env python3
"""Независимая проверка поиска: реальные условия задач, которых нет в карточках.

Зачем: golden_set пишут люди, знакомые с карточками, и удачная на нём правка может ничего не
дать на реальных условиях. Набор holdout_ru.jsonl при написании карточек НЕ читать.
Метка задачи одна и получена по ключевым словам editorial, поэтому абсолютные числа занижены
(estimate); сравнивать можно только варианты поиска между собой.

  python scripts/holdout_eval.py --save base.json      # до правки
  python scripts/holdout_eval.py --compare base.json   # после: прирост и 95% интервал
Env: PG_DSN, OLLAMA_HOST, ACTIVE_EMBED_MODEL (bge-m3).
"""
from __future__ import annotations
import argparse
import json
import os
import random
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)


def bootstrap_ci(deltas: list[float], n: int = 2000, seed: int = 0) -> tuple[float, float]:
    """95% интервал среднего прироста по парным разностям."""
    rng = random.Random(seed)
    means = sorted(sum(rng.choices(deltas, k=len(deltas))) / len(deltas) for _ in range(n))
    return means[int(n * 0.025)], means[int(n * 0.975)]


def ranks() -> dict[str, int]:
    from curator.db import connect
    from curator.embedder import OllamaEmbedder
    from curator.retrieval import dense_fn_factory
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT slug, id, representative_problems FROM cards")
    rows = cur.fetchall()
    ids = {slug: cid for slug, cid, _ in rows}
    used = {p for _, _, problems in rows for p in problems or []}
    dense = dense_fn_factory(conn, OllamaEmbedder(os.environ.get("ACTIVE_EMBED_MODEL", "bge-m3")))
    out = {}
    with open(os.path.join(ROOT, "holdout_ru.jsonl"), encoding="utf-8") as f:
        for h in map(json.loads, f):
            if h["problem"] not in used:          # задача попала в карточку: больше не независима
                out[h["problem"]] = dense(h["text"], len(ids)).index(ids[h["slug"]]) + 1
    conn.close()
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--save")
    p.add_argument("--compare")
    a = p.parse_args()
    r = ranks()
    v = list(r.values())
    print(f"задач {len(v)} | top3 {sum(x <= 3 for x in v) / len(v):.3f} | "
          f"top10 {sum(x <= 10 for x in v) / len(v):.3f} | MRR {sum(1 / x for x in v) / len(v):.3f} (estimate)")
    if a.compare:
        with open(a.compare, encoding="utf-8") as f:
            base = json.load(f)
        d = [1 / r[k] - 1 / base[k] for k in r if k in base]
        lo, hi = bootstrap_ci(d)
        verdict = "лучше" if lo > 0 else "хуже" if hi < 0 else "разница не доказана"
        print(f"прирост MRR {sum(d) / len(d):+.3f}, 95% [{lo:+.3f}, {hi:+.3f}] — {verdict}")
    if a.save:
        with open(a.save, "w", encoding="utf-8") as f:
            json.dump(r, f)


if __name__ == "__main__":
    main()
