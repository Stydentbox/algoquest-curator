from build_graph import load_cards


def test_load_cards_returns_slug_and_frontmatter():
    cards = dict(load_cards())
    assert "segment-tree-point-update" in cards
    fm = cards["segment-tree-point-update"]
    assert fm["next_steps"] == ["segment-tree-lazy-propagation", "segment-tree-descent"]
    # шаблон _template не индексируется
    assert "_template" not in cards
