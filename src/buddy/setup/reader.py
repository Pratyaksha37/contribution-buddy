"""FR-07: find setup steps in README, CONTRIBUTING, Makefile, package files and CI config.

Every step records the file and line it came from.
"""

from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass
from pathlib import Path

KINDS = ("install", "build", "lint", "test", "other")

# Commands a setup step may start with. Anything else in a code block is treated as prose or output.
_ALLOWED_TOOLS = {
    "pip",
    "pip3",
    "python",
    "python3",
    "uv",
    "poetry",
    "pdm",
    "hatch",
    "tox",
    "nox",
    "pytest",
    "make",
    "npm",
    "npx",
    "yarn",
    "pnpm",
    "node",
    "corepack",
    "bun",
    "cargo",
    "go",
    "pre-commit",
    "bundle",
    "gem",
    "rake",
    "mvn",
    "gradle",
    "./gradlew",
    "cmake",
    "ruff",
    "black",
    "flake8",
    "mypy",
    "eslint",
    "prettier",
    "jest",
    "apt-get",
    "./configure",
    "meson",
    "ninja",
    "pipenv",
}
# Tools that act on the host rather than the project; never run in the sandbox.
_HOST_ONLY = {"git", "cd", "brew", "docker", "docker-compose", "sudo", "open", "code", "export", "source", "conda"}

_SETUP_HEADING = re.compile(
    r"install|setup|set up|getting started|get started|develop|build|test|contribut|local|run|quick ?start|requirement",
    re.IGNORECASE,
)
_SHELL_LANGS = {"", "sh", "bash", "shell", "console", "zsh", "shell-session", "bash-session", "text"}
_MAKE_TARGET = re.compile(r"^([A-Za-z][\w.-]*)\s*:(?!=)")
_MAKE_SETUP_TARGETS = re.compile(
    r"^(install|setup|dev|develop|deps|bootstrap|init|build|test|tests|check|lint)([-_]\w+)?$"
)


@dataclass(frozen=True)
class Step:
    command: str
    source: str
    line: int
    kind: str

    @property
    def cite(self) -> str:
        return f"{self.source}:{self.line}"


_INSTALL_CMD = re.compile(
    r"^(\w+=\S+\s+)*(pip3?|python3? -m pip|uv pip|uv|poetry|pdm|pipenv|npm|yarn|pnpm|bun|apt-get|gem|bundle|corepack)"
    r"\s+(install|i|ci|add|sync|enable)\b"
)


def classify(command: str) -> str:
    c = command.lower()
    if _INSTALL_CMD.match(c):
        return "install"
    if re.search(
        r"\b(pytest|tox|nox|jest|vitest|mocha|unittest|go test|cargo test"
        r"|npm (run )?test|yarn test|pnpm test|make (test|tests|check))\b",
        c,
    ):
        return "test"
    if re.search(r"\b(lint|ruff|flake8|eslint|mypy|black --check|prettier --check|pre-commit run|make lint)\b", c):
        return "lint"
    if re.search(r"\b(install|sync|bootstrap|deps|npm ci|setup|develop|make dev|apt-get)\b", c) or re.search(
        r"\bpip\b.*-r\b", c
    ):
        return "install"
    if re.search(r"\b(build|compile|configure|cmake|meson)\b", c):
        return "build"
    return "other"


def _first_word(command: str) -> str:
    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()
    while parts and re.match(r"^\w+=", parts[0]):  # leading VAR=value
        parts = parts[1:]
    return parts[0] if parts else ""


def is_setup_command(command: str) -> bool:
    first = _first_word(command)
    if not first or first in _HOST_ONLY:
        return False
    if "${{" in command or ("<" in command and ">" in command and "<<" not in command):
        return False  # CI expressions or placeholders like <your-fork>
    return first in _ALLOWED_TOOLS or (first.startswith("./") and first[2:] in {"gradlew", "configure", "mvnw"})


def _clean(line: str) -> str:
    line = line.strip()
    line = re.sub(r"^(\$|>|%|#\s*\$)\s+", "", line)
    return line.strip()


