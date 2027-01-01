#!/usr/bin/env python3
"""
corpus_etl.py — стартер слоя L1 для CP Pattern Engine.

Загружает лицензированный корпус open-r1/codeforces, инспектирует схему,
нормализует в единую таблицу и сохраняет в SQLite. НИКАКОГО скрейпинга Codeforces.

Использование:
    python scripts/corpus_etl.py inspect
    python scripts/corpus_etl.py build --out corpus/problems.sqlite
    python scripts/corpus_etl.py build --tag "segment tree" --rating-min 1600 --rating-max 1900 \
        --require-editorial --out corpus/ph0_segtree.sqlite

Зависимости: pip install datasets
"""
from __future__ import annotations
import argparse
import json
import sqlite3
from typing import Any, Iterable

DATASET = "open-r1/codeforces"
CONFIG = "default"
SPLIT = "train"
LICENSE = "CC BY 4.0"

# Маппинг: поле единой схемы L1 -> колонка датасета (см. .claude/skills/corpus-etl/SKILL.md)
FIELD_MAP = {
    "problem_id": "id",
    "contest_id": "contest_id",
    "index": "index",
    "title": "title",
    "rating": "rating",
    "tags": "tags",
    "time_limit_s": "time_limit",
    "memory_limit_mb": "memory_limit",
    "editorial": "editorial",
}
# statement собирается из нескольких полей
STATEMENT_PARTS = ["description", "input_format", "output_format", "interaction_format", "note"]
JSON_FIELDS = {"tags", "examples", "official_tests"}


def inspect() -> None:
    """Шаг 1 из SKILL.md: всегда инспектировать схему перед загрузкой."""
    from datasets import get_dataset_config_names, load_dataset
    print("configs:", get_dataset_config_names(DATASET))
    ds = load_dataset(DATASET, CONFIG, split=SPLIT, streaming=True)
    row = next(iter(ds))
    print("columns:", sorted(row.keys()))
    print("sample id:", row.get("id"), "| rating:", row.get("rating"), "| tags:", row.get("tags"))
    print("has editorial:", bool(row.get("editorial")))


def normalize(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for dst, src in FIELD_MAP.items():
        out[dst] = row.get(src)
    out["statement"] = "\n\n".join(str(row[p]) for p in STATEMENT_PARTS if row.get(p))
    out["examples"] = row.get("examples")
    out["official_tests"] = row.get("official_tests")
    out["reference_solutions"] = None  # TODO: join из open-r1/codeforces-cots по problem_id
    out["source"] = DATASET
    out["license"] = LICENSE
    return out


def passes(row: dict[str, Any], args: argparse.Namespace) -> bool:
    if args.ids and row.get("id") not in args.ids:
        return False
    if args.tag and args.tag not in (row.get("tags") or []):
        return False
    r = row.get("rating")
    if args.rating_min is not None and (r is None or r < args.rating_min):
        return False
    if args.rating_max is not None and (r is None or r > args.rating_max):
        return False
    if args.require_editorial and not row.get("editorial"):
        return False
    return True


def needed_columns(skip_tests: bool) -> list[str] | None:
    """Колонки для чтения. official_tests — почти весь объём датасета; без них срез
    собирается в разы быстрее. None = читать все колонки."""
    if not skip_tests:
        return None
    return [*FIELD_MAP.values(), *STATEMENT_PARTS, "examples"]


def rows(args: argparse.Namespace) -> Iterable[dict[str, Any]]:
    from datasets import load_dataset
    cols = needed_columns(args.skip_tests)
    ds = load_dataset(DATASET, CONFIG, split=SPLIT, streaming=True,
                      **({"columns": cols} if cols else {}))
    seen: set[tuple] = set()
    for raw in ds:
        if not passes(raw, args):
            continue
        key = (raw.get("contest_id"), raw.get("index"))  # дедуп по (contest, index)
        if key in seen:
            continue
        seen.add(key)
        yield normalize(raw)


def build(args: argparse.Namespace) -> None:
    con = sqlite3.connect(args.out)
    con.execute("""CREATE TABLE IF NOT EXISTS problems(
        problem_id TEXT PRIMARY KEY, contest_id TEXT, "index" TEXT, title TEXT,
        statement TEXT, rating INTEGER, tags TEXT, time_limit_s REAL, memory_limit_mb REAL,
        editorial TEXT, examples TEXT, official_tests TEXT, reference_solutions TEXT,
        source TEXT, license TEXT)""")
    con.execute('CREATE INDEX IF NOT EXISTS idx_rating ON problems(rating)')
    n = 0
    for rec in rows(args):
        for f in JSON_FIELDS | {"reference_solutions"}:
            if isinstance(rec.get(f), (list, dict)):
                rec[f] = json.dumps(rec[f], ensure_ascii=False)
        con.execute(
            'INSERT OR REPLACE INTO problems VALUES(:problem_id,:contest_id,:index,:title,'
            ':statement,:rating,:tags,:time_limit_s,:memory_limit_mb,:editorial,:examples,'
            ':official_tests,:reference_solutions,:source,:license)', rec)
        n += 1
    con.commit()
    con.close()
    print(f"saved {n} problems -> {args.out}  (license: {LICENSE}, attribution required)")


def main() -> None:
    p = argparse.ArgumentParser(description="CP Pattern Engine — L1 corpus ETL")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("inspect", help="инспектировать схему датасета (шаг 1)")
    b = sub.add_parser("build", help="собрать нормализованный корпус")
    b.add_argument("--out", default="corpus/problems.sqlite")
    b.add_argument("--tag")
    b.add_argument("--rating-min", type=int)
    b.add_argument("--rating-max", type=int)
    b.add_argument("--require-editorial", action="store_true")
    b.add_argument("--ids", type=lambda s: {x.strip() for x in s.split(",") if x.strip()},
                   help="только эти задачи, через запятую: 877/F,1080/F")
    b.add_argument("--skip-tests", action="store_true",
                   help="не скачивать official_tests (для курирования они не нужны)")
    args = p.parse_args()
    if args.cmd == "inspect":
        inspect()
    else:
        build(args)


if __name__ == "__main__":
    main()
