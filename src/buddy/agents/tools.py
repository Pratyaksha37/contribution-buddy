"""Tools the ADK agents can call. Each returns plain data and never raises.

Only ``run_setup`` and ``run_project_checks`` execute commands, always inside the sandbox and only after
the person approves. No tool writes to GitHub.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from buddy.app import Context

_ctx: Context | None = None


def _deny(_what: str, _cmds: list[str]) -> bool:
    return False


_approve: Callable[[str, list[str]], bool] = _deny


def configure(ctx: Context, approve: Callable[[str, list[str]], bool]) -> None:
    """Set the shared context and how the person approves commands."""
    global _ctx, _approve
    _ctx, _approve = ctx, approve


def _context() -> Context:
    global _ctx
    if _ctx is None:
        _ctx = Context.from_env(notify=lambda _m: None)
    return _ctx


def _safe(fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return fn()
    except Exception as exc:  # tools report problems to the agent instead of crashing the chat
        return {"error": str(exc)[:500]}


def _project(repo: str) -> Path:
    path = Path(repo).expanduser()
    if path.exists():
        return path.resolve()
    from buddy.setup.helper import clone_repo

    return clone_repo(repo, _context().settings.home / "repos")


# ------------------------------------------------------------------ Issue Finder
def get_profile() -> dict[str, Any]:
    """Return the person's saved skills profile (languages, experience, interests), or say none exists."""
    from buddy.finder import profile as prof

    def run() -> dict[str, Any]:
        p = prof.load(_context().store)
        return {"profile": p.to_dict()} if p else {"profile": None, "hint": "Ask them to run `buddy profile`."}

    return _safe(run)


def find_issues_for_me(top: int = 5) -> dict[str, Any]:
    """Find open, unclaimed issues that fit the person's profile, in active projects, with reasons and links."""
    from buddy.finder import profile as prof
    from buddy.finder.pipeline import find_issues

    def run() -> dict[str, Any]:
        ctx = _context()
        me = prof.load(ctx.store)
        if me is None:
            return {"error": "No profile yet. Ask the person to run `buddy profile`."}
        small = {} if ctx.settings.github_token else {"max_check": 6, "health_sample": 3}
        result = find_issues(ctx.github, me, top=top, **small)  # type: ignore[arg-type]
        return {
            "issues": [
                {"title": r.issue.title, "url": r.issue.url, "score": r.score, "reasons": r.reasons}
                for r in result.ranked
            ],
            "left_out_as_taken": [r.issue.url for r in result.taken],
            "notes": result.notes,
        }

    return _safe(run)


def check_if_taken(issue_url: str) -> dict[str, Any]:
    """Check whether someone already claimed an issue (assignee, linked open PR, or a recent claim comment)."""
    from buddy.finder.models import Issue
    from buddy.finder.taken import check_taken
    from buddy.github import parse_issue_url

    def run() -> dict[str, Any]:
        gh = _context().github
        ref = parse_issue_url(issue_url)
        data = gh.issue(ref)
        data.setdefault("repository_url", f"https://api.github.com/repos/{ref.repo.full_name}")
        data.setdefault("html_url", ref.url)
        status = check_taken(gh, Issue.from_api(data))
        return {"taken": status.taken, "reasons": [{"text": e.text, "link": e.url} for e in status.reasons]}

    return _safe(run)


def explain_issue(issue_url: str) -> dict[str, Any]:
    """Explain an issue in plain words and list the files to read. Never contains the fix."""
    from buddy.finder.explain import explain_issue as explain
    from buddy.github import parse_issue_url

    def run() -> dict[str, Any]:
        ctx = _context()
        exp = explain(ctx.github, parse_issue_url(issue_url), ctx.brain)
        return {
            "summary": exp.summary,
            "concepts": exp.concepts,
            "files": [{"path": f.path, "why": f.why} for f in exp.files],
            "steps": exp.steps,
            "notes": exp.notes,
        }

    return _safe(run)


# ------------------------------------------------------------------ Setup Helper
def list_setup_steps(repo: str) -> dict[str, Any]:
    """List the setup steps found in a project (GitHub link or local path), each with its file and line."""
    from buddy.setup.helper import choose_steps
    from buddy.setup.reader import detect_image, find_setup_steps

    def run() -> dict[str, Any]:
        project = _project(repo)
        steps = choose_steps(find_setup_steps(project))
        return {
            "project_folder": str(project),
            "sandbox_image": detect_image(project),
            "steps": [{"command": s.command, "kind": s.kind, "source": s.cite} for s in steps],
        }

    return _safe(run)


