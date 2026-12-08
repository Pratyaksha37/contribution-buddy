"""FR-02: search open issues by label and language."""

from __future__ import annotations

from buddy.finder.models import Issue
from buddy.finder.profile import Profile
from buddy.github import GitHub

DEFAULT_LABELS = ("good first issue", "help wanted")


def build_query(label: str, language: str | None) -> str:
    q = f'is:issue is:open archived:false label:"{label}"'
    if language:
        lang = language.lower().replace(" ", "-")
        q += f' language:"{lang}"'
    return q


def search_issues(
    gh: GitHub,
    profile: Profile,
    labels: tuple[str, ...] = DEFAULT_LABELS,
    per_query: int = 30,
    per_repo: int = 3,
    limit: int = 40,
) -> list[Issue]:
    """Issues from several repositories: at most ``per_repo`` from any one, newest activity first."""
    languages: list[str | None] = list(profile.languages) or [None]
    found: dict[str, Issue] = {}
    for language in languages:
        for label in labels:
            q = build_query(label, language)
            data = gh.get_json("/search/issues", {"q": q, "sort": "updated", "order": "desc", "per_page": per_query})
            for item in data.get("items", []):
                if "pull_request" in item:
                    continue
                issue = Issue.from_api(item, language=language, query=q)
                found.setdefault(issue.url, issue)
    ordered = sorted(found.values(), key=lambda i: (-i.updated_at.timestamp(), i.url))
    by_repo: dict[str, list[Issue]] = {}
    for issue in ordered:
        by_repo.setdefault(issue.repo.full_name, []).append(issue)
    # Take projects in turn (newest first within each), so that when only the first few issues
    # can be checked, they still come from as many projects as possible.
    picked: list[Issue] = []
    for round_ in range(per_repo):
        for group in by_repo.values():
            if round_ < len(group):
                picked.append(group[round_])
    return picked[:limit]


def repo_count(issues: list[Issue]) -> int:
    return len({i.repo.full_name for i in issues})