def _read(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def from_markdown(repo: Path, rel: str, always: bool = False) -> list[Step]:
    lines = _read(repo / rel)
    steps: list[Step] = []
    heading = ""
    in_block = False
    block_lang = ""
    console = False
    pending: tuple[str, int] | None = None
    for no, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        fence = re.match(r"^(```|~~~)\s*([\w-]*)", stripped)
        if fence:
            if not in_block:
                in_block, block_lang = True, fence.group(2).lower()
                console = block_lang in {"console", "shell-session", "bash-session"}
            else:
                in_block, pending = False, None
            continue
        if not in_block:
            h = re.match(r"^#{1,6}\s+(.*)", stripped)
            if h:
                heading = h.group(1)
            continue
        if block_lang not in _SHELL_LANGS:
            continue
        if not (always or _SETUP_HEADING.search(heading)):
            continue
        if console and not re.match(r"^(\$|%)\s", stripped):
            continue
        text = _clean(raw)
        if pending is not None:
            text, start = pending[0] + " " + text, pending[1]
        else:
            start = no
        if text.endswith("\\"):
            pending = (text[:-1].strip(), start)
            continue
        pending = None
        if not text or text.startswith("#"):
            continue
        for part in re.split(r"\s*&&\s*", text):
            if is_setup_command(part):
                steps.append(Step(part, rel, start, classify(part)))
    return steps


def from_makefile(repo: Path) -> list[Step]:
    steps = []
    for no, raw in enumerate(_read(repo / "Makefile"), start=1):
        m = _MAKE_TARGET.match(raw)
        if m and _MAKE_SETUP_TARGETS.match(m.group(1)) and not m.group(1).startswith("."):
            cmd = f"make {m.group(1)}"
            steps.append(Step(cmd, "Makefile", no, classify(cmd)))
    return steps


def _line_of(lines: list[str], pattern: str) -> int:
    rx = re.compile(pattern)
    for no, raw in enumerate(lines, start=1):
        if rx.search(raw):
            return no
    return 1


def from_package_json(repo: Path) -> list[Step]:
    path = repo / "package.json"
    if not path.exists():
        return []
    lines = _read(path)
    try:
        data = json.loads("\n".join(lines))
    except json.JSONDecodeError:
        return []
    if (repo / "pnpm-lock.yaml").exists():
        install = "pnpm install --frozen-lockfile"
    elif (repo / "yarn.lock").exists():
        install = "yarn install --frozen-lockfile"
    elif (repo / "package-lock.json").exists():
        install = "npm ci"
    else:
        install = "npm install"
    runner = install.split()[0]
    steps = [Step(install, "package.json", _line_of(lines, r'"(dev)?[dD]ependencies"'), "install")]
    scripts = data.get("scripts") or {}
    for name in ("build", "lint", "test"):
        if name in scripts:
            cmd = f"{runner} test" if name == "test" else f"{runner} run {name}"
            steps.append(
                Step(
                    cmd,
                    "package.json",
                    _line_of(lines, rf'"{name}"\s*:'),
                    classify(cmd) if name != "build" else "build",
                )
            )
    return steps


def lint_steps_from_config(repo: Path) -> list[Step]:
    """Lint commands implied by a linter's config, for projects whose docs do not name one."""
    py = repo / "pyproject.toml"
    lines = _read(py) if py.exists() else []
    if any(re.match(r"\[tool\.ruff", ln) for ln in lines):
        line = _line_of(lines, r"\[tool\.ruff")
        return [
            Step("ruff check .", "pyproject.toml", line, "lint"),
            Step("ruff format --check .", "pyproject.toml", line, "lint"),
        ]
    for name in ("ruff.toml", ".ruff.toml"):
        if (repo / name).exists():
            return [Step("ruff check .", name, 1, "lint"), Step("ruff format --check .", name, 1, "lint")]
    return []


def from_python_files(repo: Path) -> list[Step]:
    steps: list[Step] = []
    py = repo / "pyproject.toml"
    if py.exists():
        lines = _read(py)
        text = "\n".join(lines)
        if "[tool.poetry]" in text and "[project]" not in text:
            steps.append(Step("pip install poetry", "pyproject.toml", _line_of(lines, r"\[tool\.poetry\]"), "install"))
            steps.append(Step("poetry install", "pyproject.toml", _line_of(lines, r"\[tool\.poetry\]"), "install"))
        elif "[project]" in text or "[build-system]" in text:
            extra = None
            m = re.search(r"\[project\.optional-dependencies\](.*?)(\n\[|\Z)", text, re.DOTALL)
            if m:
                for name in ("dev", "test", "tests", "testing"):
                    if re.search(rf"^\s*{name}\s*=", m.group(1), re.MULTILINE):
                        extra = name
                        break
            cmd = f'pip install -e ".[{extra}]"' if extra else "pip install -e ."
            line = _line_of(lines, rf"^\s*{extra}\s*=") if extra else _line_of(lines, r"\[project\]")
            steps.append(Step(cmd, "pyproject.toml", line, "install"))
            groups = re.search(r"\[dependency-groups\](.*?)(\n\[|\Z)", text, re.DOTALL)
            if groups and not extra and re.search(r"^\s*dev\s*=", groups.group(1), re.MULTILINE):
                steps.append(
                    Step(
                        "pip install --group dev",
                        "pyproject.toml",
                        _line_of(lines, r"\[dependency-groups\]"),
                        "install",
                    )
                )
        if "[tool.pytest" in text or (repo / "tests").is_dir() or (repo / "test").is_dir():
            steps.append(Step("python -m pytest", "pyproject.toml", _line_of(lines, r"\[tool\.pytest"), "test"))
    elif (repo / "setup.py").exists():
        steps.append(Step("pip install -e .", "setup.py", 1, "install"))
        if (repo / "tests").is_dir():
            steps.append(Step("python -m pytest", "setup.py", 1, "test"))
    else:
        # No package file, but a folder of pytest-style tests (like many small apps).
        tests = sorted(repo.glob("test*/test_*.py"))
        if tests:
            steps.append(Step("python -m pytest", tests[0].relative_to(repo).as_posix(), 1, "test"))
    for req in sorted(repo.glob("requirements*.txt")):
        steps.append(Step(f"pip install -r {req.name}", req.name, 1, "install"))
    return steps


_RELEASE_WORKFLOW = re.compile(r"(publish|release|deploy|pages)", re.IGNORECASE)


_RUNNER = re.compile(r"\b(ubuntu|linux|macos|windows)(-[\w.]+)?\b", re.IGNORECASE)


def _runs_only_on_mac_or_windows(lines: list[str]) -> bool:
    """True when every runner the workflow names is macOS or Windows (including matrix lists)."""
    runners: set[str] = set()
    for line in lines:
        if re.match(r"^\s*(-\s+)?(runs-on|runner|os|platform)s?\s*:", line) or re.match(r"^\s*-\s+[\w.-]+\s*$", line):
            runners |= {m.group(1).lower() for m in _RUNNER.finditer(line.split("#")[0])}
    return bool(runners) and not runners & {"ubuntu", "linux"}


def from_ci(repo: Path) -> list[Step]:
    steps: list[Step] = []
    wf_dir = repo / ".github" / "workflows"
    if not wf_dir.is_dir():
        return steps
    for wf in sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml"))):
        if _RELEASE_WORKFLOW.search(wf.stem):
            continue  # publishing a release is not part of a contributor's setup
        rel = wf.relative_to(repo).as_posix()
        lines = _read(wf)
        if _runs_only_on_mac_or_windows(lines):
            continue  # the sandbox is Linux, so these steps cannot run there
        i = 0
        while i < len(lines):
            m = re.match(r"^(\s*)(?:-\s+)?run:\s*(.*)$", lines[i])
            if not m:
                i += 1
                continue
            indent = len(m.group(1))
            value = m.group(2).strip()
            if value in ("|", ">", "|-", ">-"):
                i += 1
                start, parts = 0, []
                while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent):
                    text = lines[i].strip()
                    if text:
                        start = start or i + 1
                        if text.endswith("\\"):  # the command goes on on the next line
                            parts.append(text[:-1].strip())
                            i += 1
                            continue
                        cmd = " ".join([*parts, text])
                        if is_setup_command(cmd):
                            steps.append(Step(cmd, rel, start, classify(cmd)))
                    start, parts = 0, []
                    i += 1
                continue
            cmd = value.strip("'\"")
            for part in re.split(r"\s*&&\s*", cmd):
                if is_setup_command(part):
                    steps.append(Step(part, rel, i + 1, classify(part)))
            i += 1
    return steps


