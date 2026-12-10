"""FR-07: setup steps are found in docs, package files, Makefile and CI, each citing file and line."""

from __future__ import annotations

from pathlib import Path

from buddy.setup.reader import classify, detect_image, find_setup_steps, from_ci, is_setup_command
from tests.conftest import PROJECTS


def _assert_cites_are_real(repo: Path) -> None:
    for step in find_setup_steps(repo):
        lines = (repo / step.source).read_text().splitlines()
        assert 1 <= step.line <= len(lines), step
        if step.source.endswith((".md", ".yml", ".yaml")) or step.source == "Makefile":
            first_word = step.command.split()[-1] if step.source == "Makefile" else step.command.split()[0]
            assert first_word in lines[step.line - 1], (step, lines[step.line - 1])


def test_every_step_cites_a_real_file_and_line_in_all_samples() -> None:
    for project in PROJECTS.iterdir():
        if project.is_dir():
            assert find_setup_steps(project), project.name
            _assert_cites_are_real(project)


def test_reads_all_five_kinds_of_source(make_repo) -> None:
    repo = make_repo(
        {
            "README.md": "# App\n\n## Installation\n\n```bash\n$ pip install -e .\n```\n\n## Usage\n\n```bash\npython app.py --serve\n```\n",
            "CONTRIBUTING.md": "# Contributing\n\nRun the linters:\n\n```sh\nruff check . && \\\n  mypy src\n```\n",
            "Makefile": "install:\n\tpip install -e .\n\ntest:\n\tpytest\n\n.PHONY: install\n",
            "package.json": '{\n  "scripts": {\n    "lint": "eslint .",\n    "test": "jest"\n  },\n  "devDependencies": {}\n}\n',
            "package-lock.json": "{}",
            ".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      - uses: actions/checkout@v4\n      - run: pip install tox\n      - name: tests\n        run: |\n          tox -e py312\n          echo ${{ matrix.x }}\n",
        }
    )
    steps = find_setup_steps(repo)
    by_source = {(s.command, s.cite) for s in steps}
    assert ("pip install -e .", "README.md:6") in by_source
    assert ("ruff check .", "CONTRIBUTING.md:6") in by_source
    assert ("mypy src", "CONTRIBUTING.md:6") in by_source
    assert ("make test", "Makefile:4") in by_source
    assert ("npm ci", "package.json:6") in by_source
    assert ("npm test", "package.json:4") in by_source
    assert ("pip install tox", ".github/workflows/ci.yml:5") in by_source
    assert ("tox -e py312", ".github/workflows/ci.yml:8") in by_source
    # Prose under "Usage", CI expressions and duplicates are left out.
    assert all("app.py" not in s.command and "${{" not in s.command for s in steps)
    assert len({s.command for s in steps}) == len(steps)
    # Install steps come before tests.
    kinds = [s.kind for s in steps]
    assert kinds.index("install") < kinds.index("test")


def test_host_only_and_placeholder_commands_are_skipped() -> None:
    assert not is_setup_command("git clone https://github.com/x/y")
    assert not is_setup_command("cd y")
    assert not is_setup_command("sudo apt-get install make")
    assert not is_setup_command("brew install node")
    assert not is_setup_command("pip install <your-package>")
    assert is_setup_command("CI=1 npm test")


def test_console_blocks_keep_only_prompt_lines(make_repo) -> None:
    repo = make_repo(
        {
            "README.md": "## Setup\n\n```console\n$ pip install -r requirements.txt\nCollecting x\npip install fake-output-line\n```\n",
            "requirements.txt": "pytest\n",
        }
    )
    assert [s.command for s in find_setup_steps(repo)] == ["pip install -r requirements.txt"]


def test_classify_and_image() -> None:
    assert classify("pip install pytest") == "install"
    assert classify("python -m pytest -q") == "test"
    assert classify("npm run lint") == "lint"
    assert classify("npm run build") == "build"
    assert detect_image(PROJECTS / "node-lock-mismatch") == "node:22-slim"
    assert detect_image(PROJECTS / "py-missing-make") == "python:3.12-slim"


def test_user_install_of_the_project_itself_is_not_a_setup_step(make_repo) -> None:
    # Like psf/requests: the README tells users to install the published package.
    repo = make_repo(
        {
            "README.md": "## Install\n\n```console\n$ python -m pip install requests\n```\n",
            "pyproject.toml": '[project]\nname = "requests"\n\n[project.optional-dependencies]\ndev = ["pytest"]\n',
            "requirements-dev.txt": "pytest\n",
            "tests/test_x.py": "def test_x():\n    pass\n",
        }
    )
    commands = [s.command for s in find_setup_steps(repo)]
    assert "python -m pip install requests" not in commands
    assert 'pip install -e ".[dev]"' in commands and "pip install -r requirements-dev.txt" in commands


