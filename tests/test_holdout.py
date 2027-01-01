import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_holdout_rows_are_attributed_and_point_to_cards():
    rows = [json.loads(x) for x in (ROOT / "holdout_ru.jsonl").read_text(encoding="utf-8").splitlines()]
    cards = {p.stem for p in (ROOT / "cards").glob("*.md")}
    assert len(rows) >= 200 and len({r["problem"] for r in rows}) == len(rows)
    for r in rows:
        assert r["slug"] in cards and r["text"].strip()
        assert r["source"] == "open-r1/codeforces" and r["license"] == "CC BY 4.0"


def test_bootstrap_ci_sign():
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    from holdout_eval import bootstrap_ci
    assert bootstrap_ci([0.1] * 50)[0] > 0
    lo, hi = bootstrap_ci([0.5, -0.5] * 50)
    assert lo < 0 < hi
