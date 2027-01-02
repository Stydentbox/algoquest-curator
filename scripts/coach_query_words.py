#!/usr/bin/env python3
"""Слова, которыми описывают задачи на каждый приём: вторая часть поиска в AlgoQuest Coach.

Локальная модель Ollama пишет к карточке описания разных задач так, как их набрал бы ученик,
не знающий названия приёма. Запросы лежат в coach_queries.jsonl, а в Coach уходят только слова
из них и число запросов, где слово встретилось. Это машинный текст (estimate), на экран он не
выводится и в карточки не попадает.

  python scripts/coach_query_words.py generate            # дописать запросы к новым карточкам
  python scripts/coach_query_words.py export --out "<Coach>/src/data/curator/queryWords.json"
"""
from __future__ import annotations
import argparse
import collections
import json
import os
import re
import sys
import unicodedata
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from export_coach import build  # noqa: E402

QUERIES = os.path.join(ROOT, "coach_queries.jsonl")
OLLAMA = os.environ.get("OLLAMA_HOST_URL", "http://localhost:11434")
LANGS = ("ru", "ro", "en")
SCHEMA_VERSION = 1
STEM_LENGTH = 5      # как в techniqueSearch.ts: слова сравниваются по началу
MIN_QUERIES = 3      # слово из одного-двух запросов на всю базу ничему не учит
STYLES = (
    "school contest problems",
    "everyday life situations: shops, trips, games, friends, sport",
    "short clumsy messages of a beginner who retells the statement in own words, sometimes in slang",
)
# Вторая модель пишет другими словами: с ней поиск находил больше, чем с одной.
PLAN = (("qwen3.5:9b", (0, 1, 2)), ("gpt-oss:20b", (1,)))
PROMPT = """Technique: {title} ({aliases}).
Idea: {idea}
Style of queries: {style}.
A 14-year-old pupil has a programming problem that this technique solves, but does NOT know the technique's name. They type a short plain description of the PROBLEM (4-14 words, everyday words, no algorithm names) into a search box.
Write such queries about different concrete problems where this technique really is the standard solution: 10 in Russian, 5 in Romanian, 5 in English. Every query must be about a different situation with different words. Answer only with JSON: {{"ru":["..."],"ro":["..."],"en":["..."]}}"""


def words(text: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower())
                    if not "\u0300" <= c <= "\u036f")
    return [w for w in re.findall(r"[a-zа-я0-9]+", plain) if len(w) > 1]


def read_queries(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def query_words(rows: list[dict]) -> dict[str, dict[str, str]]:
    """slug -> {число запросов: слова через пробел}. Разные формы слова считаются вместе."""
    counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    forms: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for row in rows:
        for query in row["queries"]:
            found = {w[:STEM_LENGTH]: w for w in words(query)}
            counts[row["slug"]].update(found.keys())
            for stem, word in found.items():
                forms[stem][word] += 1
    total = sum(counts.values(), collections.Counter())
    # Целое слово, а не начало: служебные слова Coach узнаёт только целиком.
    form = {s: min(c, key=lambda w: (-c[w], len(w), w)) for s, c in forms.items()}
    out = {}
    for slug in sorted(counts):
        groups = collections.defaultdict(list)
        for stem, n in counts[slug].items():
            if total[stem] >= MIN_QUERIES:
                groups[n].append(form[stem])
        out[slug] = {str(n): " ".join(sorted(groups[n])) for n in sorted(groups)}
    return out


def ask(model: str, prompt: str, seed: int) -> list[str]:
    body = {"model": model, "stream": False, "format": "json",
            "think": "low" if model.startswith("gpt-oss") else False,
            "options": {"seed": seed, "temperature": 0.8, "num_ctx": 4096, "num_predict": 2500},
            "messages": [{"role": "user", "content": prompt}]}
    request = urllib.request.Request(f"{OLLAMA}/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        answer = json.loads(json.load(response)["message"]["content"])
    queries = [" ".join(q.split()) for lang in LANGS for q in answer.get(lang) or []
               if isinstance(q, str)]
    if len(queries) < 10:
        raise ValueError(f"мало запросов: {len(queries)}")
    return queries


def generate(path: str) -> int:
    done = {(r["slug"], r["model"], r["style"]) for r in read_queries(path)}
    failed = 0
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        for model, styles in PLAN:
            for card in build(os.path.join(ROOT, "cards"))["techniques"]:
                for style in styles:
                    if (card["slug"], model, style) in done:
                        continue
                    prompt = PROMPT.format(title=card["title"], idea=card["idea"][:500],
                                           aliases=", ".join(card["aliases"][:4]),
                                           style=STYLES[style])
                    for seed in (11, 1011, 2011):
                        try:
                            queries = ask(model, prompt, seed)
                            break
                        except (OSError, ValueError, KeyError) as error:
                            last = error
                    else:
                        failed += 1
                        print(f"не вышло: {card['slug']} {model}: {last}", file=sys.stderr)
                        continue
                    f.write(json.dumps({"slug": card["slug"], "model": model, "style": style,
                                        "queries": queries}, ensure_ascii=False) + "\n")
                    f.flush()
                    print(card["slug"], model, style, len(queries))
    return 1 if failed else 0


def export(path: str, out: str) -> int:
    slugs = {c["slug"] for c in build(os.path.join(ROOT, "cards"))["techniques"]}
    found = query_words([r for r in read_queries(path) if r["slug"] in slugs])
    if missing := sorted(slugs - found.keys()):
        print("нет запросов, сначала запусти generate:", ", ".join(missing), file=sys.stderr)
        return 1
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"schemaVersion": SCHEMA_VERSION, "words": found},
                           ensure_ascii=False, indent=1) + "\n")
    print(f"карточек {len(found)}, файл {os.path.getsize(out) // 1024} КБ")
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=("generate", "export"))
    p.add_argument("--out")
    a = p.parse_args()
    if a.command == "generate":
        return generate(QUERIES)
    if not a.out:
        p.error("для export нужен --out")
    return export(QUERIES, a.out)


if __name__ == "__main__":
    sys.exit(main())
