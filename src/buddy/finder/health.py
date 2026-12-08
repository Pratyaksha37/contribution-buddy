"""FR-04: project health: days since the last merged PR and median time to a maintainer's first reply.

Each number links to the PRs or issues it came from.
"""

from __future__ import annotations

import datetime as dt
import statistics

from buddy.finder.models import Evidence, Health, parse_time
from buddy.github import GitHub, IssueRef, RepoRef

MAINTAINER_ROLES = {"OWNER", "MEMBER", "COLLABORATOR"}


def project_health(gh: GitHub, repo: RepoRef, now: dt.datetime | None = None, sample: int = 10) -> Health:
    now = now or dt.datetime.now(dt.UTC)
    days_since_merge: float | None = None
    last_merged: Evidence | None = None
    pulls = gh.get_json(
        f"/repos/{repo.full_name}/pulls", {"state": "closed", "sort": "updated", "direction": "desc", "per_page": 30}
    )
    merged = [(parse_time(p.get("merged_at")), p) for p in pulls if p.get("merged_at")]
    if merged:
        when, pr = max(merged, key=lambda x: x[0] or now)
        if when is not None:
            days_since_merge = round((now - when).total_seconds() / 86400, 1)
            last_merged = Evidence(f"Last merged PR #{pr['number']}, {days_since_merge:g} day(s) ago.", pr["html_url"])
    issues = gh.get_json(
        f"/repos/{repo.full_name}/issues", {"state": "all", "sort": "created", "direction": "desc", "per_page": 30}
    )
    from_outsiders = [
        i for i in issues if "pull_request" not in i and i.get("author_association") not in MAINTAINER_ROLES
    ]
    hours: list[float] = []
    samples: list[Evidence] = []
    unanswered: list[Evidence] = []
    for issue in from_outsiders[:sample]:
        opened = parse_time(issue.get("created_at"))
        if opened is None:
            continue
        reply = None
        if issue.get("comments"):
            for c in gh.issue_comments(IssueRef(repo, int(issue["number"])), max_items=30):
                if c.get("author_association") in MAINTAINER_ROLES:
                    reply = parse_time(c.get("created_at"))
                    break
        if reply is not None:
            h = round((reply - opened).total_seconds() / 3600, 1)
            hours.append(h)
            samples.append(
                Evidence(f"Issue #{issue['number']}: first maintainer reply after {h:g} hour(s).", issue["html_url"])
            )
        elif (now - opened).days >= 3:
            unanswered.append(Evidence(f"Issue #{issue['number']}: no maintainer reply yet.", issue["html_url"]))
    median = round(statistics.median(hours), 1) if hours else None
    return Health(repo, days_since_merge, last_merged, median, samples, unanswered)


def describe(h: Health) -> list[str]:
    lines = []
    if h.last_merged:
        lines.append(f"{h.last_merged.text} ({h.last_merged.url})")
    else:
        lines.append("No merged PRs found recently.")
    if h.median_reply_hours is not None:
        lines.append(
            f"Maintainers first reply to new issues in about {h.median_reply_hours:g} hour(s) (median of {len(h.reply_samples)}):"
        )
        lines += [f"  - {e.text} {e.url}" for e in h.reply_samples]
    else:
        lines.append("Not enough recent issues to measure how fast maintainers reply.")
    if h.unanswered:
        lines.append(f"{len(h.unanswered)} recent issue(s) have no maintainer reply:")
        lines += [f"  - {e.url}" for e in h.unanswered[:3]]
    return lines
