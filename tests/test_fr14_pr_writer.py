"""FR-14: the draft PR description fills the template; every section is filled or marked for the user."""

from __future__ import annotations

from pathlib import Path

from buddy.coach.changes import read_change
from buddy.coach.pr_writer import USER_FILL, USER_TICK, draft_pr, parse_template
from buddy.coach.rules import find_pr_template
from buddy.config import Settings
from buddy.models import Brain, ScriptedLlm
from tests.conftest import COACH_PROJECT, git

TEMPLATE = find_pr_template(COACH_PROJECT)[1]  # type: ignore[index]


def _change(repo: Path):
    (repo / "src/shop/__init__.py").write_text("def total(prices):\n    return sum(prices) if prices else 0\n")
    git(repo, "commit", "-qam", "fix: handle empty carts")
    return read_change(repo)


def _sections_of(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.startswith("## ")]


def test_template_sections_are_parsed() -> None:
    titles = [s.title for s in parse_template(TEMPLATE)]
    assert titles == [
        "",
        "Summary",
        "Related issue",
        "How was this tested?",
        "Screenshots (if UI changes)",
        "Checklist",
    ]


def test_every_section_is_filled_or_marked(coach_repo: Path) -> None:
    answer = (
        '{"sections": {"Summary": "Makes total() return 0 for an empty cart instead of crashing.",'
        ' "Related issue": "Fixes #12", "How was this tested?": null, "Screenshots (if UI changes)": null,'
        ' "Checklist": "- [x] I added tests"}}'
    )
    llm = ScriptedLlm(responder=lambda i, p: answer)
    text = draft_pr(
        TEMPLATE, _change(coach_repo), Brain(Settings(home=Path("/x")), model=llm), "Crash on empty cart", 12
    )
    assert _sections_of(text) == _sections_of(TEMPLATE)
    blocks = text.split("## ")[1:]
    for block in blocks:
        body = block.split("\n", 1)[1]
        assert body.strip(), block  # filled, or holds a marker for the person
    assert "Makes total() return 0" in text
    assert text.count(USER_FILL) == 2  # testing and screenshots are left to the person
    assert "- [x]" not in text  # the buddy never ticks boxes
    assert "- [ ] I read CONTRIBUTING.md" in text
    assert USER_TICK in text.split("## Checklist")[1]
    assert '<untrusted source="the_person_s_diff">' in llm.calls[0][1]


def test_without_a_model_every_section_is_marked(coach_repo: Path) -> None:
    text = draft_pr(TEMPLATE, _change(coach_repo), None, issue_number=12)
    assert _sections_of(text) == _sections_of(TEMPLATE)
    assert text.count(USER_FILL) == 4 and "Fixes #12" in text


def test_default_template_when_project_has_none(coach_repo: Path) -> None:
    text = draft_pr(None, _change(coach_repo), None)
    assert _sections_of(text) == ["## What this changes", "## Why", "## How it was tested"]


def test_template_without_headings() -> None:
    sections = parse_template("Describe your change here.\n")
    assert [s.title for s in sections] == ["Description"]
