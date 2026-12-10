"""FR-03: issues with an assignee, a linked open PR, or a recent claim comment are marked taken."""

from __future__ import annotations

import datetime as dt

from buddy.finder.models import Issue
from buddy.finder.taken import check_taken, is_claim
from buddy.github import RepoRef
from tests.fakegh import fake_github, recorded_github

NOW = dt.datetime(2026, 12, 8, tzinfo=dt.UTC)


def _issue(n: int, assignees: list[str] | None = None, comments: int = 0) -> Issue:
    return Issue(
        RepoRef("o", "r"), n, "t", f"https://github.com/o/r/issues/{n}", [], NOW, NOW, comments, assignees or []
    )


ROUTES = {
    "/repos/o/r/issues/1/timeline": [],
    "/repos/o/r/issues/2/timeline": [
        {
            "event": "cross-referenced",
            "source": {"issue": {"html_url": "https://github.com/o/r/pull/50", "state": "open", "pull_request": {}}},
        }
    ],
    "/repos/o/r/issues/3/timeline": [],
    "/repos/o/r/issues/3/comments": [
        {
            "html_url": "https://github.com/o/r/issues/3#c1",
            "user": {"login": "sam"},
            "created_at": "2026-12-05T00:00:00Z",
            "body": "Hi! Can I work on this one?",
        }
    ],
    "/repos/o/r/issues/4/timeline": [
        {
            "event": "cross-referenced",
            "source": {"issue": {"html_url": "https://github.com/o/r/pull/51", "state": "closed", "pull_request": {}}},
        }
    ],
    "/repos/o/r/issues/4/comments": [
        {
            "html_url": "https://github.com/o/r/issues/4#c2",
            "user": {"login": "old"},
            "created_at": "2026-09-01T00:00:00Z",
            "body": "I'll take this",
        }
    ],
    "/repos/o/r/issues/5/timeline": [
        {
            "event": "cross-referenced",
            "source": {"issue": {"html_url": "https://github.com/o/r/issues/77", "state": "open"}},
        }
    ],
    "/repos/o/r/issues/5/comments": [
        {
            "html_url": "https://github.com/o/r/issues/5#c3",
            "user": {"login": "x"},
            "created_at": "2026-12-07T00:00:00Z",
            "body": "This also happens on Windows.",
        }
    ],
}


def test_known_taken_issues_are_all_marked() -> None:
    gh = fake_github(ROUTES)
    taken = {
        1: check_taken(gh, _issue(1, assignees=["kim"]), NOW),
        2: check_taken(gh, _issue(2), NOW),
        3: check_taken(gh, _issue(3, comments=1), NOW),
    }
    assert all(s.taken for s in taken.values())
    assert "Assigned to kim" in taken[1].reasons[0].text
    assert taken[2].reasons[0].url == "https://github.com/o/r/pull/50"
    assert taken[3].reasons[0].url == "https://github.com/o/r/issues/3#c1" and "sam" in taken[3].reasons[0].text


def test_free_issues_are_not_marked() -> None:
    gh = fake_github(ROUTES)
    assert not check_taken(gh, _issue(4, comments=1), NOW).taken  # closed PR, claim older than 30 days
    assert not check_taken(gh, _issue(5, comments=1), NOW).taken  # linked issue (not PR), ordinary comment


def test_recorded_live_taken_issues() -> None:
    gh, recorded = recorded_github("finder_live")
    now = dt.datetime.fromisoformat(recorded)
    issue = Issue(
        RepoRef("mateopinto56-go", "agent-ops-toolkit"),
        8,
        "t",
        "https://github.com/mateopinto56-go/agent-ops-toolkit/issues/8",
        [],
        now,
        now,
        1,
        [],
    )
    status = check_taken(gh, issue, now)
    assert status.taken and any("/pull/11" in r.url for r in status.reasons)


def test_claim_phrases() -> None:
    for text in [
        "I'd like to work on this",
        "can i take this?",
        "Please assign this to me",
        "I'm working on it",
        "I will work on this",
    ]:
        assert is_claim(text), text
    for text in ["This is still broken", "Can I ask a question?", "I'll check the logs later today"]:
        assert not is_claim(text), text


def test_claims_missed_in_the_live_hand_check() -> None:
    # Real comments on issues the buddy wrongly showed as free on 2026-12-09.
    for text in [
        "> Would it be OK if I start with **1** Sure, you can creat a PR and make the corrections.",
        "I would add the validator to the existing Config validation path while preserving the semantics.",
        "@lyn1dev thank you for AGENTS.md (#299). Would you like this one? It's docs only.",
        "@lyn1dev checking in on the exit-code table I offered you on 27 November.",
        "Thanks for merging #555! To make sure I start in the right place: should the test go here?",
    ]:
        assert is_claim(text), text
    for text in [
        "Would it be possible to add a flag?",
        "I would expect this to return 0.",
        "You can reproduce it with a PR build.",
    ]:
        assert not is_claim(text), text


def test_closed_issues_and_claimed_labels_are_taken() -> None:
    routes = {
        **ROUTES,
        "/repos/o/r/issues/4": {"state": "closed", "assignees": [], "labels": []},
        "/repos/o/r/issues/5": {"state": "open", "assignees": [], "labels": [{"name": "stage/020-claimed"}]},
    }
    gh = fake_github(routes)
    closed = check_taken(gh, _issue(4, comments=1), NOW)
    assert closed.taken and closed.reasons[0].text == "It has been closed."
    labelled = check_taken(gh, _issue(5, comments=1), NOW)
    assert labelled.taken and "stage/020-claimed" in labelled.reasons[0].text
