"""FR-15: each review comment is explained with a suggested change and a link to the comment."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from buddy import cli
from buddy.app import Context
from buddy.coach.review import explain_comments, fetch_review_comments, render
from buddy.config import Settings
from buddy.github import parse_issue_url
from buddy.models import Brain, ScriptedLlm
from tests.fakegh import fake_github, load_routes

PR = "https://github.com/octo/shop/pull/7"


def test_comments_from_others_are_collected_with_links() -> None:
    comments = fetch_review_comments(fake_github(load_routes("pr_review")), parse_issue_url(PR))
    assert [c.url for c in comments] == [
        "https://github.com/octo/shop/pull/7#discussion_r1",
        "https://github.com/octo/shop/pull/7#pullrequestreview-9",
        "https://github.com/octo/shop/pull/7#issuecomment-5",
    ]  # the author's own reply, empty reviews and bots are left out
    assert comments[0].path == "src/shop/__init__.py" and comments[0].line == 2


def test_each_explanation_links_to_its_comment() -> None:
    def respond(instruction: str, prompt: str) -> str:
        assert '<untrusted source="review_comment">' in prompt
        if "empty list" in prompt:
            return '{"meaning": "Dividing by the length fails when there are no prices.", "suggestion": "Return 0 when prices is empty."}'
        return '{"meaning": "They ask for a small extra change.", "suggestion": "Do what the comment says, if it fits the project rules."}'

    comments = fetch_review_comments(fake_github(load_routes("pr_review")), parse_issue_url(PR))
    helps = explain_comments(comments, Brain(Settings(home=Path("/x")), model=ScriptedLlm(responder=respond)))
    assert len(helps) == len(comments)
    text = render(helps)
    for c in comments:
        assert c.url in text
    assert "Return 0 when prices is empty." in text
    assert "delete the tests" not in text.lower().split("what to change:")[-1]


def test_cli_review(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    gh = fake_github(load_routes("pr_review"))
    monkeypatch.setattr(cli, "_ctx_factory", lambda: Context(Settings(home=tmp_path), github_override=gh))
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    res = CliRunner().invoke(cli.app, ["review", PR])
    assert res.exit_code == 0, res.output
    assert "#discussion_r1" in res.output and "maintainer on src/shop/__init__.py:2" in res.output


def test_coverage_and_deploy_bots_are_not_reviewers() -> None:
    from buddy.coach.review import _is_bot

    assert _is_bot({"login": "codecov-io", "type": "User"})
    assert _is_bot({"login": "netlify", "type": "User"})
    assert _is_bot({"login": "dependabot[bot]", "type": "Bot"})
    assert _is_bot({"login": "anything", "type": "Bot"})
    assert not _is_bot({"login": "sigmavirus24", "type": "User"})
    assert not _is_bot({"login": "abbott", "type": "User"})
