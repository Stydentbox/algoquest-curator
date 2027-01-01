import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_coach import blocks, build, render, without_problems  # noqa: E402

SNAPSHOT = build(str(ROOT / "cards"))
CARDS = SNAPSHOT["techniques"]


def test_text_about_a_problem_is_cut_to_the_end_of_its_block():
    text = "Общее правило. В 1949/I строим граф. Отсюда ответ.\n\nВторой абзац."
    assert without_problems(text) == "Общее правило.\n\nВторой абзац."


def test_bullets_keep_their_list_and_empty_ones_disappear():
    text = "- Первый сигнал.\n- В 1450/E это рёбра.\n- Третий\n  с переносом. Editorial 2/A прав."
    assert without_problems(text) == "- Первый сигнал.\n- Третий\n  с переносом."


def test_code_listing_is_removed_but_block_size_is_not_a_problem_id():
    assert without_problems("До.\n```cpp\nint x;\n```\nБлок из 2B элементов.") == "До.\n\nБлок из 2B элементов."
    assert blocks("- a\n  - b\n- c") == ["- a\n  - b", "- c"]


def test_one_line_formula_stays_as_inline_code():
    assert without_problems("Считаем так:\n\n```\nans = a - b\n```\n\nКонец.") == "Считаем так:\n\n`ans = a - b`\n\nКонец."


def test_snapshot_has_every_card_and_no_solutions():
    assert {c["slug"] for c in CARDS} == {p.stem for p in (ROOT / "cards").glob("[!_]*.md")}
    for c in CARDS:
        text = json.dumps(c, ensure_ascii=False)
        assert not re.search(r"\b\d{1,4}/[A-Z]\d?\b", text), c["slug"]
        assert "```" not in text and "[[" not in text, c["slug"]
        assert c["idea"].count("**") % 2 == 0 and c["when"].count("`") % 2 == 0, c["slug"]
        assert len(c["idea"]) > 100 and len(c["when"]) > 100 and len(c["phrases"]) >= 3, c["slug"]


def test_every_card_is_attributed_and_links_resolve():
    slugs = {c["slug"] for c in CARDS}
    for c in CARDS:
        assert c["source"] in SNAPSHOT["sources"] and c["license"] in SNAPSHOT["licenses"], c["slug"]
        assert {*c["prerequisites"], *c["nextSteps"], *c["alternatives"]} <= slugs, c["slug"]


def test_check_mode_detects_a_stale_snapshot(tmp_path):
    out = tmp_path / "t.json"

    def check() -> int:
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "export_coach.py"), "--out", str(out),
                               "--check"], capture_output=True).returncode

    out.write_text(render(SNAPSHOT), encoding="utf-8")
    assert check() == 0
    out.write_text(render({**SNAPSHOT, "techniques": CARDS[1:]}), encoding="utf-8")
    assert check() == 1
