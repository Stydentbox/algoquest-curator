# L4 — Граф техник (design)

> Дата: 2026-06-21 · Слой L4 AlgoQuest Curator · статус: утверждён, к реализации

## Контекст и цель

После гейта PH-0 (пилот по дереву отрезков принят) разрешена «вторая волна» —
**граф техник** (L4). Сейчас связи между приёмами существуют лишь неявно: карточки
ссылаются друг на друга через `[[slug]]` в прозе с типом связи, выраженным словами
(«предыдущий шаг графа», «базовая техника», «альтернатива»), а `retrieve.recommend()`
содержит заглушку: *«граф-навигация „следующего шага“ появится на L4»*.

Цель волны — **полный L4**: формализовать связи как машиночитаемый типизированный граф,
хранить его в Postgres, использовать в выдаче `recommend()` и показать самодостаточной
визуализацией. Карточки остаются единым источником истины.

## Решения (зафиксированы в брейншторминге)

| Развилка | Выбор |
|---|---|
| Объём | Полный L4: схема + извлечение + интеграция + визуализация |
| Источник рёбер | Структурные поля во frontmatter карточек (источник истины) |
| Типы рёбер | `prerequisite`, `next-step`, `alternative` |
| Хранение | Таблица `technique_edges` в Postgres; `recommend()` обходит через SQL |
| Визуализация | Самодостаточный `docs/graph.html`, inline SVG (без внешних JS) |

## Инварианты (соблюсти)

- Карточки — единый источник истины; граф **выводится** из них, не дублируется вручную.
- Первичный язык RU; атрибуция источников в карточках не трогается.
- Визуализация — самодостаточный файл, без внешних JS-рантаймов и секретов
  (как требует скилл `project-doc`).
- Не ломать существующий контракт `/recommend` — только расширять ответ.

## Архитектура

Поток данных:

```
cards/*.md (frontmatter)
      │  rag/build_graph.py  (извлечение + валидация)
      ▼
Postgres: technique_edges  ──┬──►  rag/retrieve.py recommend()   (SQL-обход на 1 шаг)
                             └──►  rag/export_graph.py  ──►  docs/graph.html (inline SVG)
```

Узлы графа = техники (`pattern_cards.id`). Рёбра — направленные, типизированные.

## Компоненты

### 1. Схема карточки (frontmatter)

В `cards/_template.md` и скилл `.claude/skills/pattern-card/SKILL.md` добавляются три
**опциональных** поля — списки slug'ов карточек:

```yaml
prerequisite_techniques: []   # знать ДО этой техники (slug'и карточек)
next_steps: []                # усложнения / продолжения (slug'и)
alternatives: []              # альтернативные приёмы для похожих задач (slug'и)
```

Это **отдельно** от существующего `prerequisites` (строки-концепты, напр. «рекурсия»).
`prerequisite_techniques` — именно ссылки на другие карточки. Скилл документирует
различие; `reviewer` проверяет, что заполнены, если в прозе есть соседние техники.

Гайд курирования: значения берутся из раздела «Похожие задачи / следующий шаг» карточки;
`curator` заполняет поля slug'ами, не выдумывая новых техник.

### 2. Бэкфилл существующих карточек

По уже имеющейся прозе wiki-ссылок:

| Карточка | prerequisite_techniques | next_steps | alternatives |
|---|---|---|---|
| `segment-tree-point-update` | — | `segment-tree-lazy-propagation`, `segment-tree-descent` | `fenwick-tree-bit` |
| `segment-tree-lazy-propagation` | `segment-tree-point-update` | — | — |
| `segment-tree-descent` | `segment-tree-point-update` | `segment-tree-lazy-propagation` | — |
| `fenwick-tree-bit` | — | — | `segment-tree-point-update` |

(Точные значения при реализации сверяются с прозой каждой карточки.)

### 3. Хранилище (rag/schema.sql)

```sql
CREATE TABLE IF NOT EXISTS technique_edges (
    src       text NOT NULL REFERENCES pattern_cards(id) ON DELETE CASCADE,
    dst       text NOT NULL,              -- slug; может быть forward-ref, валидируется build'ом
    edge_type text NOT NULL CHECK (edge_type IN ('prerequisite','next-step','alternative')),
    PRIMARY KEY (src, dst, edge_type)
);
CREATE INDEX IF NOT EXISTS idx_edges_src ON technique_edges(src);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON technique_edges(dst);
```

`src` — FK на `pattern_cards` с каскадом (удалили карточку → ушли её рёбра).
`dst` — обычный text (карточка-приёмник может ещё не быть проиндексирована); целостность
проверяет build-скрипт, не БД.