def run_setup(repo: str) -> dict[str, Any]:
    """Run the project's setup steps in a sandbox (never on the person's machine), fix errors, write SETUP-NOTES.md.

    The person is asked to approve the commands first.
    """
    from buddy.setup.helper import choose_steps, setup_project, summary_line
    from buddy.setup.notes import write_notes
    from buddy.setup.reader import detect_image, find_setup_steps

    def run() -> dict[str, Any]:
        ctx = _context()
        project = _project(repo)
        if not ctx.sandbox_ready():
            return {"error": "Docker is not running, so the setup cannot be tried. Ask the person to start Docker."}
        commands = [s.command for s in choose_steps(find_setup_steps(project))]
        if not _approve(f"Run the setup of {project.name} in a sandbox", commands):
            return {"error": "The person did not approve running the commands."}
        image = detect_image(project)
        report = setup_project(
            project,
            ctx.make_sandbox,
            image,
            brain=ctx.brain,
            approve_fix=lambda f: _approve("Try a fix suggested by the Fixer agent", [*f.before, f.retry]),
        )
        notes = write_notes(report, project / "SETUP-NOTES.md")
        return {
            "summary": summary_line(report),
            "notes_file": str(notes),
            "steps": [{"command": o.step.command, "status": o.status, "why": o.why} for o in report.outcomes],
        }

    return _safe(run)


# ---------------------------------------------------------------------- PR Coach
def show_rules(repo: str) -> dict[str, Any]:
    """The project's contribution rules and AI-use policy, each with its file and line.

    ``repo`` is a local folder path (for example the person's clone) or a GitHub link.
    """
    from buddy.coach.rules import find_rules

    def run() -> dict[str, Any]:
        bundle = find_rules(_project(repo))
        return {
            "ai_policy": [{"text": r.text, "source": r.cite} for r in bundle.ai_policy],
            "rules": [
                {"kind": r.kind, "text": r.text, "source": r.cite} for r in bundle.rules if r.kind != "ai_policy"
            ],
        }

    return _safe(run)


def check_my_change(repo_path: str) -> dict[str, Any]:
    """Check the person's local change against the project's rules (passed, failed or not checkable).

    ``repo_path`` is the local folder of the person's clone.
    """
    from buddy.coach.changes import read_change
    from buddy.coach.check import check_change
    from buddy.coach.rules import find_rules

    def run() -> dict[str, Any]:
        project = Path(repo_path).expanduser().resolve()
        report = check_change(find_rules(project), read_change(project))
        return {
            "ai_policy": [r.text for r in report.ai_policy],
            "changed_files": report.change.files,
            "results": [
                {"rule": r.rule.text, "source": r.rule.cite, "status": r.status, "detail": r.detail}
                for r in report.results
            ],
        }

    return _safe(run)


def run_project_checks(repo_path: str) -> dict[str, Any]:
    """Run the project's install, lint and test commands on the person's change, in a sandbox, after approval.

    ``repo_path`` is the local folder of the person's clone.
    """
    from buddy.coach.check import run_checks_in_sandbox
    from buddy.coach.explain_log import explain_log
    from buddy.setup.helper import choose_steps
    from buddy.setup.reader import detect_image, find_setup_steps

    def run() -> dict[str, Any]:
        ctx = _context()
        project = Path(repo_path).expanduser().resolve()
        if not ctx.sandbox_ready():
            return {"error": "Docker is not running."}
        commands = [s.command for s in choose_steps(find_setup_steps(project))]
        if not _approve(f"Run the checks of {project.name} in a sandbox", commands):
            return {"error": "The person did not approve running the commands."}
        _lint, runs = run_checks_in_sandbox(project, ctx.make_sandbox(detect_image(project)))
        out = []
        for r in runs:
            item: dict[str, Any] = {"command": r.command, "passed": r.ok}
            if not r.ok:
                exp = explain_log(r.output, ctx.brain, r.command)
                item.update({"explanation": exp.summary, "log_lines": exp.quotes, "next_step": exp.next_step})
            out.append(item)
        return {"runs": out}

    return _safe(run)


def draft_pr_description(repo_path: str, issue_url: str = "") -> dict[str, Any]:
    """Draft a PR description that fills the project's PR template from the person's change.

    ``repo_path`` is the local folder of the person's clone; ``issue_url`` is optional.
    """
    from buddy.coach.changes import read_change
    from buddy.coach.pr_writer import draft_pr
    from buddy.coach.rules import find_pr_template
    from buddy.github import parse_issue_url

    def run() -> dict[str, Any]:
        ctx = _context()
        project = Path(repo_path).expanduser().resolve()
        template = find_pr_template(project)
        issue_text, number = "", None
        if issue_url:
            ref = parse_issue_url(issue_url)
            data = ctx.github.issue(ref)
            issue_text, number = f"{data.get('title', '')}\n\n{data.get('body') or ''}", ref.number
        text = draft_pr(template[1] if template else None, read_change(project), ctx.brain, issue_text, number)
        return {"description": text, "template": template[0] if template else None}

    return _safe(run)


def explain_review_comments(pr_url: str) -> dict[str, Any]:
    """Explain each review comment on the person's PR, with a suggested change and the comment's link."""
    from buddy.coach.review import explain_comments, fetch_review_comments
    from buddy.github import parse_issue_url

    def run() -> dict[str, Any]:
        ctx = _context()
        helps = explain_comments(fetch_review_comments(ctx.github, parse_issue_url(pr_url)), ctx.brain)
        return {
            "comments": [
                {"link": h.comment.url, "author": h.comment.author, "meaning": h.meaning, "suggestion": h.suggestion}
                for h in helps
            ]
        }

    return _safe(run)
