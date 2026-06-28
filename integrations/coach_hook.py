#!/usr/bin/env python3
"""
integrations/coach_hook.py — слой L5: API-граница между движком Curator и продуктом Coach.

Согласно решению по топологии: этот сервис принадлежит Curator (бэкенд). AlgoQuest Coach —
КЛИЕНТ: по последней решённой учеником задаче зовёт /recommend и получает приём + задачи
на закрепление. Coach не лезет в pgvector напрямую — только через этот контракт.

Запуск:
    pip install fastapi uvicorn
    uvicorn integrations.coach_hook:app --host 0.0.0.0 --port 8077

Пример запроса от Coach:
    POST /recommend
    {"tags": ["segment tree"], "rating": 1700, "solved": ["339/D"], "k": 1}
"""
from __future__ import annotations
import os
import sys

# rag/ — соседний пакет; добавляем корень репозитория в путь
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "rag"))
from retrieve_v2 import recommend  # noqa: E402

from fastapi import FastAPI  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

app = FastAPI(title="AlgoQuest Curator — Coach hook (L5)", version="0.1.0")


class LastProblem(BaseModel):
    tags: list[str] = Field(default_factory=list, description="теги последней решённой задачи")
    rating: int | None = Field(default=None, description="рейтинг задачи / уровень ученика")
    solved: list[str] = Field(default_factory=list, description="уже решённые задачи (исключить)")
    k: int = Field(default=1, ge=1, le=5)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "curator-coach-hook"}


@app.post("/recommend")
def recommend_endpoint(p: LastProblem) -> dict:
    """Возвращает рекомендованный приём и задачи на закрепление под профиль ученика."""
    result = recommend(tags=p.tags, rating=p.rating, exclude=p.solved, k=p.k)
    result["request"] = p.model_dump()
    return result
