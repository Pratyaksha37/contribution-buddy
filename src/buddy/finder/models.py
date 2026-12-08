"""Shared data for the Issue Finder."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from buddy.github import IssueRef, RepoRef


def parse_time(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass
class Issue:
    repo: RepoRef
    number: int
    title: str
    url: str
    labels: list[str]
    created_at: dt.datetime
    updated_at: dt.datetime
    comments: int
    assignees: list[str]
    body: str = ""
    language: str | None = None
    query: str = ""

    @property
    def ref(self) -> IssueRef:
        return IssueRef(self.repo, self.number)

    @classmethod
    def from_api(cls, data: dict[str, Any], language: str | None = None, query: str = "") -> Issue:
        repo_url = data["repository_url"]  # https://api.github.com/repos/{owner}/{name}
        owner, name = repo_url.rstrip("/").split("/")[-2:]
        created = parse_time(data.get("created_at")) or dt.datetime.now(dt.UTC)
        return cls(
            repo=RepoRef(owner, name),
            number=int(data["number"]),
            title=data.get("title", ""),
            url=data["html_url"],
            labels=[lbl["name"] if isinstance(lbl, dict) else str(lbl) for lbl in data.get("labels", [])],
            created_at=created,
            updated_at=parse_time(data.get("updated_at")) or created,
            comments=int(data.get("comments", 0)),
            assignees=[a["login"] for a in data.get("assignees") or []],
            body=data.get("body") or "",
            language=language,
            query=query,
        )


@dataclass
class Evidence:
    text: str
    url: str


@dataclass
class TakenStatus:
    taken: bool
    reasons: list[Evidence] = field(default_factory=list)


@dataclass
class Health:
    repo: RepoRef
    days_since_merge: float | None
    last_merged: Evidence | None
    median_reply_hours: float | None
    reply_samples: list[Evidence] = field(default_factory=list)
    unanswered: list[Evidence] = field(default_factory=list)

    @property
    def score(self) -> float:
        """0 (inactive) to 1 (merges often and replies fast)."""
        merge = 0.0
        if self.days_since_merge is not None:
            merge = 1.0 if self.days_since_merge <= 7 else max(0.0, 1 - (self.days_since_merge - 7) / 83)
        if self.median_reply_hours is None:
            reply = 0.0 if self.unanswered else 0.5
        else:
            reply = 1.0 if self.median_reply_hours <= 24 else max(0.0, 1 - (self.median_reply_hours - 24) / (24 * 29))
        return round(0.5 * merge + 0.5 * reply, 4)
