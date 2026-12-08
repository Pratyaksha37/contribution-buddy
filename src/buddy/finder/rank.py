"""FR-05: rank issues by fit, freshness and project health, with a reason for each part of the score.

The ranking is plain arithmetic: the same inputs always give the same order.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from buddy.finder.models import Health, Issue, TakenStatus
from buddy.finder.profile import Profile

WEIGHTS = {"fit": 0.45, "freshness": 0.2, "health": 0.35}
_EASY = {"good first issue", "good-first-issue", "beginner", "easy", "starter", "first-timers-only", "difficulty: easy"}
_HARD = {"hard", "difficulty: hard", "complex", "expert"}


@dataclass
class Ranked:
    issue: Issue
    score: float
    parts: dict[str, float]
    reasons: list[str] = field(default_factory=list)
    taken: TakenStatus | None = None
    health: Health | None = None


def fit_score(issue: Issue, profile: Profile) -> tuple[float, list[str]]:
    score, reasons = 0.0, []
    langs = {lang.lower() for lang in profile.languages}
    if issue.language and issue.language.lower() in langs:
        score += 0.5
        reasons.append(f"It is in {issue.language}, which you know.")
    labels = {lbl.lower() for lbl in issue.labels}
    if labels & _EASY:
        score += 0.3 if profile.experience == "beginner" else 0.15
        reasons.append("It is labelled as a good first issue.")
    if labels & _HARD and profile.experience == "beginner":
        score -= 0.3
        reasons.append("It is labelled as hard.")
    text = f"{issue.title} {' '.join(issue.labels)} {issue.repo.name}".lower()
    matched = [t for t in profile.interests if t.lower() in text]
    if matched:
        score += min(0.2, 0.1 * len(matched))
        reasons.append(f"It matches your interests: {', '.join(matched)}.")
    return max(0.0, min(1.0, score)), reasons


def freshness_score(issue: Issue, now: dt.datetime) -> tuple[float, str]:
    days = max(0.0, (now - issue.updated_at).total_seconds() / 86400)
    score = 1.0 if days <= 7 else max(0.0, 1 - (days - 7) / 173)
    age = max(0, (now - issue.created_at).days)
    return score, f"Last updated {int(days)} day(s) ago; opened {age} day(s) ago."


def rank(
    issues: list[Issue],
    profile: Profile,
    health: dict[str, Health],
    taken: dict[str, TakenStatus],
    now: dt.datetime,
    include_taken: bool = False,
) -> list[Ranked]:
    out = []
    for issue in issues:
        status = taken.get(issue.url)
        if status and status.taken and not include_taken:
            continue
        fit, reasons = fit_score(issue, profile)
        fresh, fresh_reason = freshness_score(issue, now)
        h = health.get(issue.repo.full_name)
        hs = h.score if h else 0.0
        parts = {"fit": round(fit, 4), "freshness": round(fresh, 4), "health": round(hs, 4)}
        total = round(sum(WEIGHTS[k] * v for k, v in parts.items()), 4)
        reasons = [*reasons, fresh_reason]
        if h is not None:
            if h.last_merged is not None:
                reasons.append(f"The project merged a PR {h.days_since_merge:g} day(s) ago ({h.last_merged.url}).")
            else:
                reasons.append("The project has not merged a PR recently.")
            if h.median_reply_hours is not None:
                links = ", ".join(e.url for e in h.reply_samples[:3])
                reasons.append(
                    f"Maintainers first replied to new issues after a median of {h.median_reply_hours:g} hour(s) "
                    f"(from {len(h.reply_samples)} issue(s): {links})."
                )
            elif h.unanswered:
                reasons.append(f"{len(h.unanswered)} recent issue(s) had no maintainer reply ({h.unanswered[0].url}).")
        else:
            reasons.append("Project health could not be measured.")
        if status is None:
            reasons.append("Could not check whether someone already claimed it; read its comments first.")
        out.append(Ranked(issue, total, parts, reasons, status, h))
    return sorted(out, key=lambda r: (-r.score, r.issue.url))
