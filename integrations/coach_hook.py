#!/usr/bin/env python3
"""
integrations/coach_hook.py — слой L5: API-граница между движком Curator и продуктом Coach.

Согласно решению по топологии: этот сервис принадлежит Curator (бэкенд). AlgoQuest Coach —
КЛИЕНТ: по последней решённой учеником задаче зовёт /recommend и получает приём + задачи
на закрепление. По описанию задачи своими словами зовёт /search и получает несколько карточек
на выбор. Coach не лезет в pgvector напрямую — только через этот контракт.

Запуск:
    pip install fastapi uvicorn
    uvicorn integrations.coach_hook:app --host 0.0.0.0 --port 8077

Пример запроса от Coach:
    POST /recommend
    {"tags": ["segment tree"], "rating": 1700, "solved": ["339/D"], "k": 1}

    POST /search
    {"query": "найти кратчайшие пути, есть рёбра отрицательного веса", "k": 3}

База или Ollama недоступны — ответ 503, запрос можно повторить позже.
"""
from __future__ import annotations
import os
import sys

# rag/ — соседний пакет; добавляем корень репозитория в путь
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "rag"))
from retrieve_v2 import recommend, search  # noqa: E402

from urllib.error import URLError  # noqa: E402

import psycopg2  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field  # noqa: E402

app = FastAPI(title="AlgoQuest Curator — Coach hook (L5)", version="0.2.0")


@app.exception_handler(URLError)
@app.exception_handler(TimeoutError)
@app.exception_handler(psycopg2.OperationalError)
def backend_unavailable(request: Request, exc: Exception) -> JSONResponse:
    """Ollama или Postgres недоступны. Текст ошибки не отдаём: в нём адреса и параметры подключения."""
    return JSONResponse(status_code=503, content={"detail": "поиск временно недоступен"})


class LastProblem(BaseModel):
    tags: list[str] = Field(default_factory=list, description="теги последней решённой задачи")
    rating: int | None = Field(default=None, description="рейтинг задачи / уровень ученика")
    solved: list[str] = Field(default_factory=list, description="уже решённые задачи (исключить)")
    k: int = Field(default=1, ge=1, le=5)


class SearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=4000,
                       description="название приёма или описание задачи своими словами")
    rating: int | None = Field(default=None, description="скрыть карточки сложнее rating + 300; "
                                                         "без него ищем среди всех")
    k: int = Field(default=3, ge=1, le=5, description="сколько карточек показать на выбор")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "curator-coach-hook"}


@app.post("/recommend")
def recommend_endpoint(p: LastProblem) -> dict:
    """Возвращает рекомендованный приём и задачи на закрепление под профиль ученика."""
    result = recommend(tags=p.tags, rating=p.rating, exclude=p.solved, k=p.k)
    result["request"] = p.model_dump()
    return result


@app.post("/search")
def search_endpoint(p: SearchRequest) -> dict:
    """Карточки, ближайшие к описанию. Это варианты на выбор, а не готовый ответ."""
    return {
        "cards": search(query=p.query, k=p.k, rating=p.rating),
        "note": "Это варианты, а не ответ: по названию или описанию приёма поиск надёжен, "
                "по условию трудной задачи часто ошибается. score — близость текста, не вероятность.",
        "request": p.model_dump(),
    }
