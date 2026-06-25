"""build_golden.py — resolver from golden_queries.yaml (technique slugs) to card_id.

Phase A (`propose`): for each technique slug, find candidate card(s) in the real cards table
by exact slug match + ILIKE over technique / technique_ru / aliases. Write candidates +
a suggested `pick` to golden_mapping_review.yaml for HUMAN confirmation; techniques with no
candidate -> UNMATCHED (corpus gaps, not errors). Does NOT generate golden_set.yaml.

Phase B (`build`): after the human edits golden_mapping_review.yaml (confirms each `pick`),
assemble golden_set.yaml in the eval_harness contract (integer card_id -> grade), preserving
bucket and resolving hard_negatives to card_ids. The eval_harness math/contract is untouched.

Card_ids are NEVER invented — they come only from the live cards table.
"""
from __future__ import annotations
import re
import sys

import yaml

# connectors only — must not drive a match (technique tokens are otherwise meaningful)
STOP = {"on", "of", "by", "the", "to", "in", "for", "and", "or", "a", "an", "with",
        "и", "на", "по", "для", "с", "в", "о", "к", "из", "за"}

REVIEW_PATH = "golden_mapping_review.yaml"


def _tech_tokens(tech_slug: str) -> list[str]:
    return [t for t in tech_slug.lower().split("-") if len(t) >= 2 and t not in STOP]


def card_blob(card: dict) -> str:
    """Lowercased technique + technique_ru + aliases — the text ILIKE searches."""
    parts = [card.get("technique") or "", card.get("technique_ru") or ""]
    parts += list(card.get("aliases") or [])
    return " ".join(parts).lower()


def cover(tech_slug: str, blob: str) -> float:
    """Fraction of technique tokens present (case-insensitive substring == ILIKE) in blob."""
    tt = _tech_tokens(tech_slug)
    if not tt:
        return 0.0
    return sum(1 for t in tt if t in blob) / len(tt)


def candidates(tech_slug: str, cards: list[dict], cap: int = 4) -> list[dict]:
    """Ranked candidate cards: exact slug match first, then ILIKE token coverage."""
    scored = []
    for c in cards:
        exact = (c["slug"] == tech_slug)
        cov = round(cover(tech_slug, c["_blob"]), 2)
        if exact or cov > 0:
            scored.append({"card_id": c["id"], "slug": c["slug"], "cover": (1.0 if exact else cov),
                           "exact": exact})
    scored.sort(key=lambda x: (x["exact"], x["cover"], -len(x["slug"])), reverse=True)
    return scored[:cap]


def suggest_pick(cands: list[dict]) -> int | None:
    """Auto-suggest only when unambiguous: an exact slug, or a unique top coverage >= 0.5."""
    if not cands:
        return None
    if cands[0]["exact"]:
        return cands[0]["card_id"]
    top = cands[0]["cover"]
    if top >= 0.5 and sum(1 for c in cands if c["cover"] == top) == 1:
        return cands[0]["card_id"]
    return None  # ambiguous -> human picks


def collect_techniques(queries: list[dict]) -> list[str]:
    seen: dict[str, None] = {}
    for q in queries:
        for t in (q.get("relevant_techniques") or {}):
            seen.setdefault(t, None)
        for t in (q.get("hard_negatives") or []):
            seen.setdefault(t, None)
    return list(seen)


def propose_review(cards: list[dict], techniques: list[str]) -> dict:
    for c in cards:
        c["_blob"] = card_blob(c)
    techs, unmatched = {}, []
    for tech in sorted(techniques):
        cands = candidates(tech, cards)
        if not cands:
            unmatched.append(tech)
            continue
        techs[tech] = {"pick": suggest_pick(cands),
                       "candidates": [{"card_id": c["card_id"], "slug": c["slug"], "cover": c["cover"]}
                                      for c in cands]}
    return {"techniques": techs, "unmatched": unmatched}


def load_cards(conn) -> list[dict]:
    cur = conn.cursor()
    cur.execute("SELECT id, slug, technique, technique_ru, aliases FROM cards ORDER BY id")
    rows = [{"id": r[0], "slug": r[1], "technique": r[2], "technique_ru": r[3], "aliases": r[4]}
            for r in cur.fetchall()]
    cur.close()
    return rows


# --------------------------------------------------------------------------- Phase B
def build_golden_set(queries: list[dict], mapping: dict[str, int]) -> tuple[list[dict], list[str]]:
    """Translate relevant_techniques -> relevant {card_id: grade} via confirmed mapping.
    Max grade wins on collision. Drop queries with no resolved relevant card."""
    out, dropped = [], []
    for q in queries:
        rel: dict[int, int] = {}
        for tech, grade in (q.get("relevant_techniques") or {}).items():
            cid = mapping.get(tech)
            if cid is None:
                continue
            rel[cid] = max(rel.get(cid, 0), int(grade))
        if not rel:
            dropped.append(q["id"])
            continue
        entry = {"id": q["id"], "bucket": q["bucket"], "text": q["text"].strip(), "relevant": rel}
        hn = sorted({mapping[t] for t in (q.get("hard_negatives") or []) if t in mapping})
        if hn:
            entry["hard_negatives"] = hn   # for test_retrieval hard-negative gate
        out.append(entry)
    return out, dropped


