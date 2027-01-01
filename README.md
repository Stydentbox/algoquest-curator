# CP Pattern Engine

> **English summary**
> A curated knowledge base of effective competitive-programming techniques, built from
> LICENSED corpora only. Pipeline: licensed datasets → LLM-curated pattern cards, human-reviewed
> → Obsidian + pgvector → integrated into AlgoQuest Coach for personalized delivery.
> License: code is MIT; source data retains its own terms (ODC-By 4.0 / Apache-2.0 + CC BY 4.0
> — see [LICENSE](./LICENSE)).
> Built by a CS teacher in Moldova for olympiad training.

Курируемая база **эффективных приёмов** спортивного программирования из лицензированных
корпусов задач Codeforces → карточки приёмов (Obsidian + pgvector) → интеграция в **AlgoQuest Coach**.

Полная область, инварианты и определения — в [`CLAUDE.md`](./CLAUDE.md). Архитектура и план
по фазам — в блюпринте проекта (HTML).

## Принципы (кратко)
- Никакого собственного скрейпинга Codeforces — только лицензированные датасеты + open-source библиотеки.
- «Эффективность» якорится на авторских разборах (editorial), а не на перцентиле рантайма.
- Прокси-метрики «скорость написания / лёгкость отладки» помечаются как оценка, не факт.
- Без генеративного fine-tune как ядра; паттерны курирует LLM + ревью человека.
- Слоистый MVP: корпус → карточки → RAG → интеграция; граф техник — второй волной.

## Быстрый старт (L1)
```bash
python -m venv .venv && source .venv/bin/activate
pip install datasets
python scripts/corpus_etl.py inspect
# Пилот PH-0: срез по дереву отрезков
python scripts/corpus_etl.py build --tag "data structures" --rating-min 1600 --rating-max 1900 \
    --require-editorial --out corpus/ph0_segtree.sqlite
```

## Слои
- **L1 corpus** — `scripts/corpus_etl.py`, скилл `.claude/skills/corpus-etl`.
- **L2 карточки** — LLM-курирование (скилл `pattern-card`, субагенты `curator`/`reviewer`).
- **L3 хранилище** — Obsidian (`cards/`) + pgvector (`rag/`).
- **L4 граф техник** — после гейта PH-0.
- **L5 интеграция** — `scripts/export_coach.py` (снимок карточек для офлайн-приложения AlgoQuest Coach)
  и `integrations/coach_hook.py` (живой API).

## Слой L3: база данных (когда дойдёшь до эмбеддингов)
Postgres нужен только L3 — поднимать его до гейта PH-0 не требуется. Порядок:
```bash
cp .env.example .env            # задай CURATOR_DB_PASSWORD и PG_DSN
docker compose up -d curator-db # pgvector на порту 5433 (не конфликтует с EDU RAG)
export $(grep -v '^#' .env | xargs)      # подхватить PG_DSN/OLLAMA_URL в окружение
psql "$PG_DSN" -f rag/schema.sql         # создать таблицу и индексы
python rag/embed_cards.py                # проиндексировать карточки
python rag/retrieve.py search "сумма на отрезке с обновлением"
```

## Source licenses
- `open-r1/codeforces` — ODC-By 4.0
- `google-deepmind/code_contests` — Apache-2.0 (code), CC BY 4.0 (non-code materials)

Attribution is mandatory and preserved in every corpus record. See [LICENSE](./LICENSE).
