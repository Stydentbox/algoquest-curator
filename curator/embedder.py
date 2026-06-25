import os
import json
import urllib.request


def _prefix(model: str, *, is_query: bool) -> str:
    m = model.lower()
    if "e5" in m or "qwen" in m:
        return "query: " if is_query else "passage: "
    return ""  # bge-m3, nomic: no instruction prefix


class OllamaEmbedder:
    def __init__(self, model: str, host: str | None = None):
        self.name = model
        self._host = (host or os.environ.get("OLLAMA_HOST") or "").rstrip("/")
        if not self._host:
            raise RuntimeError("OLLAMA_HOST unset")
        self.dim: int | None = None

    def embed(self, text: str, *, is_query: bool) -> list[float]:
        payload = json.dumps(
            {"model": self.name, "input": _prefix(self.name, is_query=is_query) + text}
        ).encode()
        req = urllib.request.Request(
            f"{self._host}/api/embed", data=payload,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read())
        vec = (data.get("embeddings") or [None])[0]
        if not vec:
            raise RuntimeError(f"empty embedding from {self.name}")
        if self.dim is None:
            self.dim = len(vec)
        elif len(vec) != self.dim:
            raise RuntimeError(f"dim drift: {len(vec)} != {self.dim}")
        return [float(x) for x in vec]
