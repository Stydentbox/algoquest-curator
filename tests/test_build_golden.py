from curator.build_golden import (propose_mapping, collect_techniques, score_match,
                                   card_token_set, build_golden_set)


CARDS = [
    {"id": 1, "slug": "dsu-union-find", "technique": "Система непересекающихся множеств (DSU / union-find)",
     "aliases": ["disjoint set union / union-find"]},
    {"id": 2, "slug": "heavy-light-decomposition", "technique": "Тяжёло-лёгкая декомпозиция (HLD)",
     "aliases": ["heavy-light decomposition", "HLD"]},
    {"id": 3, "slug": "prefix-function-kmp", "technique": "Префикс-функция и алгоритм КМП",
     "aliases": ["prefix function", "KMP"]},
]


def test_known_slugs_resolve():
    res = propose_mapping([dict(c) for c in CARDS], ["dsu", "hld", "kmp", "prefix-function", "treap"])
    # slug-evidence matches → CONFIDENT
    assert res["matched"]["dsu"]["card_id"] == 1
    assert res["matched"]["kmp"]["card_id"] == 3
    assert res["matched"]["prefix-function"]["card_id"] == 3
    # alias-only abbreviation (slug has no "hld") → REVIEW for human eyes, not auto-confident
    assert res["review"]["hld"]["card_id"] == 2 and res["review"]["hld"]["why"] == "alias-only"
    assert "treap" in res["unmatched"]                    # no card in corpus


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
    assert q1["relevant"] == {4: 3} and q1["text"] == "bridges"   # collision -> max grade, text stripped
    q2 = next(e for e in built if e["id"] == "q2")
    assert q2["relevant"] == {9: 3} and q2["hard_negatives"] == [10]   # knapsack unmapped, dp-foundations->10


def test_generic_dp_token_does_not_drive_match():
    # "dp" is in STOP, so a bare dp-* slug must match on its specific token, not "dp"
    toks = card_token_set("dp-bitmask-subsets", "ДП по подмножествам", ["bitmask dp"])
    assert "dp" not in toks and "bitmask" in toks
    assert score_match("bitmask-dp", toks) == 1.0
