"""
rag/common.py — общие утилиты слоя L3.

Конфигурация через окружение:
    PG_DSN       postgresql://user:pass@host/db   (по умолчанию локальный algoquest)
    OLLAMA_URL   http://localhost:11434
    EMBED_MODEL  nomic-embed-text
    EMBED_DIM    768

Зависимости: requests, psycopg2-binary, pyyaml
"""
from __future__ import annotations
import os
import json
import urllib.request
from typing import Any

PG_DSN = os.environ.get("PG_DSN", "postgresql://localhost/algoquest")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text")
EMBED_DIM = int(os.environ.get("EMBED_DIM", "768"))


def embed(text: str) -> list[float]:
    """Эмбеддинг текста локальной моделью через Ollama (/api/embeddings)."""
    payload = json.dumps({"model": EMBED_MODEL, "prompt": text}).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/embeddings", data=payload,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read())
    vec = data.get("embedding")
    if not vec:
        raise RuntimeError(f"empty embedding from Ollama ({EMBED_MODEL})")
    if len(vec) != EMBED_DIM:
        raise RuntimeError(f"dim mismatch: got {len(vec)}, expected {EMBED_DIM}. "
                           f"Поправь EMBED_DIM и vector(N) в schema.sql.")
    return vec


def to_pgvector(vec: list[float]) -> str:
    """Литерал pgvector: '[v1,v2,...]' для каста ::vector."""
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def connect():
    import psycopg2
    return psycopg2.connect(PG_DSN)


def parse_card(path: str) -> dict[str, Any]:
    """Разбор Obsidian-карточки: YAML frontmatter + тело."""
    import yaml
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()
    fm: dict[str, Any] = {}
    body = raw
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            fm = yaml.safe_load(parts[1]) or {}
            body = parts[2]
    return {"frontmatter": fm, "body": body, "raw": raw}


def _section(body: str, header: str) -> str:
    """Достать текст раздела '## header' до следующего '## '."""
    lines = body.splitlines()
    out, grab = [], False
    for ln in lines:
        if ln.strip().startswith("## "):
            grab = ln.strip()[3:].strip().lower().startswith(header.lower())
            continue
        if grab:
            out.append(ln)
    return "\n".join(out).strip()


def compose_embedding_text(card: dict[str, Any]) -> str:
    """Семантически богатый текст карточки для эмбеддинга (без блока кода-идиомы)."""
    fm = card["frontmatter"]
    body = card["body"]
    parts = [
        str(fm.get("technique", "")),
        " ".join(fm.get("aliases", []) or []),
        " ".join(fm.get("tags", []) or []),
        _section(body, "Идея"),
        _section(body, "Когда применять"),
    ]
    return "\n".join(p for p in parts if p).strip()
