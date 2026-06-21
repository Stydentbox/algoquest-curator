from graph import extract_edges, EDGE_TYPES


def test_edge_types_are_canonical():
    assert EDGE_TYPES == ("prerequisite", "next-step", "alternative")


def test_extract_directed_and_symmetric():
    cards = [
        ("a", {"next_steps": ["b"], "alternatives": ["c"]}),
        ("b", {"prerequisite_techniques": ["a"]}),
        ("c", {}),
    ]
    edges = extract_edges(cards)
    assert ("a", "b", "next-step") in edges
    assert ("b", "a", "prerequisite") in edges
    assert ("a", "c", "alternative") in edges
    assert ("c", "a", "alternative") in edges   # симметрия
    assert edges == sorted(set(edges))           # отсортировано и без дублей


def test_missing_fields_yield_no_edges():
    assert extract_edges([("x", {})]) == []