def markdown_sources(repo: Path) -> list[tuple[str, bool]]:
    """Markdown files to read, with whether every shell block counts (CONTRIBUTING-like files)."""
    found: list[tuple[str, bool]] = []
    for folder in ("", ".github/", "docs/"):
        for pattern in ("CONTRIBUTING*", "contributing*", "DEVELOPMENT*", "HACKING*"):
            for p in sorted(repo.glob(folder + pattern)):
                if p.suffix.lower() in (".md", ".rst", ".txt", "") and p.is_file():
                    found.append((p.relative_to(repo).as_posix(), True))
    for p in sorted(repo.glob("README*")):
        if p.is_file():
            found.append((p.relative_to(repo).as_posix(), False))
    seen: set[str] = set()
    return [(f, a) for f, a in found if not (f in seen or seen.add(f))]  # type: ignore[func-returns-value]


def _norm(command: str) -> str:
    c = re.sub(r"\s+", " ", command.strip())
    c = re.sub(r"^python3 ", "python ", c)
    c = re.sub(r"^pip3 ", "pip ", c)
    return c.replace("'", '"')


def project_names(repo: Path) -> set[str]:
    """The project's own package names, from pyproject.toml, setup.py and package.json."""
    names: set[str] = set()
    py = repo / "pyproject.toml"
    if py.exists():
        m = re.search(r"^\[project\][^\[]*?^name\s*=\s*[\"']([^\"']+)", py.read_text(errors="replace"), re.M | re.S)
        if m:
            names.add(m.group(1))
    setup = repo / "setup.py"
    if setup.exists():
        m = re.search(r"\bname\s*=\s*[\"']([^\"']+)", setup.read_text(errors="replace"))
        if m:
            names.add(m.group(1))
    pkg = repo / "package.json"
    if pkg.exists():
        try:
            name = json.loads(pkg.read_text(errors="replace")).get("name")
        except (ValueError, AttributeError):
            name = None
        if isinstance(name, str):
            names.add(name)
    return {n.lower().replace("_", "-") for n in names}


