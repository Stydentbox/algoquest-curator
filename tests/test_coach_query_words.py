import glob
import json
import os

from scripts import coach_query_words as qw

ROOT = os.path.join(os.path.dirname(__file__), "..")


def rows(*queries, slug="a"):
    return [{"slug": slug, "model": "m", "style": 0, "queries": list(queries)}]


def test_words_drop_marks_and_short_words():
    assert qw.words("Ёлка, și й 10 x!") == ["елка", "si", "10"]


def test_counts_queries_not_repeats_and_joins_word_forms():
    data = rows("лабиринта и лабиринт", "выход из лабиринт", "длинный лабиринт")
    assert qw.query_words(data) == {"a": {"3": "лабиринт"}}


def test_rare_words_are_dropped_across_all_cards():
    data = rows("стена", "стена") + rows("стена дом", slug="b")
    assert qw.query_words(data) == {"a": {"2": "стена"}, "b": {"1": "стена"}}


def test_every_card_has_queries():
    have = {r["slug"] for r in qw.read_queries(qw.QUERIES) if r["queries"]}
    cards = {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(ROOT, "cards", "[!_]*.md"))}
    assert have == cards


def test_export_refuses_when_a_card_has_no_queries(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(qw, "build", lambda _: {"techniques": [{"slug": "a"}, {"slug": "b"}]})
    source, out = tmp_path / "q.jsonl", tmp_path / "out.json"
    source.write_text(json.dumps(rows("стена", "стена", "стена")[0], ensure_ascii=False), "utf-8")
    assert qw.export(str(source), str(out)) == 1
    assert not out.exists() and "b" in capsys.readouterr().err
