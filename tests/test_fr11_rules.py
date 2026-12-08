"""FR-11: the project's rules are read, each citing its source file and line."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from buddy import cli
from buddy.coach.rules import classify_rule, find_rules
from tests.conftest import COACH_PROJECT


def test_rules_cover_every_kind_and_cite_real_lines() -> None:
    bundle = find_rules(COACH_PROJECT)
    kinds = {r.kind for r in bundle.rules}
    assert {"ai_policy", "commit_format", "dco", "tests", "changelog", "style", "pr_template"} <= kinds
    for rule in bundle.rules:
        lines = (COACH_PROJECT / rule.source).read_text().splitlines()
        assert 1 <= rule.line <= len(lines), rule
        if rule.source.endswith(".md") and rule.kind != "pr_template":
            words = rule.text.split()[:3]
            assert all(w.strip("`*_[]") in lines[rule.line - 1] for w in words), (rule, lines[rule.line - 1])


def test_specific_rules_and_sources() -> None:
    bundle = find_rules(COACH_PROJECT)
    cites = {(r.kind, r.cite) for r in bundle.rules}
    assert ("tests", "CONTRIBUTING.md:7") in cites
    assert ("changelog", "CONTRIBUTING.md:8") in cites
    assert ("commit_format", "CONTRIBUTING.md:9") in cites
    assert ("dco", "CONTRIBUTING.md:10") in cites
    assert ("style", "CONTRIBUTING.md:11") in cites
    assert ("ai_policy", "CONTRIBUTING.md:16") in cites
    assert ("pr_template", ".github/PULL_REQUEST_TEMPLATE.md:1") in cites
    assert ("style", "pyproject.toml:16") in cites
    assert bundle.pr_template and "## Checklist" in bundle.pr_template
    assert not any("Be kind" in r.text for r in bundle.rules if r.kind != "other")
    assert bundle.rules[0].kind == "ai_policy"  # shown first


def test_ai_policy_in_readme_and_commitlint(make_repo) -> None:
    repo = make_repo(
        {
            "README.md": "# x\n\nWe do not accept AI-generated contributions.\n",
            "commitlint.config.js": "module.exports = {extends: ['@commitlint/config-conventional']};\n",
            ".github/PULL_REQUEST_TEMPLATE/default.md": "## What\n",
        }
    )
    bundle = find_rules(repo)
    assert [r.cite for r in bundle.ai_policy] == ["README.md:3"]
    assert any(r.kind == "commit_format" and r.source == "commitlint.config.js" for r in bundle.rules)
    assert bundle.pr_template_source == ".github/PULL_REQUEST_TEMPLATE/default.md"


def test_no_rules(tmp_path: Path) -> None:
    assert find_rules(tmp_path).rules == []


def test_classify() -> None:
    assert classify_rule("Please use Copilot responsibly") == "ai_policy"
    assert classify_rule("Commit messages should be in imperative mood") == "commit_format"
    assert classify_rule("Please run black before committing") == "style"


def test_cli_rules_shows_ai_policy_first() -> None:
    res = CliRunner().invoke(cli.app, ["rules", str(COACH_PROJECT)])
    assert res.exit_code == 0, res.output
    assert res.output.index("rules about AI tools") < res.output.index("[tests]")
    assert "(CONTRIBUTING.md:7)" in res.output
