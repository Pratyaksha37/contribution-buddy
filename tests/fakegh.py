"""A GitHub client that answers from recorded JSON files instead of the network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from buddy.github import GitHub
from buddy.store import Store

GITHUB_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "github"


def load_routes(*names: str) -> dict[str, Any]:
    routes: dict[str, Any] = {}
    for name in names:
        routes.update(json.loads((GITHUB_FIXTURES / f"{name}.json").read_text()))
    return routes


def fake_github(routes: dict[str, Any], requests: list[httpx.Request] | None = None) -> GitHub:
    def handler(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        assert request.method == "GET", "the buddy must only read from GitHub"
        path = request.url.path
        query = dict(request.url.params)
        for key in (f"{path}?{q}" for q in [_q(query, drop_paging=True)]):
            if key in routes:
                return _respond(routes[key], query)
        if path in routes:
            return _respond(routes[path], query)
        return httpx.Response(404, json={"message": "Not Found"})

    return GitHub(Store(":memory:"), transport=httpx.MockTransport(handler))


def _q(query: dict[str, str], drop_paging: bool) -> str:
    items = sorted((k, v) for k, v in query.items() if not (drop_paging and k in ("page", "per_page")))
    return "&".join(f"{k}={v}" for k, v in items)


def _respond(value: Any, query: dict[str, str]) -> httpx.Response:
    if isinstance(value, str):
        return httpx.Response(200, text=value)
    if isinstance(value, list) and query.get("page") not in (None, "1"):
        return httpx.Response(200, json=[])
    return httpx.Response(200, json=value)


def recorded_github(name: str) -> tuple[GitHub, str]:
    """A client that serves answers recorded from a live run (scripts/record_github.py) and never goes online."""
    data = json.loads((GITHUB_FIXTURES / f"{name}.json").read_text())
    store = Store(":memory:")
    for key, value in data["responses"].items():
        store.cache_put("github", key, json.dumps(value))

    def offline(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "not recorded"})

    gh = GitHub(store, transport=httpx.MockTransport(offline), fresh_seconds=1e12)
    return gh, data["recorded_at"]
