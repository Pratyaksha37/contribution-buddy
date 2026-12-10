"""FR-03: an issue is taken when it has an assignee, a linked open PR, or a recent "I'll take this" comment."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from buddy.finder.models import Evidence, Issue, TakenStatus, parse_time
from buddy.github import GitHub, GitHubError

CLAIM_DAYS = 30
_CLAIM = re.compile(
    r"\b(i'?ll (take|work on|pick|handle|grab)|i will (take|work on|pick)|i'?d like to (work|take|try|tackle|pick)|"
    r"i want to (work|take|try|tackle)|can i (work|take|try|tackle|pick)|could i (work|take|try|tackle)|"
    r"may i (work|take|try)|(please )?assign (this |it )?(issue )?to me|i'?m working on (this|it)|"
    r"i am working on (this|it)|working on this|i'?ve started (on )?(this|working)|let me (take|work on|try)|"
    # Asking to start, or saying how they will do it
    r"(would|is) it (be )?ok(ay)? if i (start|take|work|pick|try)|i would (add|fix|implement|change|update|refactor)|"
    r"i'?m (going to|gonna) (work|fix|take|add|implement)|i can (take|work on|pick|fix) (this|it)|i (start|started) |"
    # A maintainer giving it to someone
    r"would you like (this|to take|to work on)|offered (it |this )?(to )?you|it'?s (all )?yours|"
    r"assigned (it |this )?to you|(sure|yes),? (you can|go ahead)|you can (create|open|make|send) a pr)\b",
    re.IGNORECASE,
)
_CLAIMED_LABEL = re.compile(r"(claimed|assigned|in[ -_]?progress|\bwip\b|taken|reserved|being worked)", re.IGNORECASE)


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
    assignees, labels = issue.assignees, issue.labels
    try:  # search results can be minutes old: read the issue as it is now
        current = gh.issue(issue.ref)
    except GitHubError:
        current = {}
    if current.get("state") == "closed":
        reasons.append(Evidence("It has been closed.", issue.url))
    if current:
        assignees = [a.get("login", "") for a in current.get("assignees") or []]
        labels = [lb.get("name", "") for lb in current.get("labels") or []]
    if assignees:
        reasons.append(Evidence(f"Assigned to {', '.join(assignees)}.", issue.url))
    claimed = [lb for lb in labels if _CLAIMED_LABEL.search(lb)]
    if claimed:
        reasons.append(Evidence(f"Labelled as claimed: {', '.join(claimed)}.", issue.url))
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
