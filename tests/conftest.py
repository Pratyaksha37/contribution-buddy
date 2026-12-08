from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from buddy.setup.sandbox import engine_available

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "fixtures" / "projects"

_DOCKER: bool | None = None


def docker_ok() -> bool:
    global _DOCKER
    if _DOCKER is None:
        _DOCKER = engine_available("docker")
    return _DOCKER


@pytest.fixture(autouse=True)
def _no_real_model_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests run offline: a developer's own API keys or model settings must not leak in."""
    for name in ("GROQ_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "BUDDY_MODEL", "BUDDY_FALLBACK_MODEL"):
        monkeypatch.delenv(name, raising=False)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    skip = pytest.mark.skip(reason="Docker is not running")
    for item in items:
        if "docker" in item.keywords and not docker_ok():
            item.add_marker(skip)


@pytest.fixture
def make_repo(tmp_path: Path) -> Callable[[dict[str, str]], Path]:
    def build(files: dict[str, str]) -> Path:
        root = tmp_path / "repo"
        for rel, text in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        root.mkdir(exist_ok=True)
        return root

    return build


@pytest.fixture
def sample(tmp_path: Path) -> Callable[[str], Path]:
    def copy(name: str) -> Path:
        dest = tmp_path / name
        shutil.copytree(PROJECTS / name, dest)
        return dest

    return copy


COACH_PROJECT = ROOT / "fixtures" / "coach-project"


def git(repo: Path, *args: str) -> str:
    import subprocess

    env = {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
        "PATH": "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
        "HOME": str(repo),
    }
    res = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, check=True)
    return res.stdout


@pytest.fixture
def coach_repo(tmp_path: Path) -> Path:
    """The coach sample project as a git repo: main has one commit, the 'fix' branch is the user's work."""
    repo = tmp_path / "shop"
    shutil.copytree(COACH_PROJECT, repo)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: initial")
    git(repo, "checkout", "-q", "-b", "fix")
    return repo