def load_confirmed_mapping(path: str = REVIEW_PATH) -> dict[str, int]:
    """Read confirmed picks from the (human-edited) review file: technique -> pick (non-null)."""
    data = yaml.safe_load(open(path, encoding="utf-8"))
    return {t: v["pick"] for t, v in (data.get("techniques") or {}).items() if v.get("pick") is not None}


def build(queries_path: str = "golden_queries.yaml", review_path: str = REVIEW_PATH,
          out_path: str = "golden_set.yaml") -> dict:
    queries = yaml.safe_load(open(queries_path, encoding="utf-8"))["queries"]
    mapping = load_confirmed_mapping(review_path)
    built, dropped = build_golden_set(queries, mapping)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("# golden_set.yaml — СГЕНЕРИРОВАН build_golden.py build из golden_queries.yaml +\n")
        f.write("# подтверждённого golden_mapping_review.yaml. Не править вручную.\n")
        yaml.safe_dump({"queries": built}, f, allow_unicode=True, sort_keys=False)
    by_bucket: dict[str, int] = {}
    for e in built:
        by_bucket[e["bucket"]] = by_bucket.get(e["bucket"], 0) + 1
    return {"built": len(built), "dropped": len(dropped), "dropped_qids": dropped, "by_bucket": by_bucket,
            "n_mapped": len(mapping)}


def propose(conn, queries_path: str = "golden_queries.yaml") -> dict:
    queries = yaml.safe_load(open(queries_path, encoding="utf-8"))["queries"]
    cards = load_cards(conn)
    res = propose_review(cards, collect_techniques(queries))
    res["_stats"] = {"n_queries": len(queries),
                     "n_techniques": len(res["techniques"]) + len(res["unmatched"]),
                     "n_resolved": sum(1 for v in res["techniques"].values() if v["pick"] is not None),
                     "n_ambiguous": sum(1 for v in res["techniques"].values() if v["pick"] is None),
                     "n_unmatched": len(res["unmatched"]), "n_cards": len(cards)}
    return res


def _print_report(res: dict) -> None:
    auto = {t: v for t, v in res["techniques"].items() if v["pick"] is not None}
    ambi = {t: v for t, v in res["techniques"].items() if v["pick"] is None}
    print(f"\n=== AUTO-PICK (exact / уникальный ILIKE) : {len(auto)} — подтверди ===")
    for t, v in sorted(auto.items()):
        c0 = v["candidates"][0]
        print(f"  {t:26} -> pick id={v['pick']:>3}  {c0['slug']:32} [cover={c0['cover']}]")
    print(f"\n=== AMBIGUOUS (несколько кандидатов, pick=null) — ВЫБЕРИ card_id : {len(ambi)} ===")
    for t, v in sorted(ambi.items()):
        cs = ", ".join(f"{c['card_id']}:{c['slug']}({c['cover']})" for c in v["candidates"])
        print(f"  {t:26} -> {cs}")
    print(f"\n=== UNMATCHED (нет карточки в корпусе) : {len(res['unmatched'])} ===")
    print("  " + ", ".join(res["unmatched"]))


if __name__ == "__main__":
    from db import connect  # type: ignore
    cmd = sys.argv[1] if len(sys.argv) > 1 else "propose"
    if cmd == "build":
        stats = build()
        print(f"built {stats['built']} queries -> golden_set.yaml; dropped {stats['dropped']} "
              f"(unresolved); mapped techniques: {stats['n_mapped']}")
        print("by bucket:", stats["by_bucket"])
        sys.exit(0)
    if cmd != "propose":
        sys.exit("usage: build_golden.py [propose|build]")
    res = propose(connect())
    print("STATS:", res["_stats"])
    _print_report(res)
    review = {
        "_note": "ПОДТВЕРДИ: в каждой технике поле pick = верный card_id (или null=UNMATCHED). "
                 "candidates — отсортированы. Phase B (build) берёт pick.",
        "stats": res["_stats"],
        "techniques": res["techniques"],
        "unmatched": res["unmatched"],
    }
    with open(REVIEW_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(review, f, allow_unicode=True, sort_keys=False)
    print(f"\n→ {REVIEW_PATH} записан (golden_set.yaml НЕ сгенерирован). Подтверди pick'и и скажи — запущу Phase B.")
