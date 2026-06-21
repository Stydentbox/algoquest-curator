#!/usr/bin/env python3
"""
proxy_metrics.py — прокси-оценки "скорости написания" и "лёгкости отладки" решения.

ВАЖНО (инвариант №3 CLAUDE.md): это ПРОКСИ-ОЦЕНКИ, не измерения. У них есть конфаундеры
(навык автора, наличие разбора, копипаст шаблонов). Вывод всегда помечен kind="estimate".
Никакой код не должен подставлять эти числа в карточку, минуя этот скрипт.

Использование:
    python scripts/proxy_metrics.py solution.cpp
    cat solution.cpp | python scripts/proxy_metrics.py --lang cpp -
"""
from __future__ import annotations
import argparse
import json
import re
import sys

CAVEATS = [
    "Это оценка (estimate), а не измерение реальной скорости написания или отладки.",
    "Конфаундеры: навык автора, наличие разбора под рукой, шаблоны/копипаст, стиль языка.",
    "Сравнивать корректно только однотипные решения; абсолютные числа между задачами не сопоставимы.",
]

# грубые прокси-сигналы ветвления для эвристики цикломатической сложности
BRANCH_RE = re.compile(r"\b(if|for|while|case|catch)\b")
BOILERPLATE_RE = re.compile(r"^\s*(#include|using\s+namespace|#define|typedef|template\s*<)")
TOKEN_RE = re.compile(r"[A-Za-z_]\w*|[^\sA-Za-z_]")


def strip_comments(code: str) -> str:
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)   # /* ... */
    code = re.sub(r"//[^\n]*", "", code)                # // ...
    return code


def compute(code: str, lang: str) -> dict:
    raw_lines = code.splitlines()
    clean = strip_comments(code)
    code_lines = [ln for ln in clean.splitlines() if ln.strip()]
    loc = len(code_lines)

    tokens = TOKEN_RE.findall(clean)
    n_tokens = len(tokens)
    unique_tokens = len(set(tokens))

    branches = len(BRANCH_RE.findall(clean)) + clean.count("&&") + clean.count("||") + clean.count("?")
    cyclomatic_estimate = branches + 1  # эвристика, НЕ точная метрика

    boilerplate = sum(1 for ln in raw_lines if BOILERPLATE_RE.match(ln))
    boilerplate_share = round(boilerplate / loc, 3) if loc else 0.0

    return {
        "_meta": {
            "kind": "estimate",
            "not_a_fact": True,
            "caveats": CAVEATS,
            "tool": "proxy_metrics.py",
        },
        "language": lang,
        "proxies": {
            "loc_noncomment": loc,                 # прокси объёма
            "tokens": n_tokens,                    # прокси объёма
            "unique_tokens": unique_tokens,        # прокси разнообразия конструкций
            "cyclomatic_estimate": cyclomatic_estimate,  # прокси сложности отладки
            "boilerplate_lines": boilerplate,      # шаблонный код = быстрее писать
            "boilerplate_share": boilerplate_share,
        },
        "interpretation_hint": (
            "Меньше loc/tokens и ниже cyclomatic_estimate при высокой boilerplate_share — "
            "обычно «быстрее написать и отладить», но только как оценка."
        ),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Прокси-оценки решения (estimate, не факт)")
    p.add_argument("path", help="путь к файлу решения или '-' для stdin")
    p.add_argument("--lang", default=None, help="язык (cpp/python/java); по умолчанию из расширения")
    args = p.parse_args()

    if args.path == "-":
        code = sys.stdin.read()
        lang = args.lang or "unknown"
    else:
        with open(args.path, "r", encoding="utf-8", errors="replace") as f:
            code = f.read()
        lang = args.lang or args.path.rsplit(".", 1)[-1].lower()

    print(json.dumps(compute(code, lang), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
