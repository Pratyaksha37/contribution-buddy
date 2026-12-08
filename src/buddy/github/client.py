"""Read-only GitHub REST client with an on-disk cache, conditional requests and rate-limit waits.

The client only ever sends GET requests: the buddy never writes to GitHub.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from buddy.store import Store

_REPO_RE = re.compile(r"(?:https?://github\.com/|git@github\.com:)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")
_ISSUE_RE = re.compile(r"https?://github\.com/([\w.-]+)/([\w.-]+)/(issues|pull)/(\d+)")


class GitHubError(RuntimeError):
    pass


class BadLinkError(ValueError):
    """The text is not a GitHub repository, issue or PR link."""


@dataclass(frozen=True)
class RepoRef:
    owner: str
    name: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def url(self) -> str:
        return f"https://github.com/{self.full_name}"


@dataclass(frozen=True)
class IssueRef:
    repo: RepoRef
    number: int
    is_pull: bool = False

    @property
    def url(self) -> str:
        kind = "pull" if self.is_pull else "issues"
        return f"{self.repo.url}/{kind}/{self.number}"


def parse_repo(text: str) -> RepoRef:
    m = _REPO_RE.search(text.strip())
    if not m:
        raise BadLinkError(f"not a GitHub repository: {text!r}")
    return RepoRef(m.group(1), m.group(2))


def parse_issue_url(text: str) -> IssueRef:
    m = _ISSUE_RE.search(text.strip())
    if not m:
        raise BadLinkError(f"not a GitHub issue or PR link: {text!r}")
    return IssueRef(RepoRef(m.group(1), m.group(2)), int(m.group(4)), m.group(3) == "pull")


class GitHub:
    """Small GitHub REST client. Every response is cached; repeated calls send If-None-Match."""

    def __init__(
        self,
        store: Store,
        token: str | None = None,
        base_url: str = "https://api.github.com",
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        notify: Callable[[str], None] | None = None,
        fresh_seconds: float = 600,
        max_wait: float = 900,
    ) -> None:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "contribution-buddy",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx.Client(
            base_url=base_url, headers=headers, transport=transport, timeout=30, follow_redirects=True
        )
        self._store = store
        self._sleep = sleep
        self._notify = notify or (lambda _msg: None)
        self._fresh = fresh_seconds
        self._max_wait = max_wait
        self.requests_made = 0

    def close(self) -> None:
        self._http.close()

    # core ------------------------------------------------------------------
    def _request(self, path: str, params: dict[str, Any] | None, accept: str | None) -> tuple[str, str]:
        key = path + ("?" + urlencode(sorted((params or {}).items())) if params else "")
        if accept:
            key += f"#accept={accept}"
        cached = self._store.cache_get("github", key, max_age=self._fresh)
        if cached is not None:
            return key, cached[0]
        stale = self._store.cache_get_any_age("github", key)
        headers: dict[str, str] = {}
        if accept:
            headers["Accept"] = accept
        if stale and stale[1]:
            headers["If-None-Match"] = stale[1]
        for attempt in range(4):
            self.requests_made += 1
            resp = self._http.get(path, params=params, headers=headers)
            if resp.status_code == 304 and stale:
                self._store.cache_touch("github", key)
                return key, stale[0]
            if resp.status_code in (403, 429) and self._is_rate_limited(resp):
                wait = self._wait_seconds(resp, attempt)
                if wait > self._max_wait:
                    raise GitHubError(
                        f"GitHub rate limit reached; it resets in about {int(wait // 60)} minutes. "
                        "Set GITHUB_TOKEN for a higher limit."
                    )
                self._notify(f"GitHub rate limit reached, waiting {int(wait)} seconds before retrying.")
                self._sleep(wait)
                continue
            if resp.status_code >= 500 and attempt < 3:
                self._sleep(2**attempt)
                continue
            if resp.status_code == 404:
                raise GitHubError(f"not found on GitHub: {path}")
            if resp.status_code >= 400:
                raise GitHubError(f"GitHub answered {resp.status_code} for {path}")
            self._store.cache_put("github", key, resp.text, resp.headers.get("ETag"))
            return key, resp.text
        raise GitHubError(f"GitHub kept failing for {path}")

    @staticmethod
    def _is_rate_limited(resp: httpx.Response) -> bool:
        if resp.status_code == 429:
            return True
        if resp.headers.get("x-ratelimit-remaining") == "0":
            return True
        return "rate limit" in resp.text.lower()

    @staticmethod
    def _wait_seconds(resp: httpx.Response, attempt: int) -> float:
        if "retry-after" in resp.headers:
            try:
                return float(resp.headers["retry-after"])
            except ValueError:
                pass
        reset = resp.headers.get("x-ratelimit-reset")
        if reset:
            try:
                return max(1.0, float(reset) - time.time() + 1)
            except ValueError:
                pass
        return float(60 * (attempt + 1))

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        _, text = self._request(path, params, None)
        return json.loads(text)

    def get_text(self, path: str, params: dict[str, Any] | None = None, accept: str | None = None) -> str:
        _, text = self._request(path, params, accept)
        return str(text)

    def paginate(self, path: str, params: dict[str, Any] | None = None, max_items: int = 100) -> list[Any]:
        items: list[Any] = []
        page = 1
        while len(items) < max_items:
            p = dict(params or {})
            p.update({"per_page": min(100, max_items), "page": page})
            data = self.get_json(path, p)
            batch = data.get("items", []) if isinstance(data, dict) else data
            if not batch:
                break
            items.extend(batch)
            if len(batch) < p["per_page"]:
                break
            page += 1
        return items[:max_items]

    # helpers ---------------------------------------------------------------
    def repo(self, ref: RepoRef) -> dict[str, Any]:
        return dict(self.get_json(f"/repos/{ref.full_name}"))

    def issue(self, ref: IssueRef) -> dict[str, Any]:
        return dict(self.get_json(f"/repos/{ref.repo.full_name}/issues/{ref.number}"))

    def issue_comments(self, ref: IssueRef, max_items: int = 100) -> list[dict[str, Any]]:
        return self.paginate(f"/repos/{ref.repo.full_name}/issues/{ref.number}/comments", max_items=max_items)

    def timeline(self, ref: IssueRef, max_items: int = 100) -> list[dict[str, Any]]:
        return self.paginate(f"/repos/{ref.repo.full_name}/issues/{ref.number}/timeline", max_items=max_items)

    def tree(self, ref: RepoRef, branch: str) -> list[str]:
        data = self.get_json(f"/repos/{ref.full_name}/git/trees/{branch}", {"recursive": "1"})
        return [str(t["path"]) for t in data.get("tree", []) if t.get("type") == "blob"]
