"""FR-15: explain each review comment on a PR and suggest what to change. Each explanation links to its comment."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from buddy.github import GitHub, IssueRef
from buddy.models import Brain, BrainError
from buddy.text import parse_json_object, trim, wrap_untrusted

# Bots and coverage or deploy services post status reports, not review requests.
_BOT_LOGIN = re.compile(
    r"(\[bot\]$|[-_]bot$|^(codecov|coveralls|sonarcloud|netlify|vercel|dependabot|renovate|github-actions|"
    r"pre-commit-ci|codeclimate|deepsource|mergify|stale)([-_]\w+)?$)",
    re.IGNORECASE,
)


def _is_bot(user: dict[str, Any] | None) -> bool:
    user = user or {}
    return user.get("type") == "Bot" or bool(_BOT_LOGIN.search(user.get("login", "")))


@dataclass
class ReviewComment:
    url: str
    author: str
    body: str
    path: str | None = None
    line: int | None = None
    diff_hunk: str = ""
    kind: str = "comment"  # inline | review | comment


@dataclass
class CommentHelp:
    comment: ReviewComment
    meaning: str
    suggestion: str
    by_model: bool


def fetch_review_comments(gh: GitHub, pr: IssueRef) -> list[ReviewComment]:
    repo = pr.repo.full_name
    data: dict[str, Any] = gh.get_json(f"/repos/{repo}/pulls/{pr.number}")
    author = (data.get("user") or {}).get("login", "")
    comments: list[ReviewComment] = []
    for c in gh.paginate(f"/repos/{repo}/pulls/{pr.number}/comments", max_items=200):
        if _is_bot(c.get("user")):
            continue
        comments.append(
            ReviewComment(
                c["html_url"],
                c["user"]["login"],
                c.get("body") or "",
                c.get("path"),
                c.get("line") or c.get("original_line"),
                c.get("diff_hunk") or "",
                "inline",
            )
        )
    for r in gh.paginate(f"/repos/{repo}/pulls/{pr.number}/reviews", max_items=100):
        if (r.get("body") or "").strip() and not _is_bot(r.get("user")):
            comments.append(ReviewComment(r["html_url"], r["user"]["login"], r["body"], kind="review"))
    for c in gh.paginate(f"/repos/{repo}/issues/{pr.number}/comments", max_items=200):
        if not _is_bot(c.get("user")):
            comments.append(ReviewComment(c["html_url"], c["user"]["login"], c.get("body") or "", kind="comment"))
    return [c for c in comments if c.author != author and c.body.strip()]


REVIEW_INSTRUCTION = (
    "You help a beginner understand a code review comment on their pull request. Explain what the "
    "reviewer is asking in plain words, then suggest what to change. Be kind and concrete. Do not write "
    "full code; small inline names are fine. "
    'Answer only with JSON: {"meaning": "<1-2 plain sentences>", "suggestion": "<what to change, 1-3 sentences>"}.'
)


def explain_comments(comments: list[ReviewComment], brain: Brain | None) -> list[CommentHelp]:
    helps = []
    for c in comments:
        if brain is None:
            helps.append(
                CommentHelp(
                    c, "No model is set up, so this comment is not explained.", "Read the comment at the link.", False
                )
            )
            continue
        where = f"File: {c.path}, line {c.line}\n" if c.path else ""
        prompt = (
            f"{where}Reviewer: {c.author}\n"
            + (f"Code it refers to:\n{wrap_untrusted('diff hunk', trim(c.diff_hunk, 2000))}\n" if c.diff_hunk else "")
            + f"Comment:\n{wrap_untrusted('review comment', trim(c.body, 3000))}"
        )
        try:
            data = parse_json_object(brain.ask("review_explainer", REVIEW_INSTRUCTION, prompt))
            helps.append(
                CommentHelp(c, str(data.get("meaning", "")).strip(), str(data.get("suggestion", "")).strip(), True)
            )
        except (BrainError, ValueError):
            helps.append(
                CommentHelp(c, "The model could not explain this comment.", "Read the comment at the link.", False)
            )
    return helps


def render(helps: list[CommentHelp]) -> str:
    if not helps:
        return "No review comments from other people yet."
    out = []
    for i, h in enumerate(helps, start=1):
        where = f" on {h.comment.path}" + (f":{h.comment.line}" if h.comment.line else "") if h.comment.path else ""
        out.append(f"{i}. {h.comment.author}{where}: {h.comment.url}")
        out.append(f"   What it means: {h.meaning}")
        out.append(f"   What to change: {h.suggestion}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"
