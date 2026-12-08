"""FR-05: issues are ranked by fit, freshness and project health; same inputs give the same order, with reasons."""

from __future__ import annotations

import datetime as dt
import random

from buddy.finder.models import Evidence, Health, Issue, TakenStatus
from buddy.finder.pipeline import find_issues
from buddy.finder.profile import Profile
from buddy.finder.rank import rank
from buddy.github import RepoRef
from tests.fakegh import recorded_github

NOW = dt.datetime(2026, 12, 8, tzinfo=dt.UTC)


def _issue(repo: str, n: int, days_old: int, labels: list[str], lang: str = "Python") -> Issue:
    when = NOW - dt.timedelta(days=days_old)
    owner, name = repo.split("/")
    return Issue(
        RepoRef(owner, name),
        n,
        f"Fix the cli flag {n}",
        f"https://github.com/{repo}/issues/{n}",
        labels,
        when,
        when,
        0,
        [],
        language=lang,
    )


ISSUES = [
    _issue("a/fast", 1, 1, ["good first issue"]),
    _issue("a/fast", 2, 60, ["help wanted"]),
    _issue("b/slow", 3, 2, ["good first issue"]),
    _issue("c/js", 4, 1, ["good first issue"], lang="JavaScript"),
    _issue("a/fast", 5, 1, ["good first issue", "hard"]),
]
HEALTH = {
    "a/fast": Health(
        RepoRef("a", "fast"),
        1.0,
        Evidence("m", "https://github.com/a/fast/pull/1"),
        3.0,
        [Evidence("r", "https://github.com/a/fast/issues/9")],
    ),
    "b/slow": Health(
        RepoRef("b", "slow"),
        200.0,
        Evidence("m", "https://github.com/b/slow/pull/1"),
        None,
        [],
        [Evidence("u", "https://github.com/b/slow/issues/2")],
    ),
}


def test_same_inputs_same_order_with_reasons() -> None:
    profile = Profile(["Python"], "beginner", ["cli"])
    first = rank(ISSUES, profile, HEALTH, {}, NOW)
    for seed in range(5):
        shuffled = ISSUES[:]
        random.Random(seed).shuffle(shuffled)
        again = rank(shuffled, profile, HEALTH, {}, NOW)
        assert [(r.issue.url, r.score) for r in again] == [(r.issue.url, r.score) for r in first]
    assert first[0].issue.number == 1
    assert first[-1].issue.number in (3, 4)  # unknown or slow projects sink
    for r in first:
        assert r.reasons and set(r.parts) == {"fit", "freshness", "health"}
    top = first[0]
    assert "It is in Python, which you know." in top.reasons
    assert any("https://github.com/a/fast/pull/1" in x for x in top.reasons)
    assert any("good first issue" in x for x in top.reasons)


def test_taken_issues_are_left_out() -> None:
    taken = {ISSUES[0].url: TakenStatus(True, [Evidence("Assigned to kim.", ISSUES[0].url)])}
    ranked = rank(ISSUES, Profile(["Python"]), HEALTH, taken, NOW)
    assert ISSUES[0].url not in [r.issue.url for r in ranked]


def test_recorded_live_find_is_repeatable() -> None:
    gh, recorded = recorded_github("finder_live")
    now = dt.datetime.fromisoformat(recorded)
    profile = Profile(["Python"], "beginner", ["cli", "testing"])
    one = find_issues(gh, profile, now=now, max_check=6, health_sample=3)
    two = find_issues(gh, profile, now=now, max_check=6, health_sample=3)
    assert [r.issue.url for r in one.ranked] == [r.issue.url for r in two.ranked]
    assert one.ranked and all(r.reasons for r in one.ranked)
    assert {r.issue.url for r in one.taken} >= {"https://github.com/mateopinto56-go/agent-ops-toolkit/issues/8"}
    assert one.repos >= 3
