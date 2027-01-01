# Карта курирования недостающих карточек (приоритизация)

**Дата:** 2026-06-26 · **Тип:** только анализ и план (read-only; карточки НЕ создаются).
**Источники:** `golden_mapping_review.yaml` (классы пробелов), `golden_queries.yaml`
(грейд/бакет каждой техники), локальные `corpus/*_slice.sqlite` (проверка editorial-якоря,
инвариант №2). **Контекст:** диагностический цикл long_ru закрыт (PR #25); карточка
`two-sat` уже создана и заэмбеждена в этой волне — из списка пробелов исключена.

> Это план для выбора владельцем «что и в каком порядке создавать». Создание карточек,
> правки golden/FLOOR/eval_harness/кода/live-БД — НЕ здесь.

---

## Два класса пробелов (не путать)

| класс | смысл | сколько |
|---|---|---|
| **UNMATCHED** | техника из запроса, для которой резолвер не нашёл **ни одного** кандидата-карточки | **20** |
| **pick:null** | кандидат(ы) есть, но ревьюер **не подтвердил** (cover<1.0 = фаззи-совпадение) | **17** (вкл. `two-sat` — сделана) |

**Вывод по `pick:null`:** все 17 «кандидатов» — **фаззи-шум неверной техники**
(`mos→lca-binary-lifting` cover 1.0, `lis→sliding-window` 1.0, `dsu-on-tree→mst-kruskal`
1.0, `prefix-sums→suffix-array` 0.5, `bipartite-matching→aho-corasick` 0.5 …). **Доразрешать
(подтвердить кандидата) нечего — 0 из 17.** Каждая `pick:null` = такой же реальный пробел,
как UNMATCHED, просто с обманчивым фаззи-кандидатом → **рекомендация: все кандидаты отклонить**
(оставить `pick:null`), технику закрывать собственной карточкой.

---

## Модель приоритета

Список техник в review **выведен** из запросов `golden_queries.yaml`, поэтому «всплывает в
golden» — true почти для всех. Дифференциатор:

1. **Грейд-3 цель в НЕ-tag бакете** (`paraphrase`/`crosslang`/`long_ru`) = техника, на которую
   реальный запрос целевого workload указывает как на точную, а карточки нет → **структурный
   промах** (как `two-sat` в `long_ru_2sat`). Высший вес.
2. **Базовость/частотность на CF** (estimate) — базовые приёмы тянут много задач.
3. **Якорь editorial есть локально** (инвариант №2) — без чистого якоря карточку не выдумывать.

`tag`-бакет — контрольный (не целевой workload), поэтому grade-3 только в `tag` → понижает приоритет.

### Якорь — оговорка
Проверка якоря — **keyword-поиск** по `tags/title/editorial` срезов. Он может **пропускать**
(напр. `two-sat` не нашёлся по «two sat», хотя в корпусе тег «2-sat»). Поэтому «⚠ не найден» =
**проверить вручную перед карточкой**, а не «якоря нет». «✓ slice:проблема(поле,×N)» = найден.

---

## Рекомендованный порядок P1 (быстрые победы + высокий nq)

Базовые приёмы с чистым якорем и реальной grade-3 целью — первыми (дёшево, тянут многое):

1. **prefix-sums** — базовейший; ✓ `combinatorics:1204E`. (кандидат `suffix-array` — шум)
2. **coordinate-compression** — базовый компаньон; ✓ `adv_dp:1950G` (×4).
3. **difference-array** — пара к prefix-sums; ✓ `ph0_segtree:1707B`. (кандидат `z-function` — шум)
4. **monotonic-stack** — частый (nearest-greater/largest-rectangle); ✓ `adv_dp:1913D`.
5. **monotonic-deque** — sliding-window max; ✓ `ph0_segtree:1290A`.
6. **sparse-table** — базовый RMQ, nq=4; ✓ `binsearch:1709D` (×4).
7. **knapsack** — базовый DP, очень частый; ✓ `adv_dp:1132E`.
8. **lis** — базовый DP; ✓ `greedy:1817A` (×3). (кандидат `sliding-window` 1.0 — шум)
9. **bipartite-matching** — nq=5, цель в long_ru; открывает кластер matchings/flows; ✓ `graphs:1949I` (tag ×10).
10. **max-flow-dinic** — макс. nq=8, хаб потоков; ✓ `graphs:730I` (×5).
11. **mos** — офлайн-запросы, цель в long_ru; ✓ `number_theory:1444A` (sqrt ×32). (кандидат `lca` 1.0 — шум)
12. **cht** (Convex Hull Trick) — DP-опт, цель в crosslang/long_ru; ✓ `adv_dp:988F` (×3).

> Первые **8** — базовые «строительные» приёмы (могут пересекаться с хабами-foundations —
> см. «Нужно решение владельца»). Пункты **9–12** открывают/усиливают кластеры потоков и
> офлайн-запросов и попадают в целевые бакеты.

---

## Полная таблица (36 активных пробелов + two-sat=DONE)

Класс: **UNM** = unmatched · **PN→cand** = pick:null (кандидат-шум, отклонить).
golden: максимальный грейд @ бакеты (nq = число запросов). Якорь: ✓ найден / ⚠ проверить.

| техника | класс | всплывает в golden (grade@bucket, nq) | якорь | приоритет | примечание |
|---|---|---|---|---|---|
| prefix-sums | PN→suffix-array(.5) | g3 @paraphrase; long_ru (nq2) | ✓ combinatorics:1204E | **P1** | базовейший; cand=шум→reject |
| coordinate-compression | UNM | g3 @paraphrase; long_ru (nq3) | ✓ adv_dp:1950G ×4 | **P1** | базовый компаньон |
| difference-array | PN→z-function(.5) | g3 @paraphrase (nq1) | ✓ ph0_segtree:1707B | **P1** | пара к prefix-sums; reject |
| monotonic-stack | UNM | g3 @paraphrase (nq1) | ✓ adv_dp:1913D ×2 | **P1** | частый |
| monotonic-deque | UNM | g3 @paraphrase (nq1) | ✓ ph0_segtree:1290A | **P1** | sliding-window max |
| sparse-table | UNM | g3 @crosslang,paraphrase,tag (nq4) | ✓ binsearch:1709D ×4 | **P1** | базовый RMQ |
| knapsack | UNM | g3 @crosslang,long_ru,paraphrase (nq3) | ✓ adv_dp:1132E | **P1** | базовый DP; hard-neg |
| lis | PN→sliding-window(1.0) | g3 @crosslang,paraphrase (nq2) | ✗ нет чистого якоря (1304/D — конструктив; 960/F — граф-вариант; O(n log n) tails не покрыт) | **→ отложено** | cover1.0=ШУМ→reject; нужен срез с задачей, где binsearch/patience sorting — основной приём |
| bipartite-matching | PN→aho-corasick(.5) | g3 @crosslang,long_ru,named,tag (nq5) | ✓ graphs:1949I tag×10 | **P1** | хаб matchings; reject |
| max-flow-dinic | UNM | g3 @crosslang,named,tag (nq8) | ✓ graphs:730I ×5 | **P1** | хаб потоков, макс nq |
| mos | PN→lca-binary-lifting(1.0) | g3 @long_ru,paraphrase,tag (nq3) | ✗ нет чистого якоря (1335/E2 и 1771/F — оба editorial отвергают Mo's в пользу другого решения) | **→ отложено** | cover1.0=ШУМ→reject; нужен ETL offline/sqrt-decomposition срез |
| cht | UNM | g3 @crosslang,long_ru,named (nq4) | ✗ нет чистого якоря (1715/E — только DP-формула, механика огибающей не описана; 988/F — Li Chao tree, не CHT) | **→ отложено** | отделить от li-chao; нужен срез с разбором построения hull |
| fft-ntt | UNM | g3 @crosslang,long_ru,named (nq3) | ✓ combinatorics:1559E tag×4 | **P2** | продвинутый; тяжёлая карточка |
| divide-conquer-dp | PN→centroid(.67) | g3 @named; long_ru (nq3) | ✓ adv_dp:1285D tag×26 | **P2** | DP-опт; reject |
| dsu-on-tree | PN→mst-kruskal(1.0) | g3 @long_ru,named,tag (nq3) | ✓ adv_dp:1132E (sack) | **P2** | деревья; cover1.0=ШУМ→reject |
| min-cost-flow | PN→mst-kruskal(.67) | g3 @long_ru,tag (nq2) | ✓ graphs:1511D | **P2** | после max-flow; reject |
| min-cut | PN→dp-digit(.5) | g3 @crosslang,tag (nq3) | ✓ graphs:808F ×2 | **P2** | семейство потоков; reject |
| bellman-ford | UNM | g3 @named,paraphrase (nq3) | ⚠ graphs:1187G ×1 r2500 (тонкий) | **P2** | якорь тонкий → возможно CP-Algorithms |
| crt | UNM | g3 @crosslang,named (nq2) | ✓ combinatorics:1748D tag | **P2** | теория чисел |
| meet-in-the-middle | UNM | g3 @paraphrase (nq1) | ✓ adv_dp:1006F tag×5 | **P2** | — |
| edit-distance | UNM | g3 @paraphrase (nq1) | ⚠ не найден keyword | **P2** | базовый строковый DP; **проверить якорь** |
| persistent-segtree | UNM | g3 @long_ru (nq1) | ✓ adv_dp:960F ×2 | **P2** | продвинутый |
| treap | UNM | g3 @crosslang,named (nq2) | ✓ trees:1286B (cartesian) ×3 | **P2** | BBST, продвинутый |
| li-chao | PN→aho-corasick(.5) | g3 @named; crosslang,long_ru (nq3) | ✓ adv_dp:988F | **P2** | родств. CHT; reject |
| suffix-automaton | PN→aho-corasick(.5) | g3 @named,tag (nq2) | ✓ strings:1202E | **P3** | продвинутые строки; reject |
| eertree | UNM | g3 @named,tag (nq2) | ✓ adv_dp:1771D (palindromic tree) | **P3** | продвинутые строки |
| gauss | UNM | g3 @named (nq1) | ✓ graphs:845G ×3 | **P3** | СЛАУ по модулю, продвинутый |
| mobius | UNM | g3 @named (nq1) | ✓ combinatorics:1559E ×3 | **P3** | продвинутая NT |
| dsu-rollback | PN→mst-kruskal(.5) | g3 @tag only (nq2) | ✓ graphs:1324F ×3 | **P3** | цель только в tag; reject (или alias к dsu) |
| gcd-euclid | PN→gcd-difference-trick(.5) | g2 @named (nq1) | ✓ number_theory:1458A ×7 | **P3** | не grade-3; покрыто NT-хабом; reject |
| lca-euler-rmq | PN→euler-tour-subtree(.33) | g2 @paraphrase,tag (nq2) | ✓ trees:877E ×6 | **P3** | альт. LCA; не grade-3 → alias к lca-binary-lifting? reject |
| sqrt-decomposition | PN→centroid(.5) | g1 @tag (nq1) | ✓ trees:1286B ×3 | **P3** | только tag/grade1; низкий; reject |
| spfa | UNM | g2 @named,tag (nq2) | ⚠ не найден | **P3** | не grade-3; редко именуется → alias к bellman-ford |
| ext-euclid | UNM | g3 @named (nq1) | ⚠ не найден keyword | **P3** | базовый NT; **проверить якорь** (likely в NT) |
| knuth-opt | PN→greedy-foundations(.5) | g3 @named (nq1) | ⚠ не найден | **P3** | редкая DP-опт; нет якоря → **отложить**/CP-Algorithms; reject |
| lucas | UNM | g3 @named (nq1) | ⚠ не найден | **P3** | продвинутая комбинаторика; **отложить** до якоря |
| two-sat | (был PN→sliding-window .5) | g3 @long_ru,tag (nq3) | — | **DONE** | карточка создана и заэмбеждена (PR #25) |

---

## Нужно решение владельца

1. **Старт P1.** Подтвердить порядок (или переставить). Рекомендация: начать с 6 базовых
   (`prefix-sums`, `coordinate-compression`, `difference-array`, `monotonic-stack`,
   `monotonic-deque`, `sparse-table`) — дёшево, чистые якоря, тянут paraphrase/crosslang.
2. **Базовые приёмы: карточка vs секция хаба.** `prefix-sums`/`difference-array`/
   `monotonic-*`/`coordinate-compression` могут быть либо отдельными карточками, либо частью
   хаба (`two-pointers-foundations`/новый `basics-foundations`). Это влияет на гранулярность
   графа L4 — твоё решение до старта.
3. **`pick:null` — массовый reject.** Рекомендую все 16 активных кандидатов отклонить (они —
   фаззи-шум). Технически это правка `golden_mapping_review.yaml` (human-review файл) —
   **не делал** (вне read-only). Подтверди — оформлю отдельным заходом.
4. **Кластер потоков.** `max-flow-dinic`/`bipartite-matching`/`min-cost-flow`/`min-cut` —
   связный новый кластер, но editorial-якоря частичные (потоки не были отдельным срезом).
   Возможно нужен отдельный `flows_slice` (ETL) перед карточками — отдельная волна/решение.
5. **«⚠ якорь не найден»** (`edit-distance`, `ext-euclid`, `lucas`, `knuth-opt`, `spfa`):
   keyword-поиск мог пропустить (как с two-sat). До карточки — ручная проверка якоря; где
   якоря реально нет — **CP-Algorithms** (как у хабов) или **отложить**, карточку не выдумывать.
6. **Слияния/алиасы вместо карточек:** `spfa`→alias `bellman-ford`; `lca-euler-rmq`→alternative
   `lca-binary-lifting`; `gcd-euclid`→секция `number-theory-foundations`. Решить, что не плодить
   отдельной карточкой.
7. **two-sat в golden.** Напоминание из прошлой волны: golden rel для `long_ru_2sat` всё ещё
   указывает на `scc-condensation`; ввод `two-sat` в golden rel + пере-проверка FLOOR — отдельное
   решение (не в этом плане).

---

## Отложено: нужен ETL/материал (фиксация 2026-06-29)

Разведка editorial-якорей проведена read-only (все срезы corpus/*.sqlite). Три техники
переведены из P1 в «отложено» — не «нет карточки», а «нет чистого anchor для pattern-card».
CP-Algorithms-fallback для них не применять (правило: хабы-foundations — CP-Algorithms,
конкретные приёмы — editorial-first).

| техника | что нашлось | почему не якорь | что нужно |
|---|---|---|---|
| **mos** | `1335/E2`: *"Mo's is possible but hard to implement, so I won't describe it here"*; `1771/F`: *"If this were not online mode, Mo Algorithm could be used"* | Оба editorial **отвергают** технику в пользу другого решения | Новый ETL-срез с тегами `offline` + `sqrt-decomposition`; нужна задача, где Mo's — основной приём |
| **lis** | `1304/D` (Shortest/Longest LIS) — конструктив O(n); `960/F` (Pathwalks) — LIS на графе через map | `1304/D` учит конструированию перестановки, не алгоритму. `960/F` использует `std::map`, не `lower_bound`/tails array; граф-вариант | Нужен срез с задачей, где O(n log n) patience sorting / binary search on tails — **основной** приём |
| **cht** | `1715/E` (Long Way Home) — есть формула `min_u(d[u]+(u−v)²)`; `988/F` — Li Chao tree; `1625/C`, `1858/D` — однострочные упоминания | `1715/E` называет CHT, но не объясняет построение огибающей. `988/F` — Li Chao, не классическая CHT (deque/monotone hull) | Нужен срез с задачей, где editorial разбирает построение convex hull из прямых и запрос минимума |

> `li-chao` (P2 в таблице) — **отдельная** техника с отдельным якорем (`988/F` подходит для
> карточки Li Chao tree). Не смешивать с CHT.

---

## Состояние P1 на 2026-06-29 / Что создавать дальше

### P1: итог

| # | техника | статус |
|---|---|---|
| 1 | prefix-sums | **DONE** — `cards/prefix-sums.md` |
| 2 | coordinate-compression | **DONE** — `cards/coordinate-compression.md` |
| 3 | difference-array | **DONE** — `cards/difference-array.md` |
| 4 | monotonic-stack | **DONE** — `cards/monotonic-stack.md` |
| 5 | monotonic-deque | **DONE** — `cards/monotonic-deque.md` |
| 6 | sparse-table | **DONE** — `cards/sparse-table.md` |
| 7 | knapsack | **DONE** — `cards/dp-knapsack.md` |
| 8 | lis | **→ отложено** (нет editorial-якоря) |
| 9 | bipartite-matching | **DONE** — `cards/bipartite-matching.md` |
| 10 | max-flow-dinic | **DONE** — `cards/max-flow-dinic.md` |
| 11 | mos | **→ отложено** (нет editorial-якоря) |
| 12 | cht | **→ отложено** (нет editorial-якоря) |

P1 полностью закрыт, кроме трёх отложенных.

### Готово к созданию без нового ETL (P2, чистый anchor)

| техника | anchor | приоритет |
|---|---|---|
| **divide-conquer-dp** | `adv_dp:1285D` tag×26 | P2 |
| **dsu-on-tree** | `adv_dp:1132E` (small-to-large / DSU on tree) | P2 |
| **min-cost-flow** | `graphs:1511D` | P2 |
| **min-cut** | `graphs:808F` ×2 | P2 |
| **crt** | `combinatorics:1748D` tag | P2 |
| **meet-in-the-middle** | `adv_dp:1006F` tag×5 | P2 |
| **persistent-segtree** | `adv_dp:960F` ×2 | P2 |
| **treap** | `trees:1286B` (cartesian tree) ×3 | P2 |
| **li-chao** | `adv_dp:988F` (Li Chao tree — отдельно от CHT) | P2 |
| **fft-ntt** | `combinatorics:1559E` tag×4 | P2, тяжёлая |
| **suffix-automaton** | `strings:1202E` | P3 |
| **eertree** | `adv_dp:1771D` (palindromic tree) | P3 |
| **gauss** | `graphs:845G` ×3 | P3 |
| **mobius** | `combinatorics:1559E` ×3 | P3 |

### Требует ручной проверки якоря до карточки (⚠)

`bellman-ford` (anchor тонкий: r2500), `edit-distance` (keyword не найден),
`ext-euclid` (keyword не найден), `knuth-opt` (нет якоря → вероятно отложить),
`lucas` (нет якоря → вероятно отложить), `spfa` (нет якоря → alias к bellman-ford?).

---

## ⚠ Операционные подвохи build_golden (зафиксировано 2026-06-29)

### 1. `propose` ПЕРЕЗАПИСЫВАЕТ ручные picks

`build_golden.py propose` перезаписывает **весь** `golden_mapping_review.yaml`,
сбрасывая ранее подтверждённые picks для AMBIGUOUS-техник (cover < 1.0 или несколько
кандидатов) в `null`. AUTO-PICK перехватывает новые слаги, но старые ручные пики теряются.

**Протокол после каждого `propose`:**
1. `git show HEAD:golden_mapping_review.yaml` — извлечь старые подтверждённые picks.
2. Влить их обратно в новый файл скриптом (как `curator/backfill.py`-паттерн), сохраняя
   только новые авто-пики и добавляя новые ручные.
3. Затем запускать `build` (Phase B).

Без этого шага каждый `propose` тихо деградирует golden: часть техник выпадает из
mapping → часть запросов дропается → метрики падают без видимой причины.

### 2. Известные ложные авто-пики (занулять при каждом `propose`)

| slug | авто-пик | почему ложный |
|---|---|---|
| `dsu-on-tree` | `28:mst-kruskal` | cover=1.0 по токену «dsu», но Краскал ≠ DSU on tree |
| `divide-conquer-dp` | `5:centroid-decomposition` | cover=0.67, centroid-decomp ≠ D&C DP |

Оба slug → `null` вручную после propose (у техник нет карточек).
`dsu-on-tree` появится как AUTO-PICK снова при следующем propose — проверять.

### 3. `min-cut` — оставлять `null`

Slug `min-cut` фаззи-матчится на `flows-foundations` и `min-cut-bipartite-reduction`.
Правильное состояние: `pick: null`. Карточки-алгоритма min-cut не создавать.
Запросы `cross_maxflow` / `cross_mincut` покрыты через явный `flows-foundations: 1`
в `relevant_techniques` (`golden_queries.yaml` строки 127–128).

---

## Перепроверка якорей P2/P3 (2027-01-01)

Прочитаны сами разборы, а не только совпадения по ключевым словам. Раздел «Готово к созданию
без нового ETL» выше в части этих техник **устарел**.

| техника | итог | основание |
|---|---|---|
| **meet-in-the-middle** | **DONE** — `cards/meet-in-the-middle.md` | `1006/F` разбирает приём целиком; ещё `1767/E`, `1105/E` |
| **dsu-rollback** | **DONE** — `cards/dsu-rollback.md` | `813/F`: откаты и рекурсия по отрезкам запросов (`1324/F` из таблицы не про откат DSU) |
| **gauss** | частично — `cards/xor-basis.md` | `845/G`, `1163/E` дают базис над GF(2); СЛАУ общего вида **не покрыта** |
| **li-chao** | отложено | `988/F`: одно предложение, основное решение — обычное ДП |
| **persistent-segtree** | отложено | `960/F`, `833/B`: только упоминание |
| **treap** | отложено | разборы лишь называют treap вариантом структуры; `1286/B` тоже |
| **crt** | отложено | `1748/D`: вместо разбора ссылка на блог |
| **fft-ntt** | отложено | `1559/E`: тег есть, решение — рюкзак с префиксными суммами и Мёбиус |
| **suffix-automaton** | отложено | `1202/E`: назван среди вариантов, разбор выбирает sqrt-эвристику |
| **eertree** | отложено | `1771/D`: ДП по парам вершин, палиндромного дерева нет |
| **mobius** | якорь есть | `1559/E`: формула с функцией Мёбиуса выведена полностью — следующий кандидат |

Отложенным техникам нужен новый ETL-срез. `lis`, `mos` и `cht` проверены и по
`foundations_slice` (2266 задач): чистого якоря там тоже нет.

---

## Полный корпус: якоря отложенных техник (2027-01-01)

Просмотрены все разборы `open-r1/codeforces` (6097 из 10 024 задач), а не тематические срезы.
Этот раздел **заменяет** вывод «нужен новый ETL-срез» выше. Срез собирается так:

```
python scripts/corpus_etl.py build --skip-tests --require-editorial --ids "877/F,1080/F,..." --out corpus/anchors_slice.sqlite
```

| техника | итог | якорь |
|---|---|---|
| **mos** | **DONE** — `cards/mos-algorithm.md` | `877/F`, `1476/G` |
| **persistent-segtree** | **DONE** — `cards/persistent-segment-tree.md` | `1080/F`, `837/G` |
| **fft-ntt** | **DONE** — `cards/fft-ntt.md` | `1096/G`, `993/E` |
| **crt** | **DONE** — `cards/chinese-remainder-theorem.md` | `1500/B` |
| **mobius** | **DONE** — `cards/mobius-function.md` | `803/F`, `915/G`, `1559/E` |
| **ext-euclid** | **DONE** — `cards/extended-euclid.md` | `1728/E` (диофантово уравнение) |
| **gauss** | **DONE** — `cards/gaussian-elimination.md` | `1155/E`, `832/E` |
| **treap** | **DONE** — `cards/treap.md` | `809/D`, `863/D` (разбор 809/D чище, чем `1109/C`) |
| **suffix-automaton** | **DONE** — `cards/suffix-automaton.md` | `1780/G` |
| **mst-prim** | **DONE** — `cards/mst-prim.md` | `1245/D` |
| **bellman-ford** | **DONE** — `cards/bellman-ford.md` (SPFA — вариант внутри карточки) | `1450/E`, `1112/G`, `1366/F` |
| **sqrt-decomposition** | **DONE** — `cards/sqrt-decomposition.md` | `992/E`, `1942/F` |
| **sprague-grundy** | **DONE** — `cards/sprague-grundy.md`, в плане её не было | `603/C`, `2004/E` |
| **euler-path** | **DONE** — `cards/euler-path.md`, в плане её не было | `1152/E`, `1361/C` |
| **li-chao** | **DONE** — `cards/li-chao-tree.md`, якорь CP-Algorithms | `1303/G` — только применение, само дерево не разобрано |
| **lis** | **DONE** — `cards/longest-increasing-subsequence.md`, якорь CP-Algorithms | в датасете ни один разбор не описывает алгоритм за `O(n log n)` |
| **cht** | **DONE** — `cards/convex-hull-trick.md`, якорь CP-Algorithms | в датасете построение огибающей прямых не разобрано; `1765/F` — про оболочку точек |
| **lucas** | **DONE** — `cards/lucas-theorem.md`, якорь CP-Algorithms | `1673/E`, `838/C` — только применение |
| **knuth-opt** | **DONE** — `cards/knuth-optimization.md`, якорь CP-Algorithms | `1832/F` — только применение |
| **геометрия** (новый кластер) | **DONE** — хаб, `convex-hull`, `sweep-line`, `minkowski-sum`, `picks-theorem` | `1142/C`, `1194/E`, `1195/F`, `1548/D1` и др. |
| **ternary-search** | **DONE** — `cards/ternary-search.md`, в плане её не было | `1848/D`, `1354/C2` |
| **eertree**, **edit-distance** | якоря нет | в датасете только упоминания; статей CP-Algorithms на эти темы тоже нет |

Для `lis`, `cht`, `li-chao`, `lucas` и `knuth-opt` владелец разрешил CP-Algorithms (CC BY-SA 4.0) 2027-01-01. Исключение
касается только этих пяти техник: остальные приёмы по-прежнему строятся на editorial.
