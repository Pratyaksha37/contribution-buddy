"""FR-01: a skills profile from questions or a public GitHub profile, saved locally and editable; no email stored."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from buddy import cli
from buddy.finder import profile as prof
from buddy.store import Store
from tests.fakegh import fake_github

REPOS = [
    {
        "name": "bot",
        "fork": False,
        "language": "Python",
        "topics": ["cli", "discord"],
        "owner": {"login": "ada", "email": "ada@example.com"},
    },
    {"name": "site", "fork": False, "language": "JavaScript", "topics": ["web"]},
    {"name": "tool", "fork": False, "language": "Python", "topics": ["cli"]},
    {"name": "forked", "fork": True, "language": "Rust", "topics": ["systems"]},
]


def test_profile_from_github_uses_own_public_repos_only(tmp_path: Path) -> None:
    gh = fake_github({"/users/ada/repos": REPOS})
    p = prof.from_github(gh, "ada")
    assert p.languages == ["Python", "JavaScript"] and "Rust" not in p.languages
    assert p.interests[0] == "cli" and p.github_login == "ada"
    store = Store(tmp_path / "b.db")
    prof.save(store, p)
    store.close()
    raw = (tmp_path / "b.db").read_bytes()
    assert b"@example.com" not in raw and b"email" not in raw


def test_profile_is_saved_and_editable(tmp_path: Path) -> None:
    store = Store(tmp_path / "b.db")
    prof.save(store, prof.Profile(["Python"], "beginner", ["Testing"]))
    loaded = prof.load(store)
    assert loaded == prof.Profile(["Python"], "beginner", ["testing"])
    edited = prof.edit(loaded, languages=["Go", "go", "Python"], experience="some")
    prof.save(store, edited)
    assert prof.load(store) == prof.Profile(["Go", "Python"], "some", ["testing"])
    with pytest.raises(ValueError):
        prof.edit(edited, email="x@y.z")
    with pytest.raises(ValueError):
        prof.Profile(experience="wizard")


def test_cli_profile_by_questions_then_edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUDDY_HOME", str(tmp_path))
    runner = CliRunner()
    res = runner.invoke(cli.app, ["profile"], input="Python, TypeScript\nbeginner\ncli\n")
    assert res.exit_code == 0, res.output
    assert "Languages:  Python, TypeScript" in res.output
    res = runner.invoke(cli.app, ["profile", "--interests", "docs, testing"])
    assert "Interests:  docs, testing" in res.output and "Languages:  Python, TypeScript" in res.output
    res = runner.invoke(cli.app, ["profile", "--show"])
    assert "Experience: beginner" in res.output
