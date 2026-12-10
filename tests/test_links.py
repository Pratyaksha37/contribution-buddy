"""PRD: every fact links to its source, and a check opens each link."""

from __future__ import annotations

import httpx

from buddy.links import check_links, find_links


def test_links_are_found_once_without_trailing_punctuation() -> None:
    text = (
        "1. Fix it\n   https://github.com/a/b/issues/1\n"
        "   - merged a PR (https://github.com/a/b/pull/2).\n"
        "  - src/x.py: read this  (https://github.com/a/b/blob/HEAD/src/x.py)\n"
        "again https://github.com/a/b/issues/1, and `https://github.com/a/b/pull/3`"
    )
    assert find_links(text) == [
        "https://github.com/a/b/issues/1",
        "https://github.com/a/b/pull/2",
        "https://github.com/a/b/blob/HEAD/src/x.py",
        "https://github.com/a/b/pull/3",
    ]


def test_each_link_is_opened_and_broken_ones_are_reported() -> None:
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url)))
        if request.url.path.endswith("/missing.py"):
            return httpx.Response(404)
        if request.method == "HEAD" and request.url.path.endswith("/pull/2"):
            return httpx.Response(405)  # some pages refuse HEAD; a GET is tried
        return httpx.Response(200)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    urls = [
        "https://github.com/a/b/issues/1",
        "https://github.com/a/b/pull/2",
        "https://github.com/a/b/blob/HEAD/missing.py",
    ]
    results = check_links(urls, client=client, pause=0)
    assert [(r.url, r.ok) for r in results] == [(urls[0], True), (urls[1], True), (urls[2], False)]
    assert ("GET", urls[1]) in seen and results[2].status == 404


def test_network_errors_count_as_broken() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    results = check_links(
        ["https://example.invalid/x"], client=httpx.Client(transport=httpx.MockTransport(handler)), pause=0
    )
    assert not results[0].ok and results[0].error == "ConnectError"