def test_npm_user_install_of_the_project_is_not_a_setup_step(make_repo) -> None:
    repo = make_repo(
        {
            "README.md": "```sh\nnpm install -g left-pad\n```\n",
            "package.json": '{"name": "left-pad", "scripts": {"test": "node test.js"}}',
        }
    )
    commands = [s.command for s in find_setup_steps(repo)]
    assert "npm install -g left-pad" not in commands and "npm install" in commands


def test_release_workflows_are_ignored(make_repo) -> None:
    repo = make_repo(
        {
            ".github/workflows/publish.yml": "jobs:\n  b:\n    steps:\n      - run: python -m build\n",
            ".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      - run: python -m pytest\n",
        }
    )
    sources = {s.source for s in find_setup_steps(repo)}
    assert sources == {".github/workflows/ci.yml"}


def test_steps_that_use_missing_files_are_skipped(make_repo) -> None:
    # Like Textualize/rich: the docs name a requirements.txt that the repository no longer has.
    repo = make_repo(
        {
            "CONTRIBUTING.md": "```sh\nuv sync\nuv pip install -r requirements.txt\npip install -r dev.txt\n```\n",
            "dev.txt": "x\n",
        }
    )
    assert [s.command for s in find_setup_steps(repo)] == ["uv sync", "pip install -r dev.txt"]


def test_docs_servers_and_special_test_modes_are_not_the_test_step(make_repo) -> None:
    from buddy.setup.helper import choose_steps

    # Like python-attrs/attrs and pallets/click.
    repo = make_repo(
        {
            "CONTRIBUTING.md": "```sh\ntox run -e docs-watch\ntox r -e stress\ntox r -e random\n```\n",
            "pyproject.toml": '[project]\nname = "x"\n\n[tool.pytest.ini_options]\naddopts = ""\n',
        }
    )
    tests = [s.command for s in choose_steps(find_setup_steps(repo)) if s.kind == "test"]
    assert tests == ["python -m pytest"]


def test_a_plain_test_runner_backs_up_a_tox_step_from_the_docs(make_repo) -> None:
    from buddy.setup.helper import choose_steps

    # Like tqdm/tqdm: CONTRIBUTING says tox, and pyproject configures pytest.
    repo = make_repo(
        {
            "CONTRIBUTING.md": "```sh\ntox --skip-missing-interpreters\n```\n",
            "pyproject.toml": '[project]\nname = "x"\n\n[tool.pytest.ini_options]\naddopts = ""\n',
        }
    )
    tests = [s.command for s in choose_steps(find_setup_steps(repo)) if s.kind == "test"]
    assert tests == ["tox --skip-missing-interpreters", "python -m pytest"]


def test_ci_commands_split_over_lines_are_joined(make_repo) -> None:
    wf = "jobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: |\n          python -m pytest -q \\\n            tests/unit\n          pytest -k fast\n"
    repo = make_repo({".github/workflows/ci.yml": wf})
    steps = [(s.command, s.line) for s in from_ci(repo)]
    assert steps == [("python -m pytest -q tests/unit", 6), ("pytest -k fast", 8)]


def test_mac_and_windows_only_workflows_are_skipped(make_repo) -> None:
    mac = "jobs:\n  b:\n    strategy:\n      matrix:\n        runner: [macos-13, macos-14]\n    runs-on: ${{ matrix.runner }}\n    steps:\n      - run: pytest\n"
    both = "jobs:\n  b:\n    strategy:\n      matrix:\n        os:\n          - ubuntu-latest\n          - windows-latest\n    runs-on: ${{ matrix.os }}\n    steps:\n      - run: pytest -x\n"
    repo = make_repo({".github/workflows/macos.yml": mac, ".github/workflows/ci.yml": both})
    assert [s.command for s in from_ci(repo)] == ["pytest -x"]


def test_a_tests_folder_without_package_files_gets_a_pytest_step(make_repo) -> None:
    repo = make_repo({"requirements.txt": "pyusb\n", "tests/test_app.py": "def test_x():\n    pass\n"})
    tests = [(s.command, s.cite) for s in find_setup_steps(repo) if s.kind == "test"]
    assert tests == [("python -m pytest", "tests/test_app.py:1")]
