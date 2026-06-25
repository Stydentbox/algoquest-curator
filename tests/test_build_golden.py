from curator.build_golden import (propose_review, collect_techniques, cover, card_blob,
                                  candidates, suggest_pick, build_golden_set)


CARDS = [
    {"id": 13, "slug": "dsu-union-find", "technique": "Система непересекающихся множеств (DSU / union-find)",
     "technique_ru": "Система непересекающихся множеств", "aliases": ["disjoint set union / union-find"]},
    {"id": 22, "slug": "heavy-light-decomposition", "technique": "Тяжёло-лёгкая декомпозиция (HLD)",
     "technique_ru": "Тяжёло-лёгкая декомпозиция", "aliases": ["heavy-light decomposition", "HLD"]},
    {"id": 28, "slug": "mst-kruskal", "technique": "Остовное дерево минимального веса (Краскал + DSU)",
     "technique_ru": "Остовное дерево минимального веса", "aliases": ["Kruskal MST via DSU"]},
    {"id": 47, "slug": "z-function", "technique": "Z-функция", "technique_ru": "Z-функция", "aliases": ["z function"]},
]
for c in CARDS:
    c["_blob"] = card_blob(c)


def test_exact_slug_wins():
    cands = candidates("z-function", CARDS)
    assert cands[0]["card_id"] == 47 and cands[0]["exact"] is True
    assert suggest_pick(cands) == 47


def test_ambiguous_multi_candidate_needs_human():
    # "dsu" ILIKE-matches dsu-union-find (alias) AND mst-kruskal (alias "via DSU") -> ambiguous
    cands = candidates("dsu", CARDS)
    ids = [c["card_id"] for c in cands]
    assert 13 in ids and 28 in ids
    assert suggest_pick(cands) is None        # both cover 1.0 -> human must pick
    # "hld" matches only heavy-light (alias "HLD") -> unique auto-pick
    assert suggest_pick(candidates("hld", CARDS)) == 22


def test_unmatched_and_ambiguous_grouping():
    res = propose_review([dict(c) for c in CARDS], ["hld", "dsu", "treap"])
    assert res["techniques"]["hld"]["pick"] == 22         # unique
    assert res["techniques"]["dsu"]["pick"] is None       # ambiguous, candidates listed
    assert {c["card_id"] for c in res["techniques"]["dsu"]["candidates"]} >= {13, 28}
    assert "treap" in res["unmatched"]


def test_collect_includes_hard_negatives():
    queries = [{"relevant_techniques": {"digit-dp": 3}, "hard_negatives": ["dp-foundations"]}]
    techs = collect_techniques(queries)
    assert "digit-dp" in techs and "dp-foundations" in techs


def test_build_translates_collides_and_drops():
    queries = [
        {"id": "q1", "bucket": "tag", "text": "  bridges  ",
         "relevant_techniques": {"bridges": 3, "articulation-points": 2}},   # both -> 4, max=3
        {"id": "q2", "bucket": "long_ru", "text": "digit",
         "relevant_techniques": {"digit-dp": 3}, "hard_negatives": ["dp-foundations", "knapsack"]},
        {"id": "q3", "bucket": "tag", "text": "gone",
         "relevant_techniques": {"treap": 3}},                                # unmapped -> dropped
    ]
    mapping = {"bridges": 4, "articulation-points": 4, "digit-dp": 9, "dp-foundations": 10}
    built, dropped = build_golden_set(queries, mapping)
    assert dropped == ["q3"]
    q1 = next(e for e in built if e["id"] == "q1")
    assert q1["relevant"] == {4: 3} and q1["text"] == "bridges"
    q2 = next(e for e in built if e["id"] == "q2")
    assert q2["relevant"] == {9: 3} and q2["hard_negatives"] == [10]
