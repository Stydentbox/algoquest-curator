# Диагностика recall@10 на бакете `long_ru` — почему 0.804

**Дата:** 2026-06-26 · **База:** `main @ da72c50` (PR #24 смержен) ·
**Метод:** live-прогон stage1 (dense `bge-m3` + sparse, RRF-fuse) по 23 `long_ru`
golden-запросам на рабочей БД `curator-db`, **READ-ONLY**. Stage1 — ровно та
стадия, что формирует `recall@10(stage1)=0.804`; реранкер на recall-потолок не
влияет и не участвует. Воспроизведение: scratchpad-скрипт `longru_diag.py`
(env `PG_DSN`/`OLLAMA_HOST`/`ACTIVE_EMBED_MODEL` из `C:\actions-runner\.env`,
не из репозитория). Подтверждено: прогон дал `mean recall@10(stage1)=0.8043` —
сходится с гейтовым наблюдаемым 0.804.

> Это **только диагностика** (почему), без починки. Ничего в коде/гейтах/golden
> не менялось — единственное изменение в репозитории — этот файл.

---

## Краткий вывод

Все **5 промахов из 23** запросов — одной природы: **dense-эмбеддер ставит
правильную карточку на 14–26 место, чуть ниже отсечки top-10.** Это не обрезка
запроса, не пробел в корпусе и не отсутствие `idea_ru`. Sparse не вытягивает ни
одного промаха (rel вне его top-100 во всех случаях), поэтому `fused == dense`.

→ Потолок recall на `long_ru` — это **точность dense-ранжирования на
естественно-языковых RU-перефразировках**, а не покрытие, длина или двуязычие.
Все промахнувшиеся rel-карточки лежат на ранге ≤ 26 (никогда не дальше
`k_recall=100`) — это «ближние» промахи у самой границы top-10.

---

## 1. Промахи (5 запросов; rel-карточка вне top-10)

| qid | суть запроса (RU) | rel (slug) | ранг rel: dense / fused | sparse | recall@10 |
|---|---|---|---|---|---|
| `long_ru_seglazy_paint` | покрасить отрезок `[l,r]`, в конце вывести итоговую раскраску; запросов много, координаты большие | `34 segment-tree-lazy-propagation` | **14** / 14 | — | 0.00 |
| `long_ru_twoptr_sub` | число подотрезков с суммой ≤ S, линейно, n до 10⁶ | `46 two-pointers-foundations` | **26** / 26 | — | 0.00 |
| `long_ru_binans_split` | разбить массив на K групп, минимизировать макс. сумму; «монотонное проверяемое условие» | `2 binary-search-on-answer` | **22** / 22 | — | 0.00 |
| `long_ru_dsu_offline` | офлайн-связность вершин при пороге веса ребра ≤ w | `13 dsu-union-find` (+ `28 mst-kruskal`) | **24** / 24 | — | 0.50 |
| `long_ru_2sat` | 2-SAT: выполнимость дизъюнкций + построение назначения | `32 scc-condensation` | **25** / 25 | — | 0.00 |

Все запросы — RU (доля кириллицы 0.92–0.99), длина **186–212 символов** (≈ 70–100
токенов). Все rel-карточки **существуют и заэмбеддены под `bge-m3`**
(`embedded_active=true`), у всех заполнен `idea_ru` (кириллица 0.90–0.95).

**Что dense вернул вместо rel (top-10):**

- `seglazy_paint` → `dp-interval, segment-tree-point-update, string-matching-foundations, graph-traversal-foundations, centroid-decomposition, two-pointers-foundations, profile-bitmask-dp, scc-condensation, combinatorics-foundations, sliding-window`
  *(брат по кластеру `segment-tree-point-update` в top-10, а `lazy-propagation` — на 14)*
- `twoptr_sub` → `dp-interval, segment-tree-descent, sos-dp, stars-and-bars, dp-digit, segment-tree-point-update, suffix-array, profile-bitmask-dp, dsu-union-find, dp-bitmask-subsets`
  *(top-10 забит DP; ни `two-pointers`, ни `sliding-window` не попали)*
- `binans_split` → `stars-and-bars, sliding-window, sieve-eratosthenes, inclusion-exclusion, two-pointers-foundations, segment-tree-descent, sos-dp, floyd-warshall, prefix-function-kmp, exchange-argument`
  *(запрос намеренно не называет «бинпоиск», только «монотонное условие»)*
- `dsu_offline` → `dijkstra, graph-traversal-foundations, bridges-articulation, trees-foundations, scc-condensation, dp-on-tree, mst-kruskal(@7), segment-tree-descent, fenwick-tree-bit, euler-tour-subtree`
  *(один из двух rel — `mst-kruskal` — найден на 7; `dsu-union-find` — на 24)*
- `2sat` → `binary-search-on-answer, stars-and-bars, greedy-foundations, two-pointers-foundations, string-matching-foundations, graph-traversal-foundations, dp-interval, inclusion-exclusion, dp-foundations, sliding-window`
  *(2-SAT не назван SCC-терминами; `scc-condensation` — на 25)*

---

## 2. Причина по каждому промаху (категории a/b/c/d)

Категории из задания: **(a)** dense промахивается по смыслу; **(b)** длинный
запрос обрезается; **(c)** карточки нет в корпусе; **(d)** не хватает `idea_ru`
(двуязычие). Отнесение — оценка (`estimate`) по сигналам ранга/языка/длины.

| qid | категория | обоснование |
|---|---|---|
| `seglazy_paint` | **(a)** | rel заэмбеддена, RU, запрос 207 симв. (не обрезан). Dense держит кластер segment-tree, но ранжирует `point-update` выше `lazy-propagation`. Семантическая близость родственных карточек, отсечка по 10 рубит rel(14). |
| `twoptr_sub` | **(a)** | «счёт подотрезков» NL-формулировка тянет DP-карточки; `two-pointers`(26) и `sliding-window` вытеснены. Чистый dense-семантический промах. |
| `binans_split` | **(a)** + лексический | запрос перефразирует «бинпоиск по ответу» как «монотонное проверяемое условие», термин не назван → ни dense (22), ни sparse (нет лексич. зацепки). |
| `dsu_offline` | **(a)**, частичный | `mst-kruskal` найден (7), `dsu-union-find` на 24. Dense выдаёт смежный граф-кластер, но не сам DSU. recall 0.5. |
| `2sat` | **(a)** + пробел курирования | reduction 2-SAT→SCC; dense не наводит мост (scc на 25). Связано с частью 4: техника `two-sat` — **UNMATCHED**, выделенной карточки нет; rel указывает на нижележащую `scc-condensation`. |

**Категория (b) — 0.** Все `long_ru`-запросы 186–212 символов (≈<100 токенов) ≪
окно `bge-m3` (8192 токенов). «long» в имени бакета = многосентенсная
естественно-языковая формулировка, **не** длина в токенах. (Property-тест
`test_overlong_*` искусственно раздувает запрос ×400 — это отдельный инвариант,
не отражает реальные golden-запросы.)

**Категория (c) — 0.** Все 5 rel-карточек присутствуют в `cards` и в `embeddings`
под `bge-m3`. (Оговорка: для `2sat` нет *выделенной* карточки 2-SAT — см. ч.4 —
но размеченный rel `scc-condensation` существует, поэтому recall-промах остаётся
dense-семантическим, а не пробелом.)

**Категория (d) — 0 прямых.** `idea_ru` заполнен у всех rel (кириллица 0.90–0.95),
двуязычие на месте. Но у `binans_split` и `2sat` промах усилен тем, что в
`idea_ru`/`aliases` карточки нет поверхностных терминов запроса («2-SAT»,
«монотонное условие/бинпоиск по ответу») — лексического моста, который мог бы
поднять sparse. Это уточнение к (a), рычаг *смежный* с (d) (обогащение
словаря/алиасов), а не отсутствие `idea_ru`.

---

## 3. Сводка категорий → что это значит для следующего шага

| категория | промахов | доля |
|---|---|---|
| (a) dense промахивается по смыслу | **5 / 5** | 100% |
| (b) обрезка длинного запроса | 0 | — |
| (c) пробел в корпусе (rel отсутствует) | 0 | — |
| (d) нет `idea_ru` | 0 | — |
| *уточнение: лексич. мост (alias/keyword) отсутствует* | 2 / 5 | (внутри a) |

**Что это значит:**

1. **Recall-потолок `long_ru` — это задача dense-ранжирования, а не корпуса.**
   Чинить покрытие/обрезку/двуязычие нечего: всё на месте. Промахи — rel на
   ранге 14–26.
2. **Sparse бесполезен на этих промахах** (rel вне top-100 sparse во всех 5) —
   согласуется со sparse-аблацией (`docs/retrieval-v2-sparse-ablation.md`, коммит
   0d78215). NL-перефразировка по-русски не делит поверхностных токенов с текстом
   карточки.
3. **Промахи «ближние»**: все ≤ 26, ни один не дальше `k_recall=100`. Реранкер
   (final) часть из них поднимает — поэтому финальный nDCG@10 long_ru = 0.666
   выше, чем дал бы голый stage1-cut. Метрика `recall@10(stage1)` упирается в 0.804
   **именно из-за отсечки по 10** против рангов 14–26.
4. **Рычаги** (не выполнять — см. «Нужно решение владельца»): query-side
   расширение/instruct для `bge-m3`; card-side обогащение `aliases`/`idea_ru`
   терминами-мостами; либо измерять recall на бóльшем k. **Измерено**
   (`scripts/longru_diag.py`, прогон на `curator-db`): `recall@10(stage1)=0.804`
   (гейт) → `recall@20(stage1)=0.848` → `recall@30(stage1)=1.000`. То есть @20
   вытягивает только промах ранга 14, а @30 ловит все 5 (ранги 14/22/24/25/26).
   @20/@30 добавлены в `longru_diag.py` как **диагностика, не гейт** (гейт остаётся
   `recall@10`, чтобы не маскировать деградацию ранжирования).

---

## 4. Связь с курированием: карта недостающих карточек (UNMATCHED)

Из `golden_mapping_review.yaml` — техники с `pick: null` (размеченный ревьюером как
«нет подходящей карточки»). **17 UNMATCHED-техник** (top-кандидат с `cover<1.0`
почти всюду — фаззи-шум, подтверждает реальный пробел):

| техника (UNMATCHED) | ближайший кандидат (cover) | кластер-ориентир |
|---|---|---|
| `two-sat` | sliding-window (0.5) | **граф/SCC — совпадает с промахом `long_ru_2sat`** |
| `lis` (НВП) | sliding-window (1.0) | DP |
| `prefix-sums` | suffix-array (0.5) | базовые приёмы |
| `difference-array` | z-function (0.5) | базовые приёмы |
| `sqrt-decomposition` | centroid-decomposition (0.5) | структуры |
| `mos` (алгоритм Мо) | lca-binary-lifting (1.0) | офлайн-запросы |
| `divide-conquer-dp` | centroid-decomposition (0.67) | DP-оптимизации |
| `knuth-opt` | greedy-foundations (0.5) | DP-оптимизации |
| `li-chao` | aho-corasick (0.5) | DP-оптимизации/CHT |
| `dsu-on-tree` | mst-kruskal (1.0) | деревья |
| `dsu-rollback` | mst-kruskal (0.5) | DSU |
| `lca-euler-rmq` | euler-tour-subtree (0.33) | деревья |
| `bipartite-matching` | aho-corasick (0.5) | потоки/паросочетания |
| `min-cost-flow` | mst-kruskal (0.67) | потоки |
| `min-cut` | dp-digit (0.5) | потоки |
| `suffix-automaton` | aho-corasick (0.5) | строки |
| `gcd-euclid` | gcd-difference-trick (0.5) | теория чисел |

**Пересечение с диагностикой recall:** `two-sat` — единственная UNMATCHED-техника,
напрямую всплывшая в промахах `long_ru` (запрос `long_ru_2sat`). Выделенная
карточка 2-SAT (с `idea_ru`, упоминающей сведение к SCC и импликационный граф)
закрыла бы и пробел курирования, и дала бы dense/sparse точный якорь вместо
ранга 25 у `scc-condensation`.

> Учёт (решение #5, выполнено): write-only блок `stats` из
> `golden_mapping_review.yaml` **удалён** — его не читает Phase B (`load_confirmed_mapping`
> берёт только `pick`), а `propose` его перезаписывает; единственный источник истины —
> парс файла. Уточнение к прежней пометке: расхождение было ýже, чем казалось — поля
> `n_techniques: 75` (55 техник-с-кандидатами + 20 без кандидатов) и `n_unmatched: 20`
> были **верны**; устарели лишь `n_ambiguous` (20 → факт **17** `pick:null`) и
> `n_resolved` (35 → **38**). Таблица выше (17 техник) — это набор `pick:null` (есть
> слабый кандидат, но ревьюер не подтвердил); отдельно есть список `unmatched` из **20**
> техник вообще без кандидата — это тоже пробелы курирования, не вошедшие в таблицу.

---

## Нужно решение владельца

Решения, выходящие за рамки «диагностики» — не предпринимал, выношу сюда:

1. **Метрика recall-гейта.** Все промахи ≤ ранга 26; `recall@10(stage1)` режет их
   по отсечке 10, хотя реранкер их видит (k_recall=100). Мерить/гейтить recall на
   бóльшем k (напр. `recall@20`/`@30(stage1)`), отражающем реальный вход
   реранкера? Или оставить @10 как строгий потолок?
2. **Query-side для RU-перефразировок.** Пробовать instruct-режим/query-expansion
   для `bge-m3` на естественно-языковых RU-запросах? Это меняет пайплайн —
   нужен ваш зелёный свет (вне текущей цели «не чинить»).
3. **Card-side словарь-мосты.** Обогащать `aliases`/`idea_ru` поверхностными
   терминами («2-SAT», «бинпоиск по ответу», «скользящее окно») для лексической
   зацепки sparse? Это правка контента карточек — отдельное решение.
4. **Приоритет курирования.** Из 17 UNMATCHED-техник какие закрывать первыми?
   Рекомендация по данным: `two-sat` (пересекается с recall-промахом), затем
   частотные базовые `prefix-sums`/`difference-array`/`lis`/`mos`.
5. **`stats`-блок в `golden_mapping_review.yaml` устарел** (75/20 против факт.
   55/17) — пересчитать/удалить?
