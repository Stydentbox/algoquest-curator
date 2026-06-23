"""build_golden.py — resolver from golden_queries.yaml (technique slugs) to card_id.

Phase A (this module's default CLI): propose a technique-slug -> card_id mapping by
transparent token overlap against cards.slug / technique / aliases, print it grouped by
confidence, and write `golden_mapping.proposed.yaml` for HUMAN review. Does NOT build
golden_set.yaml — that is Phase B (build_golden.py build), gated on the confirmed mapping.

Techniques with no good card -> UNMATCHED (corpus gaps, not errors).
"""
from __future__ import annotations
import re
import sys

import yaml

# generic tokens that must not drive a match (RU + EN connectors / weak words)
STOP = {
    "on", "of", "by", "the", "to", "in", "for", "and", "or", "a", "an", "with",
    "и", "на", "по", "для", "с", "в", "о", "к", "из", "за",
    "dp",  # too generic across many cards; require a stronger token to match DP techniques
}

CONFIDENT = 0.60   # >= -> auto-proposed match
REVIEW = 0.30      # [REVIEW, CONFIDENT) -> show candidate, human confirms or marks unmatched


def _tokens(text: str) -> set[str]:
    toks = re.findall(r"[a-zA-Zа-яёА-ЯЁ0-9]+", (text or "").lower())
    return {t for t in toks if len(t) >= 2 and t not in STOP}


def slug_token_set(slug: str) -> set[str]:
    return {t for t in slug.lower().split("-") if len(t) >= 2 and t not in STOP}


def card_token_set(slug: str, technique: str, aliases: list[str]) -> set[str]:
    toks: set[str] = set(slug_token_set(slug))
    toks |= _tokens(technique)
    for a in aliases or []:
        toks |= _tokens(a)
    return toks


def _tech_tokens(tech_slug: str) -> set[str]:
    return {t for t in tech_slug.lower().split("-") if len(t) >= 2 and t not in STOP}


def score_match(tech_slug: str, card_tokens: set[str]) -> float:
    """Recall of tech tokens over a card's full token set (technique/aliases/slug)."""
    tt = _tech_tokens(tech_slug)
    if not tt:
        return 0.0
    return len(tt & card_tokens) / len(tt)


def best_match(tech_slug: str, cards: list[dict]) -> tuple[dict | None, float, float, int]:
    """Return (best_card, text_cov, slug_cov, n_top_ties). Ranked by (text_cov, slug_cov);
    slug_cov is recall over the card's SLUG tokens only — the strongest identity signal."""
    tt = _tech_tokens(tech_slug)
    if not tt:
        return None, 0.0, 0.0, 0
    scored = []
    for c in cards:
        text = len(tt & c["_tokens"]) / len(tt)
        slug = len(tt & c["_slug_tokens"]) / len(tt)
        scored.append((text, slug, c))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    top_text, top_slug, best = scored[0]
    n_ties = sum(1 for t, s, _ in scored if t == top_text and s == top_slug)
    return best, top_text, top_slug, n_ties


def collect_techniques(queries: list[dict]) -> list[str]:
    seen: dict[str, None] = {}
    for q in queries:
        for t in (q.get("relevant_techniques") or {}):
            seen.setdefault(t, None)
        for t in (q.get("hard_negatives") or []):
            seen.setdefault(t, None)
    return list(seen)


def propose_mapping(cards: list[dict], techniques: list[str]) -> dict:
    for c in cards:
        c["_tokens"] = card_token_set(c["slug"], c.get("technique", ""), c.get("aliases") or [])
        c["_slug_tokens"] = slug_token_set(c["slug"])
    matched, review, unmatched = {}, {}, []
    for tech in sorted(techniques):
        card, text, slug, n_ties = best_match(tech, cards)
        if card is None or text < REVIEW:
            unmatched.append(tech)
            continue
        rec = {"card_id": card["id"], "card_slug": card["slug"],
               "text": round(text, 2), "slug": round(slug, 2)}
        # CONFIDENT only with slug evidence (exact-ish identity) AND a unique top candidate.
        # Alias-only matches (slug=0, e.g. abbreviations) and ambiguous ties go to REVIEW.
        if text >= CONFIDENT and slug >= 0.5 and n_ties == 1:
            matched[tech] = rec
        else:
            rec["why"] = ("ambiguous-tie" if n_ties > 1 else
                          "alias-only" if slug < 0.5 else "low-text")
            review[tech] = rec
    return {"matched": matched, "review": review, "unmatched": unmatched}


