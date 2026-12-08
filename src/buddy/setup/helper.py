"""Setup Helper workflow: find steps, get approval, run them in a sandbox with fixes, verify, write notes."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

from buddy.github import parse_repo
from buddy.models import Brain
from buddy.setup.fixer import Fix, StepOutcome, run_step
from buddy.setup.notes import SetupReport, verify
from buddy.setup.reader import Step, find_setup_steps
from buddy.setup.sandbox import Sandbox


def clone_repo(
    url: str, dest_root: Path, runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run
) -> Path:
    """Clone a public GitHub repository (or refresh an earlier clone)."""
    ref = parse_repo(url)
    dest = dest_root / ref.owner / ref.name
    if (dest / ".git").is_dir():
        runner(["git", "-C", str(dest), "pull", "--ff-only", "-q"], capture_output=True, text=True, timeout=300)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    res = runner(
        ["git", "clone", "--depth", "50", "-q", f"https://github.com/{ref.full_name}.git", str(dest)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    if res.returncode != 0:
        raise RuntimeError(f"could not clone {ref.full_name}: {res.stderr.strip()[:300]}")
    return dest


def _origin(step: Step) -> int:
    if step.source.startswith(".github/workflows/"):
        return 2  # CI config
    if step.source.lower().endswith((".md", ".rst", ".txt")) and not step.source.startswith("requirements"):
        return 0  # the project's own docs
    return 1  # package files and Makefile


def choose_steps(steps: list[Step], include_tests: bool = True) -> list[Step]:
    """For each kind of step, use the best source that has it: docs, then package files, then CI."""
    chosen: list[Step] = []
    # "other" commands (running a server, a demo) are left out: they may never finish.
    for kind in ("install", "build", "lint", "test"):
        of_kind = [s for s in steps if s.kind == kind]
        if not of_kind or (kind == "test" and not include_tests):
            continue
        best = min(_origin(s) for s in of_kind)
        picked = [s for s in of_kind if _origin(s) == best]
        if kind == "test":
            picked = picked[:2]  # test commands are slow
        chosen.extend(picked)
    return chosen


def setup_project(
    project: Path,
    make_sandbox: Callable[[str], Sandbox],
    image: str,
    brain: Brain | None = None,
    approve_steps: Callable[[list[Step]], bool] | None = None,
    approve_fix: Callable[[Fix], bool] | None = None,
    verify_fresh: bool = True,
    timeout: float = 900,
    progress: Callable[[str], None] | None = None,
) -> SetupReport:
    say = progress or (lambda _m: None)
    steps = choose_steps(find_setup_steps(project))
    report = SetupReport(project=project.name, image=image, outcomes=[])
    if not steps:
        report.notes.append(
            "No setup steps were found in the README, CONTRIBUTING, package files, Makefile or CI config."
        )
        return report
    if approve_steps is not None and not approve_steps(steps):
        report.outcomes = [StepOutcome(s, "skipped", why="You did not approve running it.") for s in steps]
        return report
    sandbox = make_sandbox(image)
    sandbox.start(project)
    try:
        install_failed = False
        for step in steps:
            if step.kind == "test" and install_failed:
                report.outcomes.append(StepOutcome(step, "skipped", why="An install step failed first."))
                continue
            say(f"Running {step.command}")
            outcome = run_step(step, sandbox, brain, approve_fix, timeout=timeout)
            say(f"  -> {outcome.status}")
            report.outcomes.append(outcome)
            if outcome.status not in ("worked", "fixed") and step.kind == "install":
                install_failed = True
    finally:
        sandbox.stop()
    if verify_fresh and report.working:
        say("Re-running the working steps in a fresh sandbox")
        verify(report, project, lambda: make_sandbox(image), timeout=timeout)
    return report


def summary_line(report: SetupReport) -> str:
    worked = len(report.working)
    total = len(report.outcomes)
    tests = [o for o in report.outcomes if o.step.kind == "test"]
    tests_ok = any(o.status in ("worked", "fixed") for o in tests)
    t = "tests ran" if tests_ok else ("tests did not run" if tests else "no test command found")
    return f"{worked} of {total} steps worked; {t}."


def slug(text: str) -> str:
    return re.sub(r"[^\w.-]+", "-", text).strip("-")
