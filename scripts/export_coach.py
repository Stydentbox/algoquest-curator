#!/usr/bin/env python3
"""Снимок карточек для AlgoQuest Coach: один JSON, с которым Coach ищет приёмы без сети.

Coach — офлайн-PWA, поэтому живой /search ему доступен не всегда. Снимок и есть API-граница:
Coach читает только этот файл и не зависит от формата карточек.

В Coach нельзя показывать решение задачи до попытки, поэтому сюда НЕ попадают номера задач,
эталонный код, краевые случаи и любые абзацы, где разобрана конкретная задача.

  python scripts/export_coach.py --out "<Coach>/src/data/curator/techniques.json"
  python scripts/export_coach.py --out <файл> --check   # код 1, если снимок устарел
"""
from __future__ import annotations
import argparse
import glob
import hashlib
import json
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "rag")]
from common import parse_card  # noqa: E402
from curator.backfill import _section  # noqa: E402

SCHEMA_VERSION = 1
PROBLEM_ID = re.compile(r"(?<![\w/])\d{1,4}/[A-Z]\d?(?!\w)")
CODE_BLOCK = re.compile(r"^[ \t]*```.*?^[ \t]*```[ \t]*$", re.S | re.M)
FORMULA_BLOCK = re.compile(r"^```[ \t]*\n([^\n`]+)\n```[ \t]*$", re.M)   # одна строка без языка
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[^\sа-яёa-z])")
LICENSE_URLS = {
    "CC BY 4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC BY-SA 4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
}
SOURCE_URLS = {
    "open-r1/codeforces": "https://huggingface.co/datasets/open-r1/codeforces",
    "CP-Algorithms": "https://cp-algorithms.com/",
}


def blocks(text: str) -> list[str]:
    """Абзацы и пункты списка по отдельности; вложенные пункты остаются с родителем."""
    out: list[str] = []
    for line in text.splitlines():
        if not line.strip():
            out.append("")
        elif not out or not out[-1] or re.match(r"[-*] ", line):
            out.append(line)
        else:
            out[-1] += "\n" + line
    return [b for b in out if b.strip()]


def before_problem(block: str) -> str:
    """Начало блока до первого предложения о конкретной задаче.

    Хвост отрезаем целиком: следующие предложения обычно продолжают её разбор.
    """
    kept = []
    for sentence in SENTENCE_END.split(block):
        if PROBLEM_ID.search(sentence):
            break
        kept.append(sentence)
    return " ".join(kept).strip()


def without_problems(text: str) -> str:
    """Убрать листинги и всё о конкретных задачах: это подсказка к их решению."""
    text = CODE_BLOCK.sub("", FORMULA_BLOCK.sub(r"`\1`", text))
    kept = [b if not PROBLEM_ID.search(b) else before_problem(b) for b in blocks(text)]
    kept = [b for b in kept if re.sub(r"^[-*]\s*", "", b)]
    out = ""
    for prev, b in zip([""] + kept, kept):
        both_items = re.match(r"[-*] ", prev) and re.match(r"[-*] ", b)
        out += ("" if not out else "\n" if both_items else "\n\n") + b
    return out


def export_card(path: str, titles: dict[str, str]) -> dict:
    slug = os.path.splitext(os.path.basename(path))[0]
    card = parse_card(path)
    fm, body = card["frontmatter"], card["body"]

    def text(title: str) -> str:
        # [[slug]] -> название соседней карточки: ученику slug ничего не говорит
        t = without_problems(_section(body, title))
        return re.sub(r"`?\[\[([^\]]+)\]\]`?", lambda m: f"«{titles.get(m[1], m[1])}»", t)

    low, high = (list(fm.get("difficulty_range") or []) + [None, None])[:2]
    return {
        "slug": slug,
        "title": fm["technique"],
        "aliases": fm.get("aliases") or [],
        "tags": fm.get("tags") or [],
        "ratingMin": low,
        "ratingMax": high,
        "idea": text("Идея"),
        "when": text("Когда применять"),
        "phrases": re.findall(r"^- «(.+)»\.$", _section(body, "Как это звучит в условии"), re.M),
        "prerequisites": fm.get("prerequisite_techniques") or [],
        "nextSteps": fm.get("next_steps") or [],
        "alternatives": fm.get("alternatives") or [],
        "source": fm["source"],
        "license": fm["license"],
    }


def build(cards_dir: str) -> dict:
    paths = [p for p in sorted(glob.glob(os.path.join(cards_dir, "*.md")))
             if not os.path.basename(p).startswith("_")]
    titles = {os.path.splitext(os.path.basename(p))[0]: parse_card(p)["frontmatter"]["technique"]
              for p in paths}
    techniques = [export_card(p, titles) for p in paths]
    body = json.dumps(techniques, ensure_ascii=False, sort_keys=True)
    return {
        "schemaVersion": SCHEMA_VERSION,
        "contentHash": hashlib.sha256(body.encode("utf-8")).hexdigest()[:16],
        "lang": "ru",
        "notice": "Карточки адаптированы из указанных источников; у каждой записи свои source и license.",
        "sources": SOURCE_URLS,
        "licenses": LICENSE_URLS,
        "techniques": techniques,
    }


def render(snapshot: dict) -> str:
    return json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--check", action="store_true", help="ничего не писать, только сравнить")
    a = p.parse_args()
    snapshot = build(os.path.join(ROOT, "cards"))
    if a.check:
        with open(a.out, encoding="utf-8") as f:
            fresh = json.load(f) == snapshot
        print("снимок актуален" if fresh else "снимок устарел, выгрузи заново")
        return 0 if fresh else 1
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(snapshot))
    print(f"карточек {len(snapshot['techniques'])}, хеш {snapshot['contentHash']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
