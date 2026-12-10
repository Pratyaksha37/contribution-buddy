"""The `buddy` command line."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any

import typer

from buddy.app import Context

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Your buddy for a first open-source contribution.")
eval_app = typer.Typer(no_args_is_help=True, help="Run the buddy's own checks on sample projects.")
app.add_typer(eval_app, name="eval")

_ctx_factory = Context.from_env


def get_ctx() -> Context:
    return _ctx_factory()


def echo(msg: str = "") -> None:
    typer.echo(msg)


def _project_path(ctx: Context, repo: str) -> Path:
    path = Path(repo).expanduser()
    if path.exists():
        return path.resolve()
    from buddy.setup.helper import clone_repo

    echo(f"Cloning {repo} ...")
    return clone_repo(repo, ctx.settings.home / "repos")


# ---------------------------------------------------------------- Setup Helper
@app.command()
def steps(repo: Annotated[str, typer.Argument(help="Path or GitHub URL of the project")]) -> None:
    """List the setup steps found in the project's docs, package files, Makefile and CI config."""
    from buddy.setup.reader import find_setup_steps

    ctx = get_ctx()
    project = _project_path(ctx, repo)
    found = find_setup_steps(project)
    if not found:
        echo("No setup steps found.")
    for s in found:
        echo(f"[{s.kind}] {s.command}    ({s.cite})")
    ctx.close()


@app.command()
def setup(
    repo: Annotated[str, typer.Argument(help="Path or GitHub URL of the project")],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Run without asking for approval")] = False,
    no_verify: Annotated[bool, typer.Option("--no-verify", help="Skip the fresh-sandbox re-check")] = False,
    notes: Annotated[Path | None, typer.Option(help="Where to write SETUP-NOTES.md")] = None,
    image: Annotated[str | None, typer.Option(help="Sandbox image (default: picked from the project)")] = None,
    timeout: Annotated[int, typer.Option(help="Seconds allowed per command")] = 900,
) -> None:
    """Try the project's setup in a sandbox, fix what it can, and write SETUP-NOTES.md."""
    from buddy.setup.helper import setup_project, summary_line
    from buddy.setup.notes import write_notes
    from buddy.setup.reader import Step, detect_image
    from buddy.setup.sandbox import DockerSandbox, engine_available

    ctx = get_ctx()
    project = _project_path(ctx, repo)
    engine = ctx.settings.sandbox_engine
    if not engine_available(engine):
        echo(
            f"The sandbox needs {engine}, and it is not running. Start Docker (or set "
            "BUDDY_SANDBOX_ENGINE=podman) and try again."
        )
        raise typer.Exit(2)
    chosen_image = image or detect_image(project)

    def approve(found: list[Step]) -> bool:
        echo(f"The buddy will run these commands in a sandbox ({chosen_image}), not on your machine:")
        for s in found:
            echo(f"  {s.command}    ({s.cite})")
        return yes or typer.confirm("Run them?", default=True)

    def approve_fix(fix: object) -> bool:
        if yes:
            return True
        cmds = " && ".join([*getattr(fix, "before", ()), getattr(fix, "retry", "")])
        return typer.confirm(f"The Fixer agent suggests: {cmds}\nTry it?", default=True)

    if ctx.brain is None:
        echo("No model is set up (GROQ_API_KEY or GOOGLE_API_KEY), so only built-in fixes will be tried.")
    report = setup_project(
        project,
        lambda img: DockerSandbox(img, engine=engine, workspace_root=None),
        chosen_image,
        brain=ctx.brain,
        approve_steps=approve,
        approve_fix=approve_fix,
        verify_fresh=not no_verify,
        timeout=timeout,
        progress=echo,
    )
    out = notes or project / "SETUP-NOTES.md"
    write_notes(report, out)
    ctx.store.record_run("setup", {"project": str(project), "summary": summary_line(report)})
    echo(summary_line(report))
    echo(f"Notes written to {out}")
    ctx.close()