def load_cards(conn) -> list[dict]:
    cur = conn.cursor()
    cur.execute("SELECT id, slug, technique, aliases FROM cards ORDER BY id")
    rows = [{"id": r[0], "slug": r[1], "technique": r[2], "aliases": r[3]} for r in cur.fetchall()]
    cur.close()
    return rows


def _print_report(res: dict) -> None:
    print(f"\n=== MATCHED (slug-evidence, unique) : {len(res['matched'])} ===")
    for t, m in sorted(res["matched"].items()):
        print(f"  {t:26} -> id={m['card_id']:>3}  {m['card_slug']:32} [text={m['text']} slug={m['slug']}]")
    print(f"\n=== REVIEW — подтверди ДА или отметь UNMATCHED : {len(res['review'])} ===")
    for t, m in sorted(res["review"].items()):
        print(f"  {t:26} -> id={m['card_id']:>3}  {m['card_slug']:32} [text={m['text']} slug={m['slug']}] {m.get('why','')} ??")
    print(f"\n=== UNMATCHED (нет карточки в корпусе) : {len(res['unmatched'])} ===")
    print("  " + ", ".join(res["unmatched"]))


def build_golden_set(queries: list[dict], mapping: dict[str, int]) -> tuple[list[dict], list[str]]:
    """Translate relevant_techniques -> relevant {card_id: grade} via confirmed mapping.
    Max grade wins on collision (two techniques -> same card). Drop queries with no resolved
    relevant card (cannot be evaluated against this corpus). Returns (built, dropped_qids)."""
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
            entry["hard_negatives"] = hn   # ignored by eval_harness; kept for Phase D / docs
        out.append(entry)
    return out, dropped


def build(queries_path: str = "golden_queries.yaml",
          mapping_path: str = "golden_mapping.confirmed.yaml",
          out_path: str = "golden_set.yaml") -> dict:
    queries = yaml.safe_load(open(queries_path, encoding="utf-8"))["queries"]
    mapping = yaml.safe_load(open(mapping_path, encoding="utf-8"))["mapping"]
    built, dropped = build_golden_set(queries, mapping)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("# golden_set.yaml — СГЕНЕРИРОВАН build_golden.py build из golden_queries.yaml\n")
        f.write("# + golden_mapping.confirmed.yaml. Не править вручную; правь источник + маппинг.\n")
        yaml.safe_dump({"queries": built}, f, allow_unicode=True, sort_keys=False)
    by_bucket: dict[str, int] = {}
    for e in built:
        by_bucket[e["bucket"]] = by_bucket.get(e["bucket"], 0) + 1
    return {"built": len(built), "dropped": len(dropped), "dropped_qids": dropped, "by_bucket": by_bucket}


def propose(conn, queries_path: str = "golden_queries.yaml") -> dict:
    queries = yaml.safe_load(open(queries_path, encoding="utf-8"))["queries"]
    cards = load_cards(conn)
    techs = collect_techniques(queries)
    res = propose_mapping(cards, techs)
    res["_stats"] = {"n_queries": len(queries), "n_techniques": len(techs), "n_cards": len(cards)}
    return res


if __name__ == "__main__":
    from db import connect  # type: ignore
    cmd = sys.argv[1] if len(sys.argv) > 1 else "propose"
    if cmd == "build":
        stats = build()
        print(f"built {stats['built']} queries -> golden_set.yaml; dropped {stats['dropped']} (unresolved)")
        print("by bucket:", stats["by_bucket"])
        if stats["dropped_qids"]:
            print("dropped:", ", ".join(stats["dropped_qids"]))
        sys.exit(0)
    if cmd != "propose":
        sys.exit("usage: build_golden.py [propose|build]")
    res = propose(connect())
    _print_report(res)
    # human-editable proposal artifact; mapping = matched (+ review entries the human keeps)
    proposal = {
        "_note": "ПОДТВЕРДИ/ПОПРАВЬ. mapping: tech_slug -> card_id. Удали неверные, перенеси нужные из review.",
        "stats": res["_stats"],
        "mapping": {t: m["card_id"] for t, m in res["matched"].items()},
        "review": {t: m["card_id"] for t, m in res["review"].items()},
        "unmatched": res["unmatched"],
    }
    with open("golden_mapping.proposed.yaml", "w", encoding="utf-8") as f:
        yaml.safe_dump(proposal, f, allow_unicode=True, sort_keys=False)
    print("\n→ Предложение записано в golden_mapping.proposed.yaml (golden_set.yaml НЕ сгенерирован).")
