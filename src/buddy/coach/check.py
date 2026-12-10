"""FR-12: check the user's change against the project's rules, and run tests and linters in the sandbox.

Each rule ends as passed, failed or not checkable.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from buddy.coach.changes import Change
from buddy.coach.rules import Rule, RulesBundle
from buddy.setup.helper import choose_steps
from buddy.setup.reader import find_setup_steps, lint_steps_from_config
from buddy.setup.sandbox import RunResult, Sandbox

PASSED, FAILED, NOT_CHECKABLE = "passed", "failed", "not checkable"
_CONVENTIONAL = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|tests|build|ci|chore|revert)(\([\w ./,-]+\))?!?: \S"
)
_TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|specs)/|(^|/)test_[^/]+$|_test\.\w+$|\.(test|spec)\.\w+$")
_CHANGELOG_PATH = re.compile(
    r"(^|/)(changelog|changes|news|history|release[-_]?notes)([^/]*)$|(^|/)(changelog\.d|newsfragments|news|changes)/",
    re.I,
)
_DOC_PATH = re.compile(r"\.(md|rst|txt)$|(^|/)docs?/", re.I)


@dataclass
class RuleResult:
    rule: Rule
    status: str
    detail: str


@dataclass
class CheckReport:
    change: Change
    results: list[RuleResult] = field(default_factory=list)
    runs: list[RunResult] = field(default_factory=list)
    ai_policy: list[Rule] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        out = {PASSED: 0, FAILED: 0, NOT_CHECKABLE: 0}
        for r in self.results:
            out[r.status] += 1
        return out

    @property
    def failed_runs(self) -> list[RunResult]:
        return [r for r in self.runs if not r.ok]


def _code_files(files: list[str]) -> list[str]:
    return [f for f in files if not _DOC_PATH.search(f)]


def _tool_missing(result: RunResult) -> bool:
    out = result.output.lower()
    return result.exit_code == 127 or "command not found" in out or "no module named" in out


def check_rule(rule: Rule, change: Change, lint_results: list[RunResult]) -> RuleResult:
    text = rule.text.lower()
    if rule.kind == "commit_format":
        if not change.commits:
            return RuleResult(rule, NOT_CHECKABLE, "No commits yet; commit your change and check again.")
        if "conventional" in text or "commitlint" in text or re.search(r"\b(feat|fix)\s*:", text):
            bad = [c.subject for c in change.commits if not _CONVENTIONAL.match(c.subject)]
            if bad:
                return RuleResult(rule, FAILED, f"These commit messages do not follow it: {'; '.join(bad[:5])}")
            return RuleResult(rule, PASSED, f"All {len(change.commits)} commit messages follow it.")
        m = re.search(r"(\d+)\s*char", text)
        if m:
            limit = int(m.group(1))
            long = [c.subject for c in change.commits if len(c.subject) > limit]
            if long:
                return RuleResult(rule, FAILED, f"Commit titles longer than {limit} characters: {'; '.join(long[:5])}")
            return RuleResult(rule, PASSED, f"All commit titles are {limit} characters or shorter.")
        return RuleResult(rule, NOT_CHECKABLE, "Read this rule and check your commit messages yourself.")
    if rule.kind == "dco":
        if not change.commits:
            return RuleResult(rule, NOT_CHECKABLE, "No commits yet; commit with `git commit -s` to sign off.")
        unsigned = [c.subject for c in change.commits if "Signed-off-by:" not in c.body]
        if unsigned:
            return RuleResult(rule, FAILED, f"Not signed off (use `git commit -s`): {'; '.join(unsigned[:5])}")
        return RuleResult(rule, PASSED, "Every commit has a Signed-off-by line.")
    if rule.kind == "tests":
        code = _code_files(change.files)
        if not code:
            return RuleResult(rule, NOT_CHECKABLE, "Your change has no code files.")
        if not re.search(
            r"\b(add|added|adds|write|wrote|include|included|update|updated|cover|covered|new|ensure|ensured|there are)\b.*\btests?(\(s\))?(\b|\s|$)|\btests?\b.*\b(required|must|should be added)\b",
            text,
        ):
            return RuleResult(rule, NOT_CHECKABLE, "Read this rule and check it yourself.")
        tests = [f for f in change.files if _TEST_PATH.search(f)]
        if tests:
            return RuleResult(rule, PASSED, f"Your change touches tests: {', '.join(tests[:5])}")
        return RuleResult(rule, FAILED, "Your change has code but no test files.")
    if rule.kind == "changelog":
        if not change.files:
            return RuleResult(rule, NOT_CHECKABLE, "No changes found.")
        entries = [f for f in change.files if _CHANGELOG_PATH.search(f)]
        if entries:
            return RuleResult(rule, PASSED, f"Your change updates {', '.join(entries[:3])}.")
        return RuleResult(rule, FAILED, "Your change does not add a changelog entry.")
    if rule.kind == "style":
        if not lint_results:
            return RuleResult(rule, NOT_CHECKABLE, "No lint command could be run.")
        missing = [r.command for r in lint_results if not r.ok and _tool_missing(r)]
        if missing:
            return RuleResult(
                rule, NOT_CHECKABLE, f"The linter is not installed by the project's install step: {', '.join(missing)}"
            )
        failed = [r.command for r in lint_results if not r.ok]
        if failed:
            return RuleResult(rule, FAILED, f"These checks failed in the sandbox: {', '.join(failed)}")
        return RuleResult(
            rule, PASSED, f"Lint checks passed in the sandbox: {', '.join(r.command for r in lint_results)}"
        )
    if rule.kind == "pr_template":
        return RuleResult(rule, NOT_CHECKABLE, "Use `buddy draft-pr` to fill the template.")
    if rule.kind == "ai_policy":
        return RuleResult(rule, NOT_CHECKABLE, "Read this AI-use rule and follow it.")
    return RuleResult(rule, NOT_CHECKABLE, "Read this rule and check it yourself.")


def run_checks_in_sandbox(
    repo: Path,
    sandbox: Sandbox,
    progress: Callable[[str], None] | None = None,
    timeout: float = 900,
) -> tuple[list[RunResult], list[RunResult]]:
    """Install the project, then run its lint and test commands. Returns (lint results, all results)."""
    say = progress or (lambda _m: None)
    steps = choose_steps(find_setup_steps(repo))
    if not any(s.kind == "lint" for s in steps):
        # No lint command in the docs: use the one the linter's config implies, before the tests.
        tests_at = next((i for i, s in enumerate(steps) if s.kind == "test"), len(steps))
        steps[tests_at:tests_at] = lint_steps_from_config(repo)
    all_runs: list[RunResult] = []
    lint: list[RunResult] = []
    sandbox.start(repo)
    try:
        for step in steps:
            say(f"Running {step.command}")
            result = sandbox.run(step.command, timeout=timeout)
            all_runs.append(result)
            if step.kind == "lint":
                lint.append(result)
            if step.kind == "install" and not result.ok:
                say("An install step failed; run `buddy setup` first to fix the setup.")
                break
    finally:
        sandbox.stop()
    return lint, all_runs


def check_change(
    bundle: RulesBundle,
    change: Change,
    runs: list[RunResult] | None = None,
    lint_runs: list[RunResult] | None = None,
) -> CheckReport:
    report = CheckReport(change=change, runs=runs or [], ai_policy=bundle.ai_policy)
    for rule in bundle.rules:
        report.results.append(check_rule(rule, change, lint_runs or []))
    return report