@eval_app.command("links")
def eval_links(
    top: Annotated[int, typer.Option(help="Issues to find with your profile")] = 5,
    explain: Annotated[int, typer.Option(help="How many of those issues to explain")] = 3,
    review: Annotated[list[str] | None, typer.Option(help="PR links whose review explanations are checked too")] = None,
    out: Annotated[Path, typer.Option(help="Where to write the results")] = Path("results/link-check.json"),
) -> None:
    """Run find, explain and review live, then open every link they show and record whether it works."""
    from typer.testing import CliRunner

    from buddy.links import check_links, find_links

    runner = CliRunner()
    outputs: dict[str, str] = {}
    runs: list[dict[str, Any]] = []

    def run(args: list[str]) -> str:
        echo(f"Running buddy {' '.join(args)} ...")
        res = runner.invoke(app, args)
        outputs[" ".join(args)] = res.output
        n = len(find_links(res.output))
        runs.append(
            {"command": " ".join(args), "exit_code": res.exit_code, "links": n, "output_end": res.output[-800:]}
        )
        echo(f"  exit code {res.exit_code}, {n} link(s)")
        return res.output

    found = run(["find", "--top", str(top)])
    issues = [u for u in find_links(found) if re.search(r"/issues/\d+$", u)]
    for url in issues[:explain]:
        run(["explain", url])
    for pr in review or []:
        run(["review", pr])
    links = list(dict.fromkeys(u for text in outputs.values() for u in find_links(text)))
    echo(f"Opening {len(links)} link(s):")
    results = check_links(links, progress=echo)
    broken = [r for r in results if not r.ok]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "commands": runs,
                "links": len(results),
                "broken": [{"url": r.url, "status": r.status, "error": r.error} for r in broken],
            },
            indent=2,
        )
        + "\n"
    )
    echo(f"{len(results) - len(broken)} of {len(results)} links open. Results written to {out}")
    if not issues:
        echo("`buddy find` showed no issues, so no issue links were checked; see its output in the results file.")
    if broken or not results or not issues:
        raise typer.Exit(1)


@eval_app.command("setup")
def eval_setup(
    projects: Annotated[Path, typer.Option(help="Folder of sample projects")] = Path("fixtures/projects"),
    out: Annotated[Path, typer.Option(help="Where to write the results")] = Path("results/setup-eval.json"),
    timeout: Annotated[int, typer.Option(help="Seconds allowed per command")] = 300,
) -> None:
    """Run the Setup Helper on every sample project and record the result per project (FR-09)."""
    from buddy.setup.helper import setup_project, summary_line
    from buddy.setup.reader import detect_image
    from buddy.setup.sandbox import DockerSandbox, engine_available

    ctx = get_ctx()
    if not engine_available(ctx.settings.sandbox_engine):
        echo("Docker is not running.")
        raise typer.Exit(2)
    results = []
    for project in sorted(p for p in projects.iterdir() if p.is_dir()):
        report = setup_project(
            project,
            lambda img: DockerSandbox(img, engine=ctx.settings.sandbox_engine),
            detect_image(project),
            brain=ctx.brain,
            timeout=timeout,
        )
        row = {
            "project": project.name,
            "summary": summary_line(report),
            "verified": report.verified,
            "steps": [
                {
                    "command": o.step.command,
                    "source": o.step.cite,
                    "status": o.status,
                    "why": o.why,
                    "fixes": [
                        {"before": list(a.fix.before), "retry": a.fix.retry, "by": a.fix.source, "worked": a.worked}
                        for a in o.attempts
                    ],
                }
                for o in report.outcomes
            ],
        }
        results.append(row)
        echo(f"{project.name}: {row['summary']}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n")
    echo(f"Results written to {out}")
    ctx.close()


# -------------------------------------------------------------------- PR Coach
def _show_ai_policy(rules: list[Any]) -> None:
    if rules:
        echo("This project has rules about AI tools. Read them before you submit:")
        for r in rules:
            echo(f"  - {r.text}    ({r.cite})")
        echo()


@app.command()
def rules(repo: Annotated[str, typer.Argument(help="Path or GitHub URL of the project")] = ".") -> None:
    """Show the project's contribution rules, each with the file and line it came from."""
    from buddy.coach.rules import find_rules

    ctx = get_ctx()
    bundle = find_rules(_project_path(ctx, repo))
    _show_ai_policy(bundle.ai_policy)
    if not bundle.rules:
        echo("No contribution rules found.")
    for r in bundle.rules:
        if r.kind != "ai_policy":
            echo(f"[{r.kind}] {r.text}    ({r.cite})")
    ctx.close()


