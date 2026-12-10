"""Setup Helper workflow: find steps, get approval, run them in a sandbox with fixes, verify, write notes."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

from buddy.github import parse_repo
from buddy.models import Brain
from buddy.setup.fixer import RAN, WORKING, Fix, StepOutcome, run_step
from buddy.setup.notes import SetupReport, verify
from buddy.setup.reader import Step, find_setup_steps, project_names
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


_NOT_THE_TEST_SUITE = re.compile(
    r"(watch|serve|livereload|\bdocs?\b|docs?[-_]|[-_]docs?\b|bench|stress|random|release|publish|coverage[-_ ]html)",
    re.IGNORECASE,
)


def _test_preference(step: Step) -> int:
    """Plain test runners first: they run the normal suite and are easiest to read."""
    c = step.command
    if re.search(r"\b(pytest|npm (run )?test|yarn test|pnpm test|go test|cargo test)\b", c):
        return 0
    if re.search(r"\bmake (test|check)\b", c):
        return 1
    return 2


def choose_steps(steps: list[Step], include_tests: bool = True) -> list[Step]:
    """For each kind of step, use the best source that has it: docs, then package files, then CI."""
    chosen: list[Step] = []
    # "other" commands (running a server, a demo) are left out: they may never finish.
    for kind in ("install", "build", "lint", "test"):
        of_kind = [s for s in steps if s.kind == kind]
        if kind == "test":
            # Docs servers never finish, and stress or random-order runs are not the normal test suite.
            of_kind = [s for s in of_kind if not _NOT_THE_TEST_SUITE.search(s.command)]
        if not of_kind or (kind == "test" and not include_tests):
            continue
        best = min(_origin(s) for s in of_kind)
        picked = [s for s in of_kind if _origin(s) == best]
        if kind == "test":
            picked = sorted(picked, key=_test_preference)[:2]  # test commands are slow
            if all(_test_preference(s) for s in picked):
                # Wrappers like tox can fail for reasons unrelated to the tests (missing Pythons,
                # coverage uploads). A plain runner from another file is the fallback; it is
                # skipped when the tests already ran.
                plain = [s for s in of_kind if not _test_preference(s)]
                picked += sorted(plain, key=_origin)[:1]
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
        install_failed = install_worked = False
        tests_ran: str | None = None
        own = project_names(project)
        for step in steps:
            if step.kind == "test" and install_failed and not install_worked:
                report.outcomes.append(StepOutcome(step, "skipped", why="An install step failed first."))
                continue
            if step.kind == "test" and tests_ran:
                report.notes.append(
                    f"`{step.command}` ({step.cite}) was not run: the tests already ran with `{tests_ran}`."
                )
                continue
            say(f"Running {step.command}")
            outcome = run_step(step, sandbox, brain, approve_fix, timeout=timeout, own_names=own)
            say(f"  -> {outcome.status}" + (f": {outcome.why}" if outcome.status == RAN else ""))
            report.outcomes.append(outcome)
            if step.kind == "install":
                # The docs often list alternative ways to install; one that works is enough to try the tests.
                install_failed |= outcome.status not in WORKING
                install_worked |= outcome.status in WORKING
            if outcome.status in WORKING and step.kind == "test":
                tests_ran = step.command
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
    with_failures = [o for o in tests if o.status == RAN]
    tests_ok = any(o.status in WORKING for o in tests)
    if with_failures:
        t = "tests ran, " + with_failures[0].why.split(": ", 1)[1].split(".")[0]
    else:
        t = "tests ran" if tests_ok else ("tests did not run" if tests else "no test command found")
    return f"{worked} of {total} steps worked; {t}."


def slug(text: str) -> str:
    return re.sub(r"[^\w.-]+", "-", text).strip("-")
