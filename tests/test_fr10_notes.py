"""FR-10: SETUP-NOTES.md lists steps that worked, steps that failed, and why; working steps re-run cleanly."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from buddy import cli
from buddy.setup.helper import setup_project
from buddy.setup.notes import render
from buddy.setup.sandbox import FakeSandbox
from tests.conftest import PROJECTS
from tests.test_fr09_fixer import fake_for


def _fake_factory(name: str, fresh_fail: set[str] | None = None):
    count = {"n": 0}

    def make(image: str) -> FakeSandbox:
        count["n"] += 1
        return fake_for(name, image, broken=fresh_fail if count["n"] > 1 else None)

    return make


def test_notes_have_working_and_failed_sections_with_reasons() -> None:
    report = setup_project(PROJECTS / "py-needs-database", _fake_factory("py-needs-database"), "python:3.12-slim")
    text = render(report)
    assert "## Steps that worked" in text and "## Steps that failed" in text
    assert "pip install pytest" in text.split("## Steps that failed")[0]
    failed = text.split("## Steps that failed")[1]
    assert "`python -m pytest` from `README.md:7`: failed" in failed
    assert "KeyError: 'DATABASE_URL'" in failed
    assert report.verified is True


def test_fixed_steps_show_the_commands_that_worked() -> None:
    report = setup_project(PROJECTS / "py-missing-make", _fake_factory("py-missing-make"), "python:3.12-slim")
    text = render(report)
    worked = text.split("## Steps that failed")[0]
    assert "apt-get install -y -qq make\nmake install" in worked
    assert "(fixed: The tool 'make' was not installed.)" in worked
    assert "re-run in a fresh sandbox and passed" in text


def test_steps_that_fail_in_a_fresh_sandbox_are_moved_to_failed() -> None:
    report = setup_project(
        PROJECTS / "py-missing-pytest", _fake_factory("py-missing-pytest", {"pip install -e ."}), "python:3.12-slim"
    )
    assert report.verified is False
    statuses = {o.step.command: o.status for o in report.outcomes}
    assert statuses["pip install -e ."] == "failed"
    assert "fresh sandbox" in render(report)


def test_no_steps_found_is_reported(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Nothing here\n")
    report = setup_project(tmp_path, lambda img: FakeSandbox(), "ubuntu:24.04")
    assert "No setup steps were found" in render(report)


@pytest.mark.docker
def test_cli_setup_writes_notes_and_working_steps_rerun_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BUDDY_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    project = tmp_path / "proj"
    shutil.copytree(PROJECTS / "py-missing-make", project)
    res = CliRunner().invoke(cli.app, ["setup", str(project), "--yes", "--timeout", "300"])
    assert res.exit_code == 0, res.output
    notes = (project / "SETUP-NOTES.md").read_text()
    assert "re-run in a fresh sandbox and passed" in notes
    assert "make install" in notes and "make test" in notes
    assert "2 of 2 steps worked; tests ran." in res.output