@app.command()
def check(
    repo: Annotated[Path, typer.Argument(help="Your local clone with the change")] = Path("."),
    run: Annotated[bool, typer.Option("--run/--no-run", help="Run the project's lint and tests in a sandbox")] = True,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Run without asking for approval")] = False,
    base: Annotated[str | None, typer.Option(help="Commit your work started from (default: found from main)")] = None,
    issue: Annotated[str | None, typer.Option(help="Issue link, used in the draft PR description")] = None,
    timeout: Annotated[int, typer.Option(help="Seconds allowed per command")] = 900,
) -> None:
    """Check your change against the project's rules, run its tests, and draft the PR description."""
    from buddy.coach.changes import read_change
    from buddy.coach.check import FAILED, check_change, run_checks_in_sandbox
    from buddy.coach.explain_log import explain_log
    from buddy.coach.explain_log import render as render_explanation
    from buddy.coach.pr_writer import draft_pr
    from buddy.coach.rules import find_rules
    from buddy.setup.reader import detect_image
    from buddy.setup.sandbox import DockerSandbox, engine_available

    ctx = get_ctx()
    project = repo.expanduser().resolve()
    bundle = find_rules(project)
    change = read_change(project, base)
    _show_ai_policy(bundle.ai_policy)
    echo(f"Your change touches {len(change.files)} file(s) in {len(change.commits)} commit(s).")
    lint_runs: list[Any] = []
    runs: list[Any] = []
    if run:
        if not engine_available(ctx.settings.sandbox_engine):
            echo("Docker is not running, so tests and linters were not run.")
        elif yes or typer.confirm("Run the project's install, lint and test commands in a sandbox?", default=True):
            sandbox = DockerSandbox(detect_image(project), engine=ctx.settings.sandbox_engine)
            lint_runs, runs = run_checks_in_sandbox(project, sandbox, echo, timeout=timeout)
    report = check_change(bundle, change, runs, lint_runs)
    if runs:
        echo()
        echo("Sandbox runs:")
        for r in runs:
            echo(f"  [{'PASS' if r.ok else 'FAIL'}] {r.command}")
    echo()
    echo("Rules:")
    for r in report.results:
        mark = {"passed": "PASS", "failed": "FAIL", "not checkable": "----"}[r.status]
        echo(f"  [{mark}] {r.rule.text}    ({r.rule.cite})")
        echo(f"         {r.detail}")
    counts = report.counts()
    echo(f"{counts['passed']} passed, {counts[FAILED]} failed, {counts['not checkable']} to check yourself.")
    for failed in report.failed_runs:
        echo()
        echo(f"`{failed.command}` failed:")
        echo(render_explanation(explain_log(failed.output, ctx.brain, failed.command)))
    issue_text, issue_number = "", None
    if issue:
        from buddy.github import parse_issue_url

        ref = parse_issue_url(issue)
        data = ctx.github.issue(ref)
        issue_text, issue_number = f"{data.get('title', '')}\n\n{data.get('body') or ''}", ref.number
    echo()
    echo("Draft PR description (edit it before you use it):")
    echo("-" * 60)
    echo(draft_pr(bundle.pr_template, change, ctx.brain, issue_text, issue_number))
    ctx.store.record_run("check", {"project": str(project), "counts": counts})
    ctx.close()
    if counts[FAILED] or report.failed_runs:
        raise typer.Exit(1)


