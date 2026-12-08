"""Read the user's local change with git: changed files, commits and the diff."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Commit:
    sha: str
    subject: str
    body: str


@dataclass
class Change:
    base: str
    files: list[str] = field(default_factory=list)
    commits: list[Commit] = field(default_factory=list)
    diff: str = ""
    stat: str = ""


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip()[:300]}")
    return res.stdout


def find_base(repo: Path) -> str:
    """The commit the user's work starts from: where it left the main branch, or HEAD."""
    head = _git(repo, "rev-parse", "HEAD").strip()
    for ref in ("upstream/main", "upstream/master", "origin/HEAD", "origin/main", "origin/master", "main", "master"):
        try:
            _git(repo, "rev-parse", "--verify", "-q", ref)
            base = _git(repo, "merge-base", "HEAD", ref).strip()
        except RuntimeError:
            continue
        if base and base != head:
            return base
    return "HEAD"


def read_change(repo: Path, base: str | None = None) -> Change:
    base = base or find_base(repo)
    files = set(filter(None, _git(repo, "diff", "--name-only", base).splitlines()))
    files |= set(filter(None, _git(repo, "ls-files", "--others", "--exclude-standard").splitlines()))
    commits = []
    if base != "HEAD":
        raw = _git(repo, "log", f"{base}..HEAD", "--format=%H%x1f%s%x1f%b%x1e")
        for entry in raw.split("\x1e"):
            parts = entry.strip("\n").split("\x1f")
            if len(parts) == 3 and parts[0]:
                commits.append(Commit(parts[0].strip(), parts[1].strip(), parts[2].strip()))
    return Change(
        base=base,
        files=sorted(files),
        commits=commits,
        diff=_git(repo, "diff", base),
        stat=_git(repo, "diff", "--stat", base),
    )
