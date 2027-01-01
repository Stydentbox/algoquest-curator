import argparse
import importlib.util
import pathlib

_path = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "corpus_etl.py"
_spec = importlib.util.spec_from_file_location("corpus_etl", _path)
etl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(etl)


def _args(**kw):
    base = dict(tag=None, rating_min=None, rating_max=None, require_editorial=False, ids=None)
    return argparse.Namespace(**{**base, **kw})


def test_ids_filter_keeps_only_listed_problems():
    assert etl.passes({"id": "877/F"}, _args(ids={"877/F"}))
    assert not etl.passes({"id": "1/A"}, _args(ids={"877/F"}))
    assert etl.passes({"id": "1/A"}, _args())


def test_ids_filter_combines_with_editorial():
    assert not etl.passes({"id": "877/F", "editorial": None},
                          _args(ids={"877/F"}, require_editorial=True))


def test_skip_tests_drops_only_official_tests():
    cols = etl.needed_columns(True)
    assert "official_tests" not in cols
    assert set(etl.FIELD_MAP.values()) | set(etl.STATEMENT_PARTS) | {"examples"} == set(cols)
    assert etl.needed_columns(False) is None
