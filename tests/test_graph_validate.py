from graph import validate_edges

KNOWN = {"a", "b", "c"}


def test_clean_graph_is_ok():
    edges = [("b", "a", "prerequisite"), ("a", "b", "next-step")]
    rep = validate_edges(edges, KNOWN)
    assert rep["ok"] is True
    assert rep["dangling"] == [] and rep["self_loops"] == [] and rep["cycle"] is None


def test_dangling_dst_flagged():
    rep = validate_edges([("a", "zzz", "next-step")], KNOWN)
    assert ("a", "zzz", "next-step") in rep["dangling"]
    assert rep["ok"] is False


def test_self_loop_flagged():
    rep = validate_edges([("a", "a", "alternative")], KNOWN)
    assert ("a", "a", "alternative") in rep["self_loops"]
    assert rep["ok"] is False


def test_prerequisite_cycle_detected():
    edges = [("a", "b", "prerequisite"), ("b", "a", "prerequisite")]
    rep = validate_edges(edges, KNOWN)
    assert rep["cycle"] is not None
    assert rep["ok"] is False


def test_non_prerequisite_cycle_is_allowed():
    # next-step туда и prerequisite обратно — НЕ цикл в prerequisite-подграфе
    edges = [("a", "b", "next-step"), ("b", "a", "prerequisite")]
    rep = validate_edges(edges, KNOWN)
    assert rep["cycle"] is None and rep["ok"] is True
