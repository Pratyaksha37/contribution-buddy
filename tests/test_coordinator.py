"""Coordinator: the ADK team hands work to specialists, tools need approval to run commands, `buddy start` works end to end."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any

import httpx
import pytest
from google.adk.runners import InMemoryRunner
from google.genai import types
from typer.testing import CliRunner

from buddy import cli
from buddy.agents import tools
from buddy.agents.team import build_team
from buddy.app import Context
from buddy.config import Settings
from buddy.models import ScriptedLlm
from tests.conftest import PROJECTS
from tests.fakegh import fake_github
from tests.test_fr09_fixer import fake_for


def _run(team: Any, text: str) -> list[tuple[str, str]]:
    async def go() -> list[tuple[str, str]]:
        runner = InMemoryRunner(agent=team, app_name="t")
        session = await runner.session_service.create_session(app_name="t", user_id="u")
        said = []
        msg = types.Content(role="user", parts=[types.Part(text=text)])
        async for ev in runner.run_async(user_id="u", session_id=session.id, new_message=msg):
            if ev.content and ev.content.parts:
                for p in ev.content.parts:
                    if p.text:
                        said.append((ev.author, p.text))
        await runner.close()
        return said

    return asyncio.run(go())


def test_coordinator_hands_setup_questions_to_the_setup_helper(tmp_path: Path) -> None:
    project = str(PROJECTS / "py-missing-make")

    def respond(instruction: str, prompt: str) -> Any:
        if "You are the coordinator" in instruction:
            return {"call": "transfer_to_agent", "args": {"agent_name": "setup_helper"}}
        if "Help the person set up a project" in instruction:
            if "[list_setup_steps returned]" not in prompt:
                return {"call": "list_setup_steps", "args": {"repo": project}}
            return "This project installs with `make install` (CONTRIBUTING.md:6) and tests with `make test`."
        return "unexpected agent"

    llm = ScriptedLlm(responder=respond)
    tools.configure(Context(Settings(home=tmp_path)), approve=lambda w, c: False)
    said = _run(build_team(llm), "How do I set up this project?")
    assert said[-1][0] == "setup_helper"
    assert "make install" in said[-1][1]
    tool_result = next(p for i, p in llm.calls if "[list_setup_steps returned]" in p)
    assert "CONTRIBUTING.md:6" in tool_result and "make install" in tool_result


def test_running_commands_needs_approval(tmp_path: Path) -> None:
    ctx = Context(Settings(home=tmp_path), sandbox_factory=lambda img: fake_for("py-missing-pytest", img))
    project = tmp_path / "proj"
    shutil.copytree(PROJECTS / "py-missing-pytest", project)
    asked: list[list[str]] = []

    tools.configure(ctx, approve=lambda what, cmds: asked.append(cmds) or False)
    assert tools.run_setup(str(project)) == {"error": "The person did not approve running the commands."}
    assert asked == [["pip install -e .", "python -m pytest"]]
    assert not (project / "SETUP-NOTES.md").exists()

    tools.configure(ctx, approve=lambda what, cmds: True)
    result = tools.run_setup(str(project))
    assert result["summary"] == "2 of 2 steps worked; tests ran."
    assert (project / "SETUP-NOTES.md").exists()


def test_adk_web_tools_use_adk_confirmation() -> None:
    team = build_team("gemini-flash-latest", confirm_in_adk=True)
    setup = next(a for a in team.sub_agents if a.name == "setup_helper")
    guarded = [t for t in setup.tools if getattr(t, "name", "") == "run_setup"]
    assert guarded and guarded[0]._require_confirmation is True


def test_tools_report_errors_instead_of_crashing(tmp_path: Path) -> None:
    tools.configure(Context(Settings(home=tmp_path)), approve=lambda w, c: False)
    assert "error" in tools.explain_review_comments("not a link")
    assert "error" in tools.find_issues_for_me()  # no profile yet


NOW_ISSUE = {
    "number": 3,
    "title": "Greeting should handle empty names",
    "html_url": "https://github.com/octo/greet/issues/3",
    "repository_url": "https://api.github.com/repos/octo/greet",
    "labels": [{"name": "good first issue"}],
    "created_at": "2026-12-06T00:00:00Z",
    "updated_at": "2026-12-07T00:00:00Z",
    "comments": 0,
    "assignees": [],
    "body": "hello('') returns 'Hello, !' in src/greet/__init__.py",
}
START_ROUTES = {
    "/search/issues": {"items": [NOW_ISSUE]},
    "/repos/octo/greet/pulls": [
        {"number": 2, "html_url": "https://github.com/octo/greet/pull/2", "merged_at": "2026-12-05T00:00:00Z"}
    ],
    "/repos/octo/greet/issues": [],
    "/repos/octo/greet/issues/3/timeline": [],
    "/repos/octo/greet/issues/3": NOW_ISSUE,
    "/repos/octo/greet": {"default_branch": "main"},
    "/repos/octo/greet/git/trees/main": {
        "tree": [{"path": "src/greet/__init__.py", "type": "blob"}, {"path": "README.md", "type": "blob"}]
    },
}


def test_buddy_start_walks_the_whole_journey(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[httpx.Request] = []
    gh = fake_github(START_ROUTES, requests)
    ctx = Context(
        Settings(home=tmp_path), github_override=gh, sandbox_factory=lambda img: fake_for("py-missing-pytest", img)
    )
    monkeypatch.setattr(cli, "_ctx_factory", lambda: ctx)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def fake_clone(url: str, dest_root: Path, **_: Any) -> Path:
        dest = dest_root / "octo" / "greet"
        shutil.copytree(PROJECTS / "py-missing-pytest", dest)
        return dest

    monkeypatch.setattr("buddy.setup.helper.clone_repo", fake_clone)
    answers = "Python\nbeginner\n\n1\ny\ny\n"
    res = CliRunner().invoke(cli.app, ["start"], input=answers)
    assert res.exit_code == 0, res.output
    out = res.output
    assert "Step 4 of 4" in out and "Greeting should handle empty names" in out
    assert "src/greet/__init__.py" in out  # related file from the explanation
    assert "2 of 2 steps worked; tests ran." in out
    assert "buddy check" in out and "Open the PR yourself" in out
    assert (tmp_path / "repos" / "octo" / "greet" / "SETUP-NOTES.md").exists()
    assert requests and all(r.method == "GET" for r in requests)  # never writes to GitHub


def test_buddy_chat_talks_to_the_coordinator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from buddy.models import Brain

    def respond(instruction: str, prompt: str) -> Any:
        if "You are the coordinator" in instruction:
            return "Are you looking for an issue, setting up a project, or getting a PR ready?"
        return "unexpected"

    brain = Brain(Settings(home=tmp_path), model=ScriptedLlm(responder=respond))
    monkeypatch.setattr(cli, "_ctx_factory", lambda: Context(Settings(home=tmp_path), brain_override=brain))
    res = CliRunner().invoke(cli.app, ["chat"], input="hello\nquit\n")
    assert res.exit_code == 0, res.output
    assert "coordinator> Are you looking for an issue" in res.output


def test_buddy_chat_keeps_going_when_the_model_is_busy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from buddy.models import Brain

    calls = {"n": 0}

    def respond(instruction: str, prompt: str) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("503 UNAVAILABLE. {'error': 'high demand'}")
        return "Back again. What are you working on?"

    brain = Brain(Settings(home=tmp_path), model=ScriptedLlm(responder=respond))
    monkeypatch.setattr(cli, "_ctx_factory", lambda: Context(Settings(home=tmp_path), brain_override=brain))
    res = CliRunner().invoke(cli.app, ["chat"], input="hello\nhello again\nquit\n")
    assert res.exit_code == 0, res.output
    assert "could not answer (503 UNAVAILABLE)" in res.output
    assert "coordinator> Back again" in res.output


def test_adk_web_entry_point_builds_the_team(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BUDDY_HOME", str(tmp_path))
    import importlib

    module = importlib.import_module("buddy.adk_apps.contribution_buddy.agent")
    assert module.root_agent.name == "coordinator"
    assert [a.name for a in module.root_agent.sub_agents] == ["issue_finder", "setup_helper", "pr_coach"]


def test_every_tool_works_on_sample_data(tmp_path: Path, coach_repo: Path) -> None:
    from buddy.finder import profile as prof
    from tests.conftest import git
    from tests.fakegh import load_routes
    from tests.test_fr06_explain_issue import ROUTES as EXPLAIN_ROUTES

    routes = {**START_ROUTES, **load_routes("pr_review"), **EXPLAIN_ROUTES}
    ctx = Context(
        Settings(home=tmp_path),
        github_override=fake_github(routes),
        sandbox_factory=lambda img: fake_for("py-missing-pytest", img),
    )
    tools.configure(ctx, approve=lambda w, c: True)
    assert tools.get_profile()["profile"] is None
    prof.save(ctx.store, prof.Profile(["Python"]))
    assert tools.get_profile()["profile"]["languages"] == ["Python"]
    found = tools.find_issues_for_me()
    assert found["issues"][0]["url"] == "https://github.com/octo/greet/issues/3"
    assert tools.check_if_taken("https://github.com/octo/greet/issues/3") == {"taken": False, "reasons": []}
    assert tools.explain_issue("https://github.com/octo/shop/issues/12")["files"]
    assert tools.list_setup_steps(str(PROJECTS / "py-missing-make"))["steps"][0]["source"] == "CONTRIBUTING.md:6"
    rules = tools.show_rules(str(coach_repo))
    assert rules["ai_policy"] and rules["rules"]
    (coach_repo / "src/shop/x.py").write_text("X = 1\n")
    git(coach_repo, "add", "-A")
    git(coach_repo, "commit", "-qm", "feat: x")
    checked = tools.check_my_change(str(coach_repo))
    assert checked["changed_files"] == ["src/shop/x.py"] and checked["results"]
    runs = tools.run_project_checks(str(coach_repo))["runs"]
    assert next(r["command"] for r in runs) == 'pip install -e ".[dev]"'
    assert "## Summary" in tools.draft_pr_description(str(coach_repo))["description"]
    review = tools.explain_review_comments("https://github.com/octo/shop/pull/7")
    assert next(c["link"] for c in review["comments"]).endswith("#discussion_r1")
