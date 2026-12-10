"""FR-12: the change is checked against the rules; each rule is passed, failed or not checkable."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from buddy import cli
from buddy.coach.changes import read_change
from buddy.coach.check import FAILED, NOT_CHECKABLE, PASSED, check_change, run_checks_in_sandbox
from buddy.coach.rules import find_rules
from buddy.setup.sandbox import FakeSandbox
from tests.conftest import git


def _statuses(repo: Path, **kw: object) -> dict[str, str]:
    report = check_change(find_rules(repo), read_change(repo), **kw)  # type: ignore[arg-type]
    assert all(r.status in (PASSED, FAILED, NOT_CHECKABLE) for r in report.results)
    assert len(report.results) == len(find_rules(repo).rules)
    return {r.rule.kind: r.status for r in report.results if r.rule.source == "CONTRIBUTING.md"}


def test_a_change_that_breaks_the_rules(coach_repo: Path) -> None:
    (coach_repo / "src/shop/__init__.py").write_text("def total(prices):\n    return sum(prices) / len(prices)\n")
    git(coach_repo, "commit", "-qam", "Changed total")
    s = _statuses(coach_repo)
    assert s["tests"] == FAILED
    assert s["changelog"] == FAILED
    assert s["commit_format"] == FAILED
    assert s["dco"] == FAILED
    assert s["style"] == NOT_CHECKABLE  # nothing was run
    assert s["ai_policy"] == NOT_CHECKABLE


def test_a_change_that_follows_the_rules(coach_repo: Path) -> None:
    (coach_repo / "src/shop/__init__.py").write_text("def total(prices):\n    return sum(prices) if prices else 0\n")
    (coach_repo / "tests/test_empty.py").write_text(
        "from shop import total\n\n\ndef test_empty():\n    assert total([]) == 0\n"
    )
    (coach_repo / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n- Empty carts total 0.\n")
    git(coach_repo, "add", "-A")
    git(coach_repo, "commit", "-qs", "-m", "fix: handle empty carts")
    lint_ok = [FakeSandbox({"ruff check .": [(0, "All checks passed!")]}).run("ruff check .")]
    s = _statuses(coach_repo, lint_runs=lint_ok)
    assert s == {
        "tests": PASSED,
        "changelog": PASSED,
        "commit_format": PASSED,
        "dco": PASSED,
        "style": PASSED,
        "ai_policy": NOT_CHECKABLE,
    }


def test_uncommitted_work_is_seen_but_commit_rules_wait(coach_repo: Path) -> None:
    (coach_repo / "src/shop/extra.py").write_text("X = 1\n")
    change = read_change(coach_repo)
    assert change.files == ["src/shop/extra.py"] and change.commits == []
    s = _statuses(coach_repo)
    assert s["commit_format"] == NOT_CHECKABLE and s["dco"] == NOT_CHECKABLE and s["tests"] == FAILED


def test_lint_and_tests_run_in_sandbox(coach_repo: Path) -> None:
    sb = FakeSandbox({"python -m pytest": [(1, "E   AssertionError\n1 failed")]})
    lint, runs = run_checks_in_sandbox(coach_repo, sb)
    # The docs name no lint command, so the Ruff config in pyproject.toml supplies it.
    assert [r.command for r in runs] == [
        'pip install -e ".[dev]"',
        "ruff check .",
        "ruff format --check .",
        "python -m pytest",
    ]
    assert [r.command for r in lint] == ["ruff check .", "ruff format --check ."] and not runs[-1].ok


def test_lint_results_decide_the_style_rule(coach_repo: Path) -> None:
    (coach_repo / "src/shop/__init__.py").write_text("def total(p):\n    return 0\n")
    git(coach_repo, "commit", "-qam", "wip")
    ok = run_checks_in_sandbox(coach_repo, FakeSandbox({}))[0]
    assert _statuses(coach_repo, lint_runs=ok)["style"] == PASSED
    bad = run_checks_in_sandbox(coach_repo, FakeSandbox({"ruff format --check .": [(1, "Would reformat: x.py")]}))[0]
    assert _statuses(coach_repo, lint_runs=bad)["style"] == FAILED
    gone = run_checks_in_sandbox(coach_repo, FakeSandbox({"ruff check .": [(127, "sh: 1: ruff: not found")]}))[0]
    assert _statuses(coach_repo, lint_runs=gone)["style"] == NOT_CHECKABLE


def test_template_checkbox_for_tests_is_checked_too(coach_repo: Path) -> None:
    (coach_repo / "src/shop/__init__.py").write_text("def total(p):\n    return 0\n")
    git(coach_repo, "commit", "-qam", "wip")
    report = check_change(find_rules(coach_repo), read_change(coach_repo))
    box = next(r for r in report.results if r.rule.text == "I added tests")
    assert box.status == FAILED


def test_cli_check_reports_and_drafts(coach_repo: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BUDDY_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (coach_repo / "src/shop/__init__.py").write_text("def total(p):\n    return 0\n")
    git(coach_repo, "commit", "-qam", "wip")
    res = CliRunner().invoke(cli.app, ["check", str(coach_repo), "--no-run"])
    assert res.exit_code == 1  # rules failed
    out = res.output
    assert out.index("rules about AI tools") < out.index("Rules:")
    assert "[FAIL] Every pull request must include tests" in out
    assert "to check yourself" in out and "Draft PR description" in out and "## Summary" in out


@pytest.mark.docker
def test_cli_check_runs_tests_in_docker_and_explains_failures(
    coach_repo: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("BUDDY_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (coach_repo / "src/shop/__init__.py").write_text("def total(prices):\n    return sum(prices) / len(prices)\n")
    (coach_repo / "tests/test_empty.py").write_text(
        "from shop import total\n\n\ndef test_empty():\n    assert total([]) == 0\n"
    )
    git(coach_repo, "add", "-A")
    git(coach_repo, "commit", "-qs", "-m", "fix: average")
    res = CliRunner().invoke(cli.app, ["check", str(coach_repo), "--yes", "--timeout", "300"])
    assert res.exit_code == 1, res.output
    assert "`python -m pytest` failed:" in res.output
    assert "ZeroDivisionError: division by zero" in res.output
    assert "[PASS] Every pull request must include tests" in res.output
    assert "Sandbox runs:" in res.output and "[PASS] ruff check ." in res.output
    assert "[FAIL] python -m pytest" in res.output


def test_template_wording_with_tests_in_brackets_is_checked() -> None:
    from buddy.coach.changes import Change
    from buddy.coach.check import check_rule
    from buddy.coach.rules import Rule

    rule = Rule("tests", "ensured there are test(s) validating the fix", ".github/PULL_REQUEST_TEMPLATE.md", 8)
    change = Change(base="abc", files=["src/tox/config.py"], commits=[])
    assert check_rule(rule, change, []).status == FAILED
