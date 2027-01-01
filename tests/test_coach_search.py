import os
import urllib.error

import pytest
from fastapi.testclient import TestClient

from integrations import coach_hook

client = TestClient(coach_hook.app)
CARD = {"id": "treap", "technique": "Декартово дерево", "tags": ["trees"], "rating_min": 1800,
        "rating_max": 2900, "representative_problems": ["809/D"], "score": 0.61}


def test_search_passes_arguments_and_returns_options(monkeypatch):
    seen = {}

    def fake(query, k, rating):
        seen.update(query=query, k=k, rating=rating)
        return [CARD]

    monkeypatch.setattr(coach_hook, "search", fake)
    r = client.post("/search", json={"query": "  вырезать кусок массива  ", "rating": 1900, "k": 4})
    assert r.status_code == 200
    assert seen == {"query": "вырезать кусок массива", "k": 4, "rating": 1900}
    assert r.json()["cards"] == [CARD]
    assert "вариант" in r.json()["note"]                  # не выдаём догадку за ответ


def test_search_returns_three_cards_by_default(monkeypatch):
    monkeypatch.setattr(coach_hook, "search", lambda query, k, rating: [CARD] * k)
    assert len(client.post("/search", json={"query": "кратчайший путь"}).json()["cards"]) == 3


@pytest.mark.parametrize("body", [
    {}, {"query": ""}, {"query": "   "}, {"query": "x" * 4001},
    {"query": "граф", "k": 0}, {"query": "граф", "k": 6}])
def test_search_rejects_bad_requests(monkeypatch, body):
    monkeypatch.setattr(coach_hook, "search", lambda **kw: pytest.fail("поиск не должен вызываться"))
    assert client.post("/search", json=body).status_code == 422


@pytest.mark.parametrize("path,body,name", [
    ("/search", {"query": "граф"}, "search"), ("/recommend", {"tags": ["graphs"]}, "recommend")])
def test_backend_down_is_503_without_details(monkeypatch, path, body, name):
    def down(**kw):
        raise urllib.error.URLError("secret-host:11434 refused")

    monkeypatch.setattr(coach_hook, name, down)
    r = client.post(path, json=body)
    assert r.status_code == 503 and "secret-host" not in r.text


@pytest.mark.skipif(not (os.environ.get("PG_DSN") and os.environ.get("OLLAMA_HOST")), reason="нужны БД + Ollama")
def test_search_live_finds_card_by_description():
    r = client.post("/search", json={"query": "найти кратчайшие пути, когда есть рёбра отрицательного веса"})
    assert r.status_code == 200
    cards = r.json()["cards"]
    assert "bellman-ford" in [c["id"] for c in cards]
    assert set(cards[0]) == set(CARD)                     # контракт ответа
