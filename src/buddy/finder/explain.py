"""FR-06: explain an issue in plain words and point to related files, without writing a fix.

Every file named must exist in the repository; any code patch the model writes is removed.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from buddy.github import GitHub, IssueRef
from buddy.models import Brain, BrainError
from buddy.text import parse_json_object, trim, wrap_untrusted

_STOP = set(
    "a an the and or of to in on for with is are be this that it as at by from when if not no can should would "
    "we i you they there their have has had was were will do does did but so into out up down more less use used "
    "using get got make new add fix bug issue error please thanks thank also just like need want see seems work "
    "working file files code".split()
)
_SKIP_PATH = re.compile(
    r"(^|/)(node_modules|vendor|dist|build|\.git|__pycache__|site-packages)/|\.(png|jpg|jpeg|gif|svg|ico|lock|min\.js|map|woff2?|ttf|pdf|zip)$"
)
_CODE_LINE = re.compile(
    r"^\s*([+-](\S|\s{2,})(?![-+]*$)|@@ |diff --git )"  # diff lines; a "- bullet" has one space
    r"|^\s*(def|class|function|import|from \S+ import|return|const|let|var|public|private|fn)\b.*[(:={;]"
    r"|^\s*[\w.]+\s*\(.*\)\s*;?\s*$"  # a bare call like foo(bar)
    r"|^\s*[\w.\[\]]+\s*=\s*\S.*$"  # an assignment
)


@dataclass
class FileHint:
    path: str
    why: str


@dataclass
class IssueExplanation:
    issue_url: str
    title: str
    summary: str
    concepts: list[str] = field(default_factory=list)
    files: list[FileHint] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}", text)
    out = []
    for w in words:
        for part in re.split(r"_|(?<=[a-z])(?=[A-Z])", w):
            p = part.lower()
            if len(p) >= 3 and p not in _STOP:
                out.append(p)
    return out


def candidate_files(text: str, tree: list[str], limit: int = 12) -> list[str]:
    """Files named in the issue first, then files whose path shares the most words with it."""
    paths = [p for p in tree if not _SKIP_PATH.search(p)]
    by_name: dict[str, list[str]] = {}
    for p in paths:
        by_name.setdefault(p.rsplit("/", 1)[-1].lower(), []).append(p)
    mentioned: list[str] = []
    for m in re.findall(r"[\w./-]+\.\w{1,5}", text):
        m = m.strip("./")
        if m in paths and m not in mentioned:
            mentioned.append(m)
        elif m.lower() in by_name:
            mentioned += [p for p in by_name[m.lower()] if p not in mentioned]
    words = Counter(_tokens(text))
    scored = []
    for p in paths:
        if p in mentioned:
            continue
        parts = set(_tokens(p.replace("/", " ").replace(".", " ").replace("-", " ")))
        score = sum(math.log(1 + words[w]) for w in parts if w in words)
        if score > 0:
            depth_penalty = 0.01 * p.count("/")
            test_penalty = 0.2 if re.search(r"(^|/)tests?/|test_", p) else 0.0
            scored.append((score - depth_penalty - test_penalty, p))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return (mentioned + [p for _, p in scored])[:limit]


def strip_code(text: str) -> tuple[str, bool]:
    """Remove code blocks and diff-like or code-like lines. Returns (text, whether anything was removed)."""
    removed = False
    if "```" in text or "~~~" in text:
        text = re.sub(r"(```|~~~).*?(\1|$)", "", text, flags=re.DOTALL)
        removed = True
    kept = []
    for line in text.splitlines():
        if _CODE_LINE.match(line):
            removed = True
            continue
        kept.append(line)
    return "\n".join(kept).strip(), removed


def has_code_patch(text: str) -> bool:
    return strip_code(text)[1]


EXPLAIN_INSTRUCTION = (
    "You are a mentor for someone making their first open-source contribution. Explain the issue in plain, "
    "friendly words. Do NOT write the fix: no code, no code blocks, no diffs, no patches. You may name "
    "functions or files in plain text. Only mention files from the candidate list you are given. "
    'Answer only with JSON: {"summary": "<3-5 plain sentences: what is wrong and what a fix needs to achieve>", '
    '"concepts": ["<an idea to learn first, with one plain sentence>"], '
    '"files": [{"path": "<a path from the candidate list>", "why": "<why to look there>"}], '
    '"steps": ["<a plain step to take, not code>"]}'
)


def explain_issue(gh: GitHub, ref: IssueRef, brain: Brain | None) -> IssueExplanation:
    issue: dict[str, Any] = gh.issue(ref)
    repo: dict[str, Any] = gh.repo(ref.repo)
    tree = gh.tree(ref.repo, repo.get("default_branch", "main"))
    tree_set = set(tree)
    comments = gh.issue_comments(ref, max_items=10) if issue.get("comments") else []
    text = f"{issue.get('title', '')}\n\n{issue.get('body') or ''}\n\n" + "\n\n".join(
        c.get("body") or "" for c in comments
    )
    candidates = candidate_files(text, tree)
    exp = IssueExplanation(ref.url, issue.get("title", ""), "")
    if brain is None:
        exp.summary = "No model is set up, so here are the files that look related to this issue."
        exp.files = [FileHint(p, "Its path shares words with the issue.") for p in candidates[:8]]
        return exp
    prompt = (
        f"Repository: {ref.repo.full_name}\n"
        f"Candidate files:\n" + "\n".join(f"- {p}" for p in candidates) + "\n\n"
        "The issue and its first comments:\n" + wrap_untrusted(f"issue {ref.url}", trim(text, 8000))
    )
    data: dict[str, Any] = {}
    for attempt in range(2):
        try:
            data = parse_json_object(brain.ask("issue_explainer", EXPLAIN_INSTRUCTION, prompt))
        except (BrainError, ValueError):
            data = {}
        all_text = " ".join(
            [str(data.get("summary", "")), *map(str, data.get("concepts") or []), *map(str, data.get("steps") or [])]
        )
        if not has_code_patch(all_text):
            break
        if attempt == 0:
            prompt += "\n\nYour last answer contained code. Answer again with plain words only, no code at all."
    summary, cut = strip_code(str(data.get("summary") or ""))
    exp.summary = summary or "The model did not explain this issue."
    exp.concepts = [c for c in (strip_code(str(x))[0] for x in data.get("concepts") or []) if c]
    exp.steps = [s for s in (strip_code(str(x))[0] for x in data.get("steps") or []) if s]
    if cut or any(has_code_patch(str(x)) for x in [*(data.get("concepts") or []), *(data.get("steps") or [])]):
        exp.notes.append("Code the model wrote was removed: the buddy explains, you write the fix.")
    dropped = []
    for f in data.get("files") or []:
        path = str(f.get("path", "")).strip().lstrip("./") if isinstance(f, dict) else str(f)
        why = strip_code(str(f.get("why", "")))[0] if isinstance(f, dict) else ""
        if path in tree_set:
            exp.files.append(FileHint(path, why or "Related to the issue."))
        elif path:
            dropped.append(path)
    if dropped:
        exp.notes.append(f"Removed {len(dropped)} file(s) the model named that are not in the repository.")
    if not exp.files:
        exp.files = [FileHint(p, "Its path shares words with the issue.") for p in candidates[:5]]
    return exp


def render(exp: IssueExplanation, repo_url: str) -> str:
    out = [f"{exp.title}  ({exp.issue_url})", "", exp.summary, ""]
    if exp.concepts:
        out += ["Ideas to understand first:", *(f"  - {c}" for c in exp.concepts), ""]
    if exp.files:
        out += [
            "Files to look at:",
            *(f"  - {f.path}: {f.why}  ({repo_url}/blob/HEAD/{f.path})" for f in exp.files),
            "",
        ]
    if exp.steps:
        out += ["Steps:", *(f"  {i}. {s}" for i, s in enumerate(exp.steps, 1)), ""]
    out += [f"({n})" for n in exp.notes]
    return "\n".join(out).rstrip() + "\n"
