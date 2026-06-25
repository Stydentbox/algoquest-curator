# AlgoQuest Curator — Retrieval Architecture (v2)

Цель: устойчивый поиск pattern-карточек по **длинным запросам на русском** и
по **именам алгоритмов**, при том что датасеты (open-r1/codeforces,
DeepMind CodeContests) — английские. Каждый запрос фактически кросс-языковой.

Несущий принцип: **эмбеддер не несущая конструкция**. Двухстадийный пайплайн
(hybrid recall → cross-encoder rerank) делает систему устойчивой к качеству и
смене эмбеддера. Смена модели = смена конфига, не переписывание.

---

## 1. Хранилище (pgvector)

Вектор живёт НЕ в колонке карточки, а в отдельной таблице с ключом по модели —
чтобы держать несколько эмбеддеров одновременно, делать A/B без реиндекса и
никогда не оставлять БД рассогласованной с `.env`.

```sql
-- карточки
CREATE TABLE cards (
    id            BIGSERIAL PRIMARY KEY,
    technique     TEXT NOT NULL,
    technique_ru  TEXT,                 -- двуязычие: RU-имя техники
    aliases       TEXT[] DEFAULT '{}',  -- EN + RU алиасы (Aho-Corasick, Ахо-Корасик)
    tags          TEXT[] DEFAULT '{}',
    idea          TEXT,                 -- полный текст идеи (EN)
    idea_ru       TEXT,                 -- RU-резюме идеи (генерится qwen при курировании)
    full_text     TEXT,                 -- то, что реально эмбедится / индексится
    difficulty    INT,
    source        TEXT,
    -- лексический арм (генерируемая колонка): EN + RU вместе
    tsv           tsvector GENERATED ALWAYS AS (
                      setweight(to_tsvector('simple',
                          coalesce(technique,'')||' '||coalesce(technique_ru,'')||' '||
                          array_to_string(aliases,' ')), 'A') ||
                      setweight(to_tsvector('russian', coalesce(idea_ru,'')), 'B') ||
                      setweight(to_tsvector('english', coalesce(idea,'')),    'B')
                  ) STORED
);
CREATE INDEX cards_tsv_idx ON cards USING GIN (tsv);

-- эмбеддинги: несколько моделей сосуществуют
CREATE TABLE embeddings (
    card_id     BIGINT REFERENCES cards(id) ON DELETE CASCADE,
    model_name  TEXT NOT NULL,          -- 'nomic-embed-text', 'bge-m3', 'qwen3-emb-768'
    dim         INT  NOT NULL,
    vec         vector,                 -- размерность валидируется на уровне приложения
    PRIMARY KEY (card_id, model_name)
);
-- HNSW-индекс на каждую активную модель (cosine):
-- CREATE INDEX ON embeddings USING hnsw (vec vector_cosine_ops) WHERE model_name='bge-m3';
```

Адопция модели = смена `ACTIVE_EMBED_MODEL` в конфиге. Откат мгновенный.
Старые вектора не удаляются до явного решения.

---

## 2. Двуязычное обогащение карточек (решает кросс-язык)

Dense-эмбеддер кросс-язык переживает. Sparse/BM25 — нет: «Ахо-Корасик» не
сматчится с английской карточкой. Поэтому на этапе курирования (ETL → pattern
card curation) обязательно:

- `technique_ru`, RU-`aliases` (транслитерации и принятые в RU-олимпиадах термины),
- `idea_ru` — короткое RU-резюме идеи (локальный qwen, температура 0).

`full_text`, который идёт в dense-эмбеддер, тоже собирается двуязычным:
`technique | technique_ru | aliases | idea_ru | idea` (RU впереди — важно для
моделей с малым окном). Это единственный надёжный способ заставить лексический
арм работать на русские имена.

---

## 3. Двухстадийный retrieval

```
query (RU, возможно длинный)
   │
   ├── dense:  embed(query, prefix="query:") → pgvector HNSW top-100   (cross-lingual)
   ├── sparse: websearch_to_tsquery → tsv top-100                      (exact terms)
   │
   └── RRF-fusion (k=60)  →  candidates[:100]      ← STAGE 1 (recall)
                                  │
                          cross-encoder rerank      ← STAGE 2 (precision)
                          bge-reranker-v2-m3(query, full_text)
                                  │
                              top-5/10
```

- **RRF** вместо взвешенной суммы score — не требует нормализации шкал (у разных
  моделей score несопоставимы; вы это уже наблюдали: 0.4–0.62 vs 0.65–0.74).
- Реранкер видит полный запрос + полную карточку → длинный русский запрос
  обрабатывается без обрезания именно там, где это решает.
- Опционально: graph-aware expansion — после rerank добавить prerequisite-техники
  из technique dependency graph для богатства контекста (не для метрики ранга).

---

## 4. Кандидаты-эмбеддеры (выбор — по eval, не по вере)

| Модель                 | Окно      | Dim         | Кросс-язык RU | В Ollama | Заметки |
|------------------------|-----------|-------------|---------------|----------|---------|
| nomic-embed-text       | ~512–2k   | 768         | слабо         | да       | baseline |
| **bge-m3**             | **8192**  | 1024        | сильно        | да       | dense+sparse+multivec из коробки, Apache-2.0 |
| Qwen3-Embedding-0.6B   | 32k       | 256–1024*   | средне        | да (офиц. GGUF) | Matryoshka: можно зафиксировать 768 и не менять схему |
| Qwen3-Embedding-4B     | 32k       | до 2560*    | сильно        | тяжелее  | топ качества, дороже |

\* Matryoshka — можно усечь размерность под существующую `vector(768)`.

Реранкер: `bge-reranker-v2-m3` (мультиязычный, кросс-энкодер) — безопасный дефолт.

Маршрут с минимумом риска:
1. Добавить реранкер поверх baseline → замерить на длинных RU-запросах.
2. Если recall слабый → bge-m3 (1024, один реиндекс) + включить sparse-арм.
   Альтернатива без смены схемы — Qwen3 c Matryoshka-768.
3. Реранкер остаётся при любом эмбеддере (он ортогонален).

---

## 5. Интерфейсы (свап = конфиг)

```python
class Embedder(Protocol):
    name: str
    dim: int
    def embed(self, text: str, *, is_query: bool) -> list[float]: ...

class SparseRetriever(Protocol):
    def search(self, query: str, k: int) -> list[int]: ...   # card_ids, ranked

class Reranker(Protocol):
    def score(self, query: str, docs: list[tuple[int, str]]) -> list[tuple[int, float]]: ...

class Fuser(Protocol):
    def fuse(self, rankings: list[list[int]]) -> list[int]: ...
```

Pipeline собирается из реализаций по конфигу. Ablation в тестах = перебор
конфигов на одном и том же golden-set.

---

## 6. Критерии готовности (Definition of Done)

- [ ] `embeddings` мультимодельная; адопция через конфиг; откат без потери данных.
- [ ] Карточки двуязычны; sparse-арм матчит RU-имена алгоритмов.
- [ ] RRF-гибрид + реранкер; recall(до rerank) и nDCG(после) меряются раздельно.
- [ ] Golden-set с бакетами (см. `golden_set.yaml`), ≥30 запросов на бакет.
- [ ] Ablation-матрица с bootstrap-CI на разницу nDCG.
- [ ] Property-тесты: запрос > окна не падает; детерминизм; бюджет латентности.
- [ ] Регресс-гейт в CI: Recall@10 и nDCG@10 ≥ порога на golden-set.