@app.command("draft-pr")
def draft_pr_cmd(
    repo: Annotated[Path, typer.Argument(help="Your local clone with the change")] = Path("."),
    issue: Annotated[str | None, typer.Option(help="Issue link the PR fixes")] = None,
    base: Annotated[str | None, typer.Option(help="Commit your work started from")] = None,
    out: Annotated[Path | None, typer.Option(help="Write the description to this file")] = None,
) -> None:
    """Draft a PR description that fills the project's PR template."""
    from buddy.coach.changes import read_change
    from buddy.coach.pr_writer import draft_pr
    from buddy.coach.rules import find_pr_template

    ctx = get_ctx()
    project = repo.expanduser().resolve()
    template = find_pr_template(project)
    issue_text, issue_number = "", None
    if issue:
        from buddy.github import parse_issue_url

        ref = parse_issue_url(issue)
        data = ctx.github.issue(ref)
        issue_text, issue_number = f"{data.get('title', '')}\n\n{data.get('body') or ''}", ref.number
    text = draft_pr(template[1] if template else None, read_change(project, base), ctx.brain, issue_text, issue_number)
    if out:
        out.write_text(text)
        echo(f"Written to {out}")
    else:
        echo(text)
    ctx.close()


@app.command("explain-log")
def explain_log_cmd(
    log: Annotated[Path | None, typer.Argument(help="A log file to explain")] = None,
    pr: Annotated[str | None, typer.Option(help="Explain the failed CI jobs of this PR")] = None,
) -> None:
    """Explain a failing test run or CI log in plain words."""
    from buddy.coach.explain_log import explain_log, fetch_failed_ci_logs
    from buddy.coach.explain_log import render as render_explanation

    ctx = get_ctx()
    if log is not None:
        echo(render_explanation(explain_log(log.read_text(errors="replace"), ctx.brain)))
    elif pr:
        from buddy.github import parse_issue_url

        found = fetch_failed_ci_logs(ctx.github, parse_issue_url(pr))
        if not found:
            echo("No failed CI jobs found for this PR's latest commit.")
        for job in found:
            echo(f"== {job.job}: {job.url}")
            if not job.log:
                echo("The log could not be read (set GITHUB_TOKEN to read CI logs).")
                continue
            echo(render_explanation(explain_log(job.log, ctx.brain, job.job)))
    else:
        echo("Give a log file or --pr <link>.")
        raise typer.Exit(2)
    ctx.close()


@app.command()
def review(pr: Annotated[str, typer.Argument(help="Link to your pull request")]) -> None:
    """Explain each review comment on your PR and suggest what to change."""
    from buddy.coach.review import explain_comments, fetch_review_comments
    from buddy.coach.review import render as render_review
    from buddy.github import parse_issue_url

    ctx = get_ctx()
    comments = fetch_review_comments(ctx.github, parse_issue_url(pr))
    echo(render_review(explain_comments(comments, ctx.brain)))
    ctx.close()


# ---------------------------------------------------------------- Issue Finder
@app.command()
def profile(
    github: Annotated[str | None, typer.Option(help="Build it from this public GitHub username")] = None,
    languages: Annotated[str | None, typer.Option(help="Comma-separated, e.g. 'Python, JavaScript'")] = None,
    experience: Annotated[str | None, typer.Option(help="beginner, some or experienced")] = None,
    interests: Annotated[str | None, typer.Option(help="Comma-separated topics, e.g. 'cli, testing'")] = None,
    show: Annotated[bool, typer.Option("--show", help="Only show the saved profile")] = False,
) -> None:
    """Create or edit your skills profile (saved on this computer only)."""
    from buddy.finder import profile as prof

    ctx = get_ctx()
    current = prof.load(ctx.store)
    if show:
        echo(prof.describe(current) if current else "No profile yet. Run `buddy profile`.")
        ctx.close()
        return
    if github:
        echo(f"Reading public repositories of {github} ...")
        current = prof.from_github(ctx.github, github, experience or (current.experience if current else "beginner"))
    elif current is None and not (languages or experience or interests):
        current = prof.Profile(
            languages=prof.parse_csv(typer.prompt("Which programming languages do you know? (comma-separated)")),
            experience=typer.prompt("Your experience (beginner, some, experienced)", default="beginner"),
            interests=prof.parse_csv(typer.prompt("Topics you like (comma-separated, optional)", default="")),
        )
    current = prof.edit(
        current or prof.Profile(),
        languages=prof.parse_csv(languages) if languages else None,
        experience=experience,
        interests=prof.parse_csv(interests) if interests else None,
    )
    prof.save(ctx.store, current)
    echo("Saved your profile:")
    echo(prof.describe(current))
    ctx.close()


