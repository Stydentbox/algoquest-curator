"""Cross-encoder reranker (bge-reranker-v2-m3). NEVER an embedding/bi-encoder; never Ollama /api/embed."""

MAX_LENGTH = 512
# По умолчанию запрос занимает до 3/4 окна, и от карточки остаётся 128 токенов. Делим поровну:
# обычный запрос короче 256 токенов, а раздутый больше не вытесняет текст карточки.
QUERY_MAX_LENGTH = MAX_LENGTH // 2


class FlagReranker:
    def __init__(self, model: str = "BAAI/bge-reranker-v2-m3", use_fp16: bool | None = None):
        from FlagEmbedding import FlagReranker as _FR  # lazy: heavy torch import
        if use_fp16 is None:
            # fp16 is a big win on CUDA but EMULATED (10-50x slower) on CPU — auto-detect.
            try:
                import torch
                use_fp16 = torch.cuda.is_available()
            except Exception:
                use_fp16 = False
        self._m = _FR(model, use_fp16=use_fp16, max_length=MAX_LENGTH,
                      query_max_length=QUERY_MAX_LENGTH)
        self.name = model

    def score(self, query: str, docs: list[tuple[int, str]]) -> list[tuple[int, float]]:
        if not docs:
            return []
        pairs = [[query, text] for _, text in docs]
        raw = self._m.compute_score(pairs, normalize=True)
        scores = raw if isinstance(raw, list) else [raw]
        return [(cid, float(s)) for (cid, _), s in zip(docs, scores)]


def rerank_fn_factory(conn, reranker):
    def rerank_fn(query: str, ids: list[int]):
        if not ids:
            return []
        cur = conn.cursor()
        cur.execute("SELECT id, full_text FROM cards WHERE id = ANY(%s)", (list(ids),))
        text_by_id = {r[0]: r[1] for r in cur.fetchall()}
        cur.close()
        docs = [(cid, text_by_id.get(cid, "")) for cid in ids]
        scored = reranker.score(query, docs)
        return [cid for cid, _ in sorted(scored, key=lambda x: -x[1])]

    return rerank_fn
