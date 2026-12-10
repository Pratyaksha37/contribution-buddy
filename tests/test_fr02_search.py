"""FR-02: open issues are found by label and language, from at least 3 repositories (recorded live data)."""

from __future__ import annotations

from buddy.finder.profile import Profile
from buddy.finder.search import build_query, repo_count, search_issues
from tests.fakegh import fake_github, recorded_github


def test_recorded_live_search_spans_at_least_three_repositories() -> None:
    gh, _ = recorded_github("finder_live")
    issues = search_issues(gh, Profile(["Python"]))
    assert issues and repo_count(issues) >= 3
    assert repo_count(issues[:6]) >= 3  # without a token only the first 6 are checked
    assert all(i.url.startswith("https://github.com/") and "/issues/" in i.url for i in issues)
    labels = {lbl.lower() for i in issues for lbl in i.labels}
    assert "good first issue" in labels or "help wanted" in labels


def test_query_has_label_language_and_open_state() -> None:
    q = build_query("good first issue", "C++")
    assert q == 'is:issue is:open archived:false label:"good first issue" language:"c++"'


def _item(repo: str, n: int, updated: str, pr: bool = False) -> dict:
    item = {
        "number": n,
        "title": f"t{n}",
        "html_url": f"https://github.com/{repo}/issues/{n}",
        "repository_url": f"https://api.github.com/repos/{repo}",
        "labels": [{"name": "good first issue"}],
        "created_at": "2026-12-01T00:00:00Z",
        "updated_at": updated,
        "comments": 0,
        "assignees": [],
    }
    if pr:
        item["pull_request"] = {}
    return item


def test_prs_are_skipped_and_each_repo_is_capped() -> None:
    items = [_item("a/one", n, f"2026-12-0{n}T00:00:00Z") for n in range(1, 6)]
    items += [_item("b/two", 9, "2026-12-07T00:00:00Z", pr=True), _item("c/three", 3, "2026-12-01T00:00:00Z")]
    routes = {"/search/issues": {"items": items}}
    issues = search_issues(fake_github(routes), Profile(["Python"]), labels=("good first issue",), per_repo=2)
    # Projects take turns, so the newest issue of each project comes before a second one from any project.
    assert [i.url.split("github.com/")[1] for i in issues] == ["a/one/issues/5", "c/three/issues/3", "a/one/issues/4"]


def test_one_owner_does_not_fill_the_list_and_stalled_issues_are_skipped() -> None:
    items = [
        _item("solo/one", 1, "2026-12-09T03:00:00Z"),
        _item("solo/two", 2, "2026-12-09T02:00:00Z"),
        _item("solo/three", 3, "2026-12-09T01:00:00Z"),
        _item("other/proj", 4, "2026-12-08T00:00:00Z"),
        _item("third/proj", 5, "2026-12-07T00:00:00Z"),
    ]
    stalled = _item("busy/proj", 6, "2026-12-09T05:00:00Z")
    stalled["labels"].append({"name": "stage/stalled"})
    routes = {"/search/issues": {"items": [*items, stalled]}}
    issues = search_issues(fake_github(routes), Profile(["Python"]), labels=("good first issue",))
    names = [i.repo.full_name for i in issues]
    assert "busy/proj" not in names
    assert names[:3] == ["solo/one", "other/proj", "third/proj"]  # each owner once before any owner twice
