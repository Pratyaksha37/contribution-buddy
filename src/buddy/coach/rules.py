"""FR-11: read the project's rules (contributing guide, PR template, code style, commit format, AI-use policy).

Every rule records the file and line it came from.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

RULE_KINDS = ("ai_policy", "commit_format", "dco", "tests", "changelog", "style", "pr_template", "other")

_RULE_WORDS = re.compile(
    r"\b(must|should|please|required|require|make sure|ensure|don't|do not|never|always|need to|needs to|"
    r"has to|have to|is expected|are expected|only accept|we ask|remember to)\b",
    re.IGNORECASE,
)
_AI_WORDS = re.compile(
    r"\b(AI[- ](generated|assisted|tools?|written|authored|contributions?|policy)|generative AI|LLMs?|"
    r"large language models?|ChatGPT|Copilot|Claude|Gemini|machine[- ]generated|artificial intelligence)\b",
    re.IGNORECASE,
)
_PR_TEMPLATES = [
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/pull_request_template.md",
    "PULL_REQUEST_TEMPLATE.md",
    "pull_request_template.md",
    "docs/PULL_REQUEST_TEMPLATE.md",
    "docs/pull_request_template.md",
]
_STYLE_FILES = {
    ".editorconfig": "EditorConfig",
    ".prettierrc": "Prettier",
    ".prettierrc.json": "Prettier",
    ".prettierrc.yml": "Prettier",
    ".prettierrc.yaml": "Prettier",
    "prettier.config.js": "Prettier",
    ".eslintrc": "ESLint",
    ".eslintrc.js": "ESLint",
    ".eslintrc.json": "ESLint",
    ".eslintrc.cjs": "ESLint",
    ".eslintrc.yml": "ESLint",
    "eslint.config.js": "ESLint",
    "eslint.config.mjs": "ESLint",
    "ruff.toml": "Ruff",
    ".ruff.toml": "Ruff",
    ".flake8": "Flake8",
    ".pre-commit-config.yaml": "pre-commit hooks",
    ".clang-format": "clang-format",
    "rustfmt.toml": "rustfmt",
    ".rubocop.yml": "RuboCop",
}
_PYPROJECT_STYLE = {"ruff": "Ruff", "black": "Black", "isort": "isort", "flake8": "Flake8", "pylint": "Pylint"}
_COMMITLINT = (".commitlintrc", ".commitlintrc.json", ".commitlintrc.js", ".commitlintrc.yml", "commitlint.config.js")


@dataclass(frozen=True)
class Rule:
    kind: str
    text: str
    source: str
    line: int

    @property
    def cite(self) -> str:
        return f"{self.source}:{self.line}"


@dataclass
class RulesBundle:
    rules: list[Rule] = field(default_factory=list)
    pr_template: str | None = None
    pr_template_source: str | None = None

    def of_kind(self, kind: str) -> list[Rule]:
        return [r for r in self.rules if r.kind == kind]

    @property
    def ai_policy(self) -> list[Rule]:
        return self.of_kind("ai_policy")


def classify_rule(text: str) -> str:
    t = text.lower()
    if _AI_WORDS.search(text):
        return "ai_policy"
    if re.search(r"conventional commits?|commit messages?|commit (title|subject)|squash|imperative mood", t):
        return "commit_format"
    if re.search(r"signed-off-by|sign[- ]off|\bdco\b|developer certificate of origin", t):
        return "dco"
    if re.search(r"changelog|news fragment|changes\.rst|release notes?|newsfragment", t):
        return "changelog"
    if re.search(r"\btests?\b|test coverage|unit test", t):
        return "tests"
    if re.search(
        r"\b(style|format(ted|ting)?|lint(er|ing)?|black|prettier|ruff|flake8|eslint|pep ?8|type hints?)\b", t
    ):
        return "style"
    return "other"


def _plain(line: str) -> str:
    text = re.sub(r"^\s*([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?", "", line)
    text = re.sub(r"[*_`]{1,3}([^*_`]+)[*_`]{1,3}", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _read(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def contributing_files(repo: Path) -> list[str]:
    found = []
    for folder in ("", ".github/", "docs/"):
        for p in sorted(repo.glob(folder + "*")):
            name = p.name.lower()
            if p.is_file() and (name.startswith("contributing") or name in ("ai_policy.md", "ai-policy.md", "ai.md")):
                found.append(p.relative_to(repo).as_posix())
    return found


def rules_from_text(repo: Path, rel: str, only_ai: bool = False) -> list[Rule]:
    rules = []
    in_code = False
    for no, raw in enumerate(_read(repo / rel), start=1):
        if raw.strip().startswith(("```", "~~~")):
            in_code = not in_code
            continue
        if in_code or raw.strip().startswith("#") or len(raw.strip()) < 12:
            continue
        text = _plain(raw)
        is_ai = bool(_AI_WORDS.search(text))
        if only_ai and not is_ai:
            continue
        is_bullet = bool(re.match(r"^\s*([-*+]|\d+[.)])\s+", raw))
        if is_ai or _RULE_WORDS.search(text) or (is_bullet and classify_rule(text) != "other"):
            rules.append(Rule(classify_rule(text), text[:400], rel, no))
    return rules


def _style_rules(repo: Path) -> list[Rule]:
    rules = []
    for name, tool in _STYLE_FILES.items():
        if (repo / name).is_file():
            rules.append(Rule("style", f"Code style is enforced by {tool} ({name}).", name, 1))
    lines = _read(repo / "pyproject.toml")
    for no, raw in enumerate(lines, start=1):
        m = re.match(r"^\[tool\.(\w+)", raw.strip())
        if m and m.group(1) in _PYPROJECT_STYLE:
            tool = _PYPROJECT_STYLE[m.group(1)]
            if not any(r.text.startswith(f"Code style is enforced by {tool}") for r in rules):
                rules.append(Rule("style", f"Code style is enforced by {tool} (pyproject.toml).", "pyproject.toml", no))
    lines = _read(repo / "setup.cfg")
    for no, raw in enumerate(lines, start=1):
        if raw.strip() == "[flake8]":
            rules.append(Rule("style", "Code style is enforced by Flake8 (setup.cfg).", "setup.cfg", no))
    return rules


def _commit_rules(repo: Path) -> list[Rule]:
    rules = []
    for name in _COMMITLINT:
        if (repo / name).is_file():
            rules.append(
                Rule("commit_format", "Commit messages must follow Conventional Commits (commitlint).", name, 1)
            )
    pkg = _read(repo / "package.json")
    for no, raw in enumerate(pkg, start=1):
        if '"commitlint"' in raw or "@commitlint/" in raw:
            rules.append(
                Rule(
                    "commit_format",
                    "Commit messages must follow Conventional Commits (commitlint).",
                    "package.json",
                    no,
                )
            )
            break
    return rules


def find_pr_template(repo: Path) -> tuple[str, str] | None:
    for rel in _PR_TEMPLATES:
        if (repo / rel).is_file():
            return rel, (repo / rel).read_text(encoding="utf-8", errors="replace")
    folder = repo / ".github" / "PULL_REQUEST_TEMPLATE"
    if folder.is_dir():
        for p in sorted(folder.glob("*.md")):
            return p.relative_to(repo).as_posix(), p.read_text(encoding="utf-8", errors="replace")
    return None


def find_rules(repo: Path) -> RulesBundle:
    bundle = RulesBundle()
    for rel in contributing_files(repo):
        bundle.rules += rules_from_text(repo, rel)
    # AI-use policies are sometimes only in the README or the code of conduct.
    for rel in [p.name for p in sorted(repo.glob("README*")) if p.is_file()] + [
        p.relative_to(repo).as_posix() for p in sorted(repo.glob("*CODE_OF_CONDUCT*")) if p.is_file()
    ]:
        bundle.rules += rules_from_text(repo, rel, only_ai=True)
    template = find_pr_template(repo)
    if template:
        bundle.pr_template_source, bundle.pr_template = template
        bundle.rules.append(Rule("pr_template", "Pull requests must use the PR template.", template[0], 1))
        bundle.rules += [
            r for r in rules_from_text(repo, template[0]) if r.kind in ("tests", "changelog", "dco", "ai_policy")
        ]
    bundle.rules += _style_rules(repo)
    bundle.rules += _commit_rules(repo)
    seen: set[tuple[str, int]] = set()
    unique = []
    for r in bundle.rules:
        if (r.source, r.line) not in seen:
            seen.add((r.source, r.line))
            unique.append(r)
    order = {k: i for i, k in enumerate(RULE_KINDS)}
    bundle.rules = sorted(unique, key=lambda r: order[r.kind])
    return bundle