@app.command()
def find(
    top: Annotated[int, typer.Option(help="How many issues to show")] = 10,
    show_taken: Annotated[bool, typer.Option("--show-taken", help="Also list issues someone has claimed")] = False,
) -> None:
    """Suggest open issues that fit your profile, are free, and are in active projects."""
    from buddy.finder import profile as prof
    from buddy.finder.pipeline import find_issues

    ctx = get_ctx()
    me = prof.load(ctx.store)
    if me is None:
        echo("Make a profile first: `buddy profile` (or `buddy profile --github <username>`).")
        raise typer.Exit(2)
    if ctx.settings.github_token:
        result = find_issues(ctx.github, me, top=top, progress=echo)
    else:
        echo("No GITHUB_TOKEN set: checking fewer issues to stay inside GitHub's limit of 60 requests an hour.")
        result = find_issues(ctx.github, me, top=top, max_check=6, health_sample=3, progress=echo)
    echo()
    if not result.ranked:
        echo("No free issues matched. Try more languages or interests in your profile.")
    for i, r in enumerate(result.ranked, start=1):
        echo(f"{i}. {r.issue.title}")
        echo(f"   {r.issue.url}")
        echo(
            f"   Score {r.score:.2f} (fit {r.parts['fit']:.2f}, freshness {r.parts['freshness']:.2f}, project health {r.parts['health']:.2f})"
        )
        for reason in r.reasons:
            echo(f"   - {reason}")
        echo()
    if result.taken:
        echo(f"{len(result.taken)} matching issue(s) were left out because someone already claimed them.")
        if show_taken:
            for r in result.taken:
                why = "; ".join(f"{e.text} ({e.url})" for e in r.taken.reasons) if r.taken else ""
                echo(f"  - {r.issue.url}: {why}")
    for note in result.notes:
        echo(f"Note: {note}")
    ctx.store.record_run("find", {"shown": [r.issue.url for r in result.ranked]})
    ctx.close()


@app.command()
def explain(issue: Annotated[str, typer.Argument(help="Link to the issue")]) -> None:
    """Explain an issue in plain words and point to the files to read. The buddy never writes the fix."""
    from buddy.finder.explain import explain_issue
    from buddy.finder.explain import render as render_issue
    from buddy.github import parse_issue_url

    ctx = get_ctx()
    ref = parse_issue_url(issue)
    if ctx.brain is None:
        echo("No model is set up (GROQ_API_KEY or GOOGLE_API_KEY), so only related files are shown.")
    echo(render_issue(explain_issue(ctx.github, ref, ctx.brain), ref.repo.url))
    ctx.close()


# ------------------------------------------------------------------- Coordinator
def _terminal_approve(what: str, commands: list[str]) -> bool:
    echo(f"{what}. These commands run in a sandbox, not on your machine:")
    for c in commands:
        echo(f"  {c}")
    return typer.confirm("Run them?", default=True)


@app.command()
def chat() -> None:
    """Talk to the coordinator agent, which hands each step to the Issue Finder, Setup Helper or PR Coach."""
    import asyncio

    from google.adk.runners import InMemoryRunner
    from google.genai import types

    from buddy.agents import tools
    from buddy.agents.team import build_team
    from buddy.models.brain import short_error

    ctx = get_ctx()
    if ctx.brain is None:
        echo(
            "The chat needs a model. Set GROQ_API_KEY (free at console.groq.com) or GOOGLE_API_KEY (free at aistudio.google.com)."
        )
        raise typer.Exit(2)
    tools.configure(ctx, _terminal_approve)
    team = build_team(ctx.brain.llm)

    async def loop() -> None:
        runner = InMemoryRunner(agent=team, app_name="contribution_buddy")
        session = await runner.session_service.create_session(app_name="contribution_buddy", user_id="me")
        echo(
            "Hi! Tell me where you are: looking for an issue, setting up a project, or getting a PR ready. "
            "Type 'quit' to stop."
        )
        while True:
            try:
                text = typer.prompt("you", prompt_suffix="> ")
            except (EOFError, typer.Abort):
                break
            if text.strip().lower() in ("quit", "exit", "q"):
                break
            message = types.Content(role="user", parts=[types.Part(text=text)])
            try:
                async for event in runner.run_async(user_id="me", session_id=session.id, new_message=message):
                    if event.content and event.content.parts and not event.partial and event.author != "user":
                        said = "".join(p.text for p in event.content.parts if p.text and not p.thought)
                        if said.strip():
                            echo(f"{event.author}> {said.strip()}")
            except Exception as exc:  # model busy or out of quota: keep the chat going
                echo(f"buddy> The model could not answer ({short_error(exc)}). Please ask again in a moment.")
        await runner.close()

    asyncio.run(loop())
    ctx.close()


