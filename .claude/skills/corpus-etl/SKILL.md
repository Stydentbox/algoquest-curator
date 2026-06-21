---
name: corpus-etl
description: >
  Загрузка и нормализация лицензированных корпусов задач Codeforces (open-r1/codeforces,
  deepmind/code_contests) в единую схему слоя L1. Использовать, когда нужно построить или
  обновить локальный корпус задач с тегами, рейтингами, разборами и тестами, или добавить
  новый источник. НЕ использовать для скрейпинга Codeforces — это запрещено инвариантами проекта.
---

# Skill: corpus-etl (слой L1)

Цель: превратить лицензированные датасеты в **единую нормализованную таблицу задач**,
пригодную для курирования карточек приёмов (L2) и поиска (L3). Никакого собственного
скрейпинга CF — только датасеты и официальный API метаданных.

## Когда применять
- Первичная сборка корпуса (фаза PH-1).
- Пилотный срез по одной теме (PH-0, тег «дерево отрезков»).
- Добавление нового лицензированного источника или обновление версии датасета.

## Инварианты (из CLAUDE.md)
- Источники — только разрешённые; для каждой записи сохраняем `source` и `license`.
- Схему датасета **инспектировать перед загрузкой**, не предполагать колонки.
- Никакого исходного кода посылок, полученного скрейпом.

## Целевая единая схема (L1)

Одна запись = одна задача:

| поле | тип | источник |
|---|---|---|
| `problem_id` | str | `id` (например `852/A`) |
| `contest_id` | str | `contest_id` |
| `index` | str | `index` |
| `title` | str | `title` |
| `statement` | str | `description` + `input_format` + `output_format` (+ `interaction_format`, `note`) |
| `rating` | int? | `rating` (или CF API `problemset.problems`) |
| `tags` | list[str] | `tags` (или CF API) |
| `time_limit_s` | float? | `time_limit` |
| `memory_limit_mb` | float? | `memory_limit` |
| `editorial` | str? | `editorial` (часто null — фиксируем наличие) |
| `examples` | list | `examples` |
| `official_tests` | list | `official_tests` |
| `reference_solutions` | list | по факту схемы; часть — в `open-r1/codeforces-cots` |
| `source` | str | имя датасета |
| `license` | str | лицензия источника |

## Известная схема `open-r1/codeforces` (сверено)
- Конфиги: `default` (~10k), `verifiable` (8.76k), `verifiable-prompts`.
- Сплиты: `train` (~9.55k), `test` (468).
- Колонки: `id, aliases, contest_id, contest_name, contest_type, contest_start,
  contest_start_year, index, time_limit, memory_limit, title, description,
  input_format, output_format, interaction_format, note, examples, editorial,
  rating, tags, testset_size, official_tests, official_tests_complete, input_mode,
  generated_checker, executable, generated_tests`.
- Лицензия: CC BY 4.0 → требуется атрибуция.
- Человеческие эталонные решения: проверить, есть ли отдельная колонка/конфиг;
  при отсутствии — брать из `open-r1/codeforces-cots` по `problem_id`.

## Процедура
1. **Инспекция схемы** (обязательный первый шаг):
   ```python
   from datasets import load_dataset, get_dataset_config_names
   print(get_dataset_config_names("open-r1/codeforces"))
   ds = load_dataset("open-r1/codeforces", "default", split="train", streaming=True)
   print(next(iter(ds)).keys())
   ```
2. **Маппинг** в единую схему (см. таблицу). Незаполненные поля = null, не выдумывать.
3. **Догрузка тегов/рейтингов** из CF API при отсутствии в датасете:
   `https://codeforces.com/api/problemset.problems` (только метаданные, легально).
4. **Дедупликация** по `(contest_id, index)` и по URL; при конфликте условий —
   приоритет официальной версии из датасета.
5. **Атрибуция**: записать `source` и `license` в каждую строку.
6. **Сохранение**: `corpus/problems.sqlite` (или Parquet). Индексы по `rating`, `tags`.
7. **Срез PH-0**: отфильтровать по тегу `segment tree / data structures`, рейтинг
   1600–1900, с непустым `editorial` → отдать в L2.

## Критерий приёмки (L1)
Запрос «задачи по тегу X, рейтинг 1600–1900, с editorial» возвращает чистый набор
с корректной атрибуцией и без дублей.

## Запреты
- Не писать HTTP-скрейпер страниц Codeforces.
- Не использовать рантайм как первичную меру качества (это L2-метрика, и она прокси).
- Не предполагать наличие колонок без инспекции схемы.
