import os
import pytest
from retrieve import recommend

pytestmark = pytest.mark.skipif(
    not os.environ.get("PG_DSN"), reason="нужна поднятая БД (PG_DSN)")


def test_recommend_returns_next_techniques():
    res = recommend(tags=["segment tree"], rating=1700, exclude=[], k=1)
    assert "next_techniques" in res
    ids = {c["id"] for c in res["next_techniques"]}
    # у point-update next-step ведёт к lazy и descent
    assert ids & {"segment-tree-lazy-propagation", "segment-tree-descent"}
