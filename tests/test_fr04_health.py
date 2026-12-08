"""FR-04: project health numbers (days since last merge, median first maintainer reply) link to their sources."""

from __future__ import annotations

import datetime as dt

from buddy.finder.health import project_health
from buddy.github import RepoRef
from tests.fakegh import fake_github, recorded_github

NOW = dt.datetime(2026, 12, 8, 12, tzinfo=dt.UTC)
ROUTES = {
    "/repos/o/r/pulls": [
        {"number": 10, "html_url": "https://github.com/o/r/pull/10", "merged_at": "2026-12-06T12:00:00Z"},
        {"number": 9, "html_url": "https://github.com/o/r/pull/9", "merged_at": None},
        {"number": 8, "html_url": "https://github.com/o/r/pull/8", "merged_at": "2026-11-01T00:00:00Z"},
    ],
    "/repos/o/r/issues": [
        {
            "number": 1,
            "html_url": "https://github.com/o/r/issues/1",
            "created_at": "2026-12-01T00:00:00Z",
            "comments": 2,
            "author_association": "NONE",
        },
        {
            "number": 2,
            "html_url": "https://github.com/o/r/issues/2",
            "created_at": "2026-12-02T00:00:00Z",
            "comments": 1,
            "author_association": "CONTRIBUTOR",
        },
        {
            "number": 3,
            "html_url": "https://github.com/o/r/issues/3",
            "created_at": "2026-12-03T00:00:00Z",
            "comments": 0,
            "author_association": "NONE",
        },
        {
            "number": 4,
            "html_url": "https://github.com/o/r/issues/4",
            "created_at": "2026-12-04T00:00:00Z",
            "comments": 0,
            "author_association": "OWNER",
        },
        {
            "number": 5,
            "html_url": "https://github.com/o/r/pull/5",
            "created_at": "2026-12-04T00:00:00Z",
            "comments": 0,
            "author_association": "NONE",
            "pull_request": {},
        },
    ],
    "/repos/o/r/issues/1/comments": [
        {"created_at": "2026-12-01T01:00:00Z", "author_association": "NONE"},
        {"created_at": "2026-12-01T04:00:00Z", "author_association": "MEMBER"},
    ],
    "/repos/o/r/issues/2/comments": [{"created_at": "2026-12-02T10:00:00Z", "author_association": "OWNER"}],
}


def test_numbers_and_their_links() -> None:
    h = project_health(fake_github(ROUTES), RepoRef("o", "r"), NOW)
    assert h.days_since_merge == 2.0
    assert h.last_merged is not None and h.last_merged.url == "https://github.com/o/r/pull/10"
    assert h.median_reply_hours == 7.0  # 4 h and 10 h
    assert [e.url for e in h.reply_samples] == ["https://github.com/o/r/issues/1", "https://github.com/o/r/issues/2"]
    assert [e.url for e in h.unanswered] == ["https://github.com/o/r/issues/3"]
    assert 0 < h.score <= 1


def test_inactive_project_scores_low() -> None:
    routes = {"/repos/o/r/pulls": [], "/repos/o/r/issues": []}
    h = project_health(fake_github(routes), RepoRef("o", "r"), NOW)
    assert h.days_since_merge is None and h.last_merged is None and h.score <= 0.25


def test_recorded_live_health_has_links() -> None:
    gh, recorded = recorded_github("finder_live")
    h = project_health(gh, RepoRef("neuml", "txtai"), dt.datetime.fromisoformat(recorded), sample=3)
    assert h.last_merged is not None and h.last_merged.url.startswith("https://github.com/neuml/txtai/pull/")
    assert all(e.url.startswith("https://github.com/neuml/txtai/issues/") for e in h.reply_samples)
