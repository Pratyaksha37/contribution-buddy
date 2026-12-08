"""FR-03: an issue is taken when it has an assignee, a linked open PR, or a recent "I'll take this" comment."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from buddy.finder.models import Evidence, Issue, TakenStatus, parse_time
from buddy.github import GitHub

CLAIM_DAYS = 30
_CLAIM = re.compile(
    r"\b(i'?ll (take|work on|pick|handle|grab)|i will (take|work on|pick)|i'?d like to (work|take|try|tackle|pick)|"
    r"i want to (work|take|try|tackle)|can i (work|take|try|tackle|pick)|could i (work|take|try|tackle)|"
    r"may i (work|take|try)|(please )?assign (this |it )?(issue )?to me|i'?m working on (this|it)|"
    r"i am working on (this|it)|working on this|i'?ve started (on )?(this|working)|let me (take|work on|try))\b",
    re.IGNORECASE,
)


def is_claim(text: str) -> bool:
    return bool(_CLAIM.search(text or ""))


def _linked_open_prs(timeline: list[dict[str, Any]]) -> list[Evidence]:
    found = []
    for event in timeline:
        if event.get("event") not in ("cross-referenced", "connected"):
            continue
        source = (event.get("source") or {}).get("issue") or {}
        if "pull_request" in source and source.get("state") == "open":
            url = source.get("html_url", "")
            found.append(Evidence(f"An open pull request links to it: {url}", url))
    return found


def check_taken(gh: GitHub, issue: Issue, now: dt.datetime | None = None) -> TakenStatus:
    now = now or dt.datetime.now(dt.UTC)
    reasons: list[Evidence] = []
    if issue.assignees:
        reasons.append(Evidence(f"Assigned to {', '.join(issue.assignees)}.", issue.url))
    reasons += _linked_open_prs(gh.timeline(issue.ref))
    if issue.comments:
        for c in gh.issue_comments(issue.ref, max_items=100):
            created = parse_time(c.get("created_at"))
            if created is None or (now - created).days > CLAIM_DAYS:
                continue
            if is_claim(c.get("body") or ""):
                who = (c.get("user") or {}).get("login", "someone")
                days = (now - created).days
                reasons.append(Evidence(f"{who} asked to work on it {days} day(s) ago.", c.get("html_url", issue.url)))
    return TakenStatus(bool(reasons), reasons)
