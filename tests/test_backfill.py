import pathlib
from common import parse_card

CARDS = pathlib.Path(__file__).resolve().parents[1] / "cards"
EXPECTED = {
    "segment-tree-point-update": {
        "prerequisite_techniques": [],
        "next_steps": ["segment-tree-lazy-propagation", "segment-tree-descent"],
        "alternatives": ["fenwick-tree-bit"],
    },
    "segment-tree-lazy-propagation": {
        "prerequisite_techniques": ["segment-tree-point-update"],
        "next_steps": [],
        "alternatives": ["treap", "sqrt-decomposition"],
    },
    "segment-tree-descent": {
        "prerequisite_techniques": ["segment-tree-point-update"],
        "next_steps": ["segment-tree-lazy-propagation"],
        "alternatives": [],
    },
    "fenwick-tree-bit": {
        "prerequisite_techniques": ["coordinate-compression"],
        "next_steps": [],
        "alternatives": ["segment-tree-point-update", "difference-array"],
    },
}


def test_cards_have_graph_fields():
    for slug, exp in EXPECTED.items():
        fm = parse_card(str(CARDS / f"{slug}.md"))["frontmatter"]
        for key, val in exp.items():
            assert fm.get(key, []) == val, f"{slug}.{key}: {fm.get(key)} != {val}"
