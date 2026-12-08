"""The Issue Finder workflow: search, check taken, measure health, rank."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field

from buddy.finder.health import project_health
from buddy.finder.models import Health, TakenStatus
from buddy.finder.profile import Profile
from buddy.finder.rank import Ranked, rank
from buddy.finder.search import repo_count, search_issues
from buddy.finder.taken import check_taken
from buddy.github import GitHub, GitHubError


@dataclass
class FindResult:
    ranked: list[Ranked]
    taken: list[Ranked] = field(default_factory=list)
    repos: int = 0
    notes: list[str] = field(default_factory=list)


def find_issues(
    gh: GitHub,
    profile: Profile,
    now: dt.datetime | None = None,
    top: int = 10,
    max_check: int = 25,
    health_sample: int = 10,
    progress: Callable[[str], None] | None = None,
) -> FindResult:
    say = progress or (lambda _m: None)
    now = now or dt.datetime.now(dt.UTC)
    say("Searching for open issues ...")
    issues = search_issues(gh, profile)[:max_check]
    health: dict[str, Health] = {}
    taken: dict[str, TakenStatus] = {}
    notes: list[str] = []
    for repo in dict.fromkeys(i.repo for i in issues):
        say(f"Checking how active {repo.full_name} is ...")
        try:
            health[repo.full_name] = project_health(gh, repo, now, sample=health_sample)
        except GitHubError as exc:
            notes.append(f"Could not measure {repo.full_name}: {exc}")
    for issue in issues:
        try:
            taken[issue.url] = check_taken(gh, issue, now)
        except GitHubError as exc:
            notes.append(f"Could not check whether {issue.url} is taken: {exc}")
    everything = rank(issues, profile, health, taken, now, include_taken=True)
    free = [r for r in everything if not (r.taken and r.taken.taken)]
    busy = [r for r in everything if r.taken and r.taken.taken]
    n_repos = repo_count([r.issue for r in free[:top]])
    if issues and n_repos < 3:
        notes.append(f"Only {n_repos} project(s) had free matching issues; add languages or interests to see more.")
    return FindResult(free[:top], busy, n_repos, notes)