def installs_published_package(command: str, names: set[str]) -> bool:
    """True for "pip install <this project>": the user install from a registry, not a contributor setup."""
    m = re.match(
        r"^(?:python3?\s+-m\s+)?pip3?\s+install\s+(?:-U\s+|--upgrade\s+|--user\s+)*[\"']?([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?(?:[<>=~!].*)?[\"']?$",
        command.strip(),
    ) or re.match(
        r"^(?:npm\s+(?:install|i)|yarn\s+add|pnpm\s+add)\s+(?:-g\s+|--global\s+|-D\s+)*(@?[\w./-]+)$", command.strip()
    )
    return m is not None and m.group(1).lower().replace("_", "-") in names


def _uses_missing_file(repo: Path, command: str) -> bool:
    """`pip install -r X` where X is not in the repository (docs often name files that were removed)."""
    for m in re.finditer(r"(?:^|\s)(?:-r|--requirement|-c|--constraint)\s+([^\s;&|]+)", command):
        name = m.group(1).strip("'\"")
        if "$" not in name and "://" not in name and not (repo / name).exists():
            return True
    return False


def find_setup_steps(repo: Path) -> list[Step]:
    """All setup steps, docs first, ordered install -> build -> lint -> test, without duplicates."""
    gathered: list[Step] = []
    for rel, always in markdown_sources(repo):
        gathered += from_markdown(repo, rel, always=always)
    gathered += from_python_files(repo)
    gathered += from_package_json(repo)
    gathered += from_makefile(repo)
    gathered += from_ci(repo)
    own = project_names(repo)
    gathered = [s for s in gathered if not installs_published_package(s.command, own)]
    gathered = [s for s in gathered if not _uses_missing_file(repo, s.command)]
    seen: set[str] = set()
    unique: list[Step] = []
    for step in gathered:
        key = _norm(step.command)
        if key in seen:
            continue
        seen.add(key)
        unique.append(step)
    order = {k: i for i, k in enumerate(KINDS)}
    return sorted(unique, key=lambda s: order.get(s.kind, len(KINDS)))  # stable within a kind


def detect_image(repo: Path) -> str:
    """Pick a sandbox image for the project's main language."""
    python_files = list(repo.glob("*.py")) + list(repo.glob("tests/*.py")) + list(repo.glob("src/*/*.py"))
    if (
        (repo / "pyproject.toml").exists()
        or (repo / "setup.py").exists()
        or list(repo.glob("requirements*.txt"))
        or (python_files and not (repo / "package.json").exists())
    ):
        version = "3.12"
        pv = repo / ".python-version"
        if pv.exists():
            m = re.match(r"(3\.\d+)", pv.read_text().strip())
            if m:
                version = m.group(1)
        return f"python:{version}-slim"
    if (repo / "package.json").exists():
        version = "22"
        nv = repo / ".nvmrc"
        if nv.exists():
            m = re.match(r"v?(\d+)", nv.read_text().strip())
            if m:
                version = m.group(1)
        return f"node:{version}-slim"
    if (repo / "go.mod").exists():
        return "golang:1.23"
    if (repo / "Cargo.toml").exists():
        return "rust:1"
    return "ubuntu:24.04"
