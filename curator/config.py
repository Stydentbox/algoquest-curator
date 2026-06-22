import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    pg_dsn: str
    ollama_host: str
    active_embed_model: str


def settings() -> Settings:
    missing = [k for k in ("PG_DSN", "OLLAMA_HOST", "ACTIVE_EMBED_MODEL") if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"unset env: {', '.join(missing)} (no hardcoded defaults by design)")
    return Settings(os.environ["PG_DSN"], os.environ["OLLAMA_HOST"], os.environ["ACTIVE_EMBED_MODEL"])