Семантика ребра `(src, dst, type)` — «у `src` есть связь `type` к `dst`»:
- `prerequisite`: из поля `prerequisite_techniques: [Y]` карточки X → `(X, Y, prerequisite)`
  («X требует Y до себя»).
- `next-step`: из `next_steps: [Z]` карточки X → `(X, Z, next-step)`.
- `alternative`: из `alternatives: [W]` карточки X → `(X, W, alternative)` **и** симметрично
  `(W, X, alternative)`.

### 4. rag/build_graph.py (извлечение + валидация + загрузка)

- Читает `cards/*.md` через `common.parse_card`, берёт три новых поля из frontmatter.
- Строит список рёбер по семантике выше; для `alternative` добавляет обратное ребро.
- **Валидация** (отчёт в stdout, ненулевой код при ошибках целостности):
  - `dst` существует среди известных slug'ов (warn на висящие ссылки);
  - нет self-loop (`src == dst`);
  - подграф `prerequisite` ацикличен (DAG) — иначе ошибка;
  - типы рёбер из допустимого множества.
- Идемпотентная заливка: `DELETE FROM technique_edges; INSERT ...` в транзакции
  (граф маленький — полная пересборка проще upsert'а).
- Запускается после `embed_cards.py` (карточки уже в `pattern_cards`).

### 5. Интеграция в rag/retrieve.py recommend()

После выбора топ-карточек — SQL-обход графа на один шаг:
- `next_techniques`: для рекомендованных карточек собрать `dst` рёбер `next-step`
  (с `technique`-названием), исключая уже решённые/покрытые;
- дополнить существующий `next_problems` их `representative_problems`;
- опционально: `missing_prerequisites` — `prerequisite`-техники топ-карточки, не покрытые
  тегами/уровнем ученика (информативно).

Контракт `/recommend` (`integrations/coach_hook.py`) **не меняется по входу**; ответ
расширяется новыми полями. `note` про L4-заглушку обновляется/убирается.

### 6. Визуализация docs/graph.html (rag/export_graph.py)

Генератор читает узлы (`pattern_cards`: id, technique, tags, difficulty_range) и рёбра
(`technique_edges`) из Postgres и **инлайнит** данные прямо в HTML (открытие по file://
без fetch). Рендер:
- слоистая раскладка: уровень узла = топологическая глубина в `prerequisite`-DAG
  (корни = техники без prerequisite на уровне 0), tie-break внутри уровня — по
  `difficulty_range[0]`;
- SVG-рёбра с цветовой кодировкой по типу (prerequisite / next-step / alternative);
- узлы — техники с подписями, лёгкий hover-тултип (минимальный inline JS, опционально);
- blueprint-эстетика как в `index.html`; доступность (фокус, `prefers-reduced-motion`,
  адаптив); без внешних библиотек и секретов.

Обновить `docs/index.html`: статус **L4 → готово**, добавить `graph.html` и
`build_graph.py`/`export_graph.py` в карту файлов, ссылку на страницу графа.

## Тест и приёмка

- `build_graph.py` на пилотном наборе: 4 узла, рёбра по таблице бэкфилла; отчёт без
  ошибок целостности; повторный запуск идемпотентен.
- Негативные проверки валидатора: висящая `dst`, self-loop, цикл в `prerequisite` —
  ловятся (можно временным фикстур-кейсом).
- `retrieve.recommend(... tags=["segment tree"], rating=1700 ...)` возвращает непустые
  `next_techniques`, согласованные с графом.
- Открыть `docs/graph.html`: за ~1 минуту видна структура 4 техник и типы связей;
  раскладка детерминирована, рёбра различимы по цвету.
- `docs/index.html`: L4 = готово, карта файлов актуальна.

## Вне объёма (YAGNI)

- Многошаговое планирование траектории (только 1 шаг обхода).
- Узлы-задачи в графе (узлы = только техники; задачи остаются в `representative_problems`).
- Веса/вероятности рёбер, персонализация порядка.
- Интерактивная перетаскиваемая раскладка (только статичный детерминированный layout).

## Затронутые файлы

- `cards/_template.md`, `.claude/skills/pattern-card/SKILL.md` — новые поля + гайд.
- `cards/*.md` (4 шт.) — бэкфилл связей.
- `rag/schema.sql` — таблица `technique_edges`.
- `rag/build_graph.py` (новый), `rag/export_graph.py` (новый).
- `rag/retrieve.py` — `recommend()` + графовый обход.
- `docs/graph.html` (новый, генерируемый), `docs/index.html` — статус L4 и карта файлов.