@app.command()
def start() -> None:
    """Walk through the whole journey: profile, pick an issue, understand it, set up the project, next steps."""
    from buddy.finder import profile as prof
    from buddy.finder.explain import explain_issue
    from buddy.finder.explain import render as render_issue
    from buddy.finder.pipeline import find_issues
    from buddy.setup.helper import clone_repo, setup_project, summary_line
    from buddy.setup.notes import write_notes
    from buddy.setup.reader import detect_image

    ctx = get_ctx()
    echo("Step 1 of 4: your profile")
    me = prof.load(ctx.store)
    if me is None:
        me = prof.Profile(
            languages=prof.parse_csv(typer.prompt("Which programming languages do you know? (comma-separated)")),
            experience=typer.prompt("Your experience (beginner, some, experienced)", default="beginner"),
            interests=prof.parse_csv(typer.prompt("Topics you like (comma-separated, optional)", default="")),
        )
        prof.save(ctx.store, me)
    echo(prof.describe(me))
    echo()
    echo("Step 2 of 4: find an issue")
    small = {} if ctx.settings.github_token else {"max_check": 6, "health_sample": 3}
    result = find_issues(ctx.github, me, top=5, progress=echo, **small)  # type: ignore[arg-type]
    if not result.ranked:
        echo("No free issues matched your profile. Add languages or interests with `buddy profile`.")
        ctx.close()
        return
    for i, r in enumerate(result.ranked, start=1):
        echo(f"{i}. {r.issue.title}\n   {r.issue.url}\n   - " + "\n   - ".join(r.reasons[:3]))
    choice = typer.prompt("Which issue do you want? (number, or 0 to stop)", type=int, default=1)
    if choice < 1 or choice > len(result.ranked):
        ctx.close()
        return
    picked = result.ranked[choice - 1].issue
    echo()
    echo("Step 3 of 4: understand the issue")
    echo(render_issue(explain_issue(ctx.github, picked.ref, ctx.brain), picked.repo.url))
    echo("Before you start, leave a short comment on the issue saying you would like to work on it.")
    echo()
    echo("Step 4 of 4: set up the project")
    if not typer.confirm(f"Clone {picked.repo.full_name} and try its setup in a sandbox?", default=True):
        ctx.close()
        return
    if not ctx.sandbox_ready():
        echo("Docker is not running. Start it, then run `buddy setup` on the project.")
        ctx.close()
        return
    project = clone_repo(picked.repo.url, ctx.settings.home / "repos")
    image = detect_image(project)
    report = setup_project(
        project,
        ctx.make_sandbox,
        image,
        brain=ctx.brain,
        approve_steps=lambda steps: _terminal_approve("Setup steps", [s.command for s in steps]),
        approve_fix=lambda f: _terminal_approve("A fix suggested by the Fixer agent", [*f.before, f.retry]),
        progress=echo,
    )
    notes = write_notes(report, project / "SETUP-NOTES.md")
    echo(summary_line(report))
    echo(f"Setup notes: {notes}")
    echo()
    echo("What next:")
    echo(f"  1. Make a branch in {project} and write your fix.")
    echo(f"  2. Run `buddy check {project} --issue {picked.url}` to check it and draft the PR description.")
    echo("  3. Open the PR yourself on GitHub, then run `buddy review <pr-url>` when reviews come in.")
    ctx.store.record_run("start", {"issue": picked.url, "setup": summary_line(report)})
    ctx.close()


def main() -> None:
    from buddy.github.client import BadLinkError, GitHubError
    from buddy.models.brain import BrainError

    try:
        app()
    except (GitHubError, BrainError, BadLinkError) as exc:
        typer.secho(f"Error: {exc}", fg="red", err=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
