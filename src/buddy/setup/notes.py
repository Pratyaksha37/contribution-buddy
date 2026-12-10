"""FR-10: write SETUP-NOTES.md with the steps that worked, the steps that failed, and why."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from buddy.setup.fixer import RAN, WORKING, StepOutcome, failing_tests, test_summary
from buddy.setup.sandbox import RunResult, Sandbox
from buddy.text import trim


@dataclass
class SetupReport:
    project: str
    image: str
    outcomes: list[StepOutcome]
    verified: bool | None = None
    verify_results: list[RunResult] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def working(self) -> list[StepOutcome]:
        return [o for o in self.outcomes if o.status in WORKING]

    @property
    def not_working(self) -> list[StepOutcome]:
        return [o for o in self.outcomes if o.status not in WORKING]

    def working_script(self) -> list[str]:
        script: list[str] = []
        for o in self.working:
            for cmd in o.working_commands:
                if cmd not in script:
                    script.append(cmd)
        return script


def verify(
    report: SetupReport, project: Path, make_sandbox: Callable[[], Sandbox], timeout: float = 900
) -> SetupReport:
    """Re-run every working command in a fresh sandbox. Steps that fail again are moved to failed."""
    sandbox = make_sandbox()
    sandbox.start(project)
    results: list[RunResult] = []
    try:
        failed_cmds: set[str] = set()
        test_runs = {o.working_commands[-1] for o in report.working if o.status == RAN}
        for cmd in report.working_script():
            r = sandbox.run(cmd, timeout=timeout)
            results.append(r)
            # A test suite that already had failing tests passes the re-check if it runs to the end again.
            if not r.ok and not (cmd in test_runs and test_summary(r.output)):
                failed_cmds.add(cmd)
    finally:
        sandbox.stop()
    for o in report.working:
        if any(c in failed_cmds for c in o.working_commands):
            o.status = "failed"
            o.why = "It worked once but failed when re-run in a fresh sandbox."
    report.verify_results = results
    report.verified = not failed_cmds
    return report


def _code(cmd: str) -> str:
    return f"```sh\n{cmd}\n```"


def render(report: SetupReport, now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now(dt.UTC)
    lines = [
        "# Setup notes",
        "",
        f"Project: {report.project}  ",
        f"Sandbox image: `{report.image}`  ",
        f"Written by contribution-buddy on {now:%Y-%m-%d}.",
        "",
    ]
    if report.verified is True:
        lines.append('Every step under "Steps that worked" was re-run in a fresh sandbox and passed.')
    elif report.verified is False:
        lines.append('Some steps failed when re-run in a fresh sandbox; they are listed under "Steps that failed".')
    else:
        lines.append("These steps have not been re-checked in a fresh sandbox yet.")
    lines += ["", "## Steps that worked", ""]
    if not report.working:
        lines += ["None yet.", ""]
    for i, o in enumerate(report.working, start=1):
        note = f" (fixed: {o.why})" if o.status == "fixed" else (f" ({o.why})" if o.status == RAN else "")
        lines.append(f"{i}. From `{o.step.cite}`{note}")
        lines += ["", _code("\n".join(o.working_commands)), ""]
        last = o.last_result
        failing = failing_tests(last.output) if o.status == RAN and last else []
        if failing:
            lines += ["   Tests that already fail (not caused by you):", "", *(f"   - `{n}`" for n in failing), ""]
    lines += ["## Steps that failed", ""]
    if not report.not_working:
        lines += ["None.", ""]
    for o in report.not_working:
        lines.append(f"- `{o.step.command}` from `{o.step.cite}`: {o.status}. {o.why}")
        tried = [a.fix for a in o.attempts]
        for f in tried:
            joined = " && ".join([*f.before, f.retry])
            lines.append(f"  - Tried ({f.source}): `{joined}`")
        last = o.attempts[-1].results[-1] if o.attempts and o.attempts[-1].results else o.first
        if last is not None and last.output.strip() and o.status != "refused":
            tail = "\n".join(trim(last.output, 1500).strip().splitlines()[-15:])
            lines += ["", "  ```text", *("  " + t for t in tail.splitlines()), "  ```"]
        lines.append("")
    if report.notes:
        lines += ["## Notes", "", *(f"- {n}" for n in report.notes), ""]
    return "\n".join(lines).rstrip() + "\n"


def write_notes(report: SetupReport, path: Path) -> Path:
    path.write_text(render(report))
    return path
