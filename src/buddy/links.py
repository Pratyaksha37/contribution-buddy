"""Check that the links the buddy shows really open (PRD: "a test checks that each link opens")."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

_LINK = re.compile(r"https?://[^\s)\]>\"'`]+")


@dataclass(frozen=True)
class LinkResult:
    url: str
    status: int  # HTTP status, or 0 when the request itself failed
    error: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 400


def find_links(text: str) -> list[str]:
    """Every link in the text, once each, in order, without trailing punctuation."""
    links = (m.group(0).rstrip(".,;:!?") for m in _LINK.finditer(text))
    return list(dict.fromkeys(links))


def check_link(client: httpx.Client, url: str) -> LinkResult:
    try:
        resp = client.head(url)
        if resp.status_code in (403, 405, 429):  # some pages refuse HEAD or need a slower retry
            time.sleep(1)
            resp = client.get(url)
        return LinkResult(url, resp.status_code)
    except httpx.HTTPError as exc:
        return LinkResult(url, 0, type(exc).__name__)


def check_links(
    urls: list[str],
    client: httpx.Client | None = None,
    pause: float = 0.3,
    progress: Callable[[str], None] | None = None,
) -> list[LinkResult]:
    """Open each link, one at a time with a short pause, so the site is not flooded."""
    say = progress or (lambda _m: None)
    own = client is None
    client = client or httpx.Client(follow_redirects=True, timeout=20, headers={"User-Agent": "contribution-buddy"})
    results: list[LinkResult] = []
    try:
        for i, url in enumerate(urls):
            if i:
                time.sleep(pause)
            result = check_link(client, url)
            say(f"  [{'ok' if result.ok else result.status or result.error}] {url}")
            results.append(result)
    finally:
        if own:
            client.close()
    return results
