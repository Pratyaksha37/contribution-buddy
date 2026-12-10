"""FR-09: when a setup step fails, read the error, try up to 3 fixes, and record what worked.

Known errors are fixed by plain rules first. For anything else the Fixer agent proposes one
command, which must pass the sandbox policy before it runs.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from buddy.models import Brain, BrainError
from buddy.setup.policy import refusal_reason
from buddy.setup.reader import Step, installs_published_package
from buddy.setup.sandbox import RunResult, Sandbox
from buddy.text import parse_json_object, trim, wrap_untrusted

MAX_FIXES = 3

# Status of a step whose test suite ran to the end, with some tests failing. The setup works:
# those tests fail before the person changes anything, so no fix is tried.
RAN = "ran"
WORKING = ("worked", "fixed", RAN)


def failing_tests(output: str, limit: int = 10) -> list[str]:
    """Names of failing tests from pytest's short summary (FAILED/ERROR lines)."""
    names = re.findall(r"^(?:FAILED|ERROR) (\S+)", output, re.M)
    return list(dict.fromkeys(names))[:limit]


def test_summary(output: str) -> tuple[int, int] | None:
    """(passed, failed) from the last test-run summary in the output, or None if no run finished."""
    tail = output[-6000:]
    if (m := list(re.finditer(r"^=+ (.*\b\d+ (?:passed|failed)\b.*) in [\d.]+s", tail, re.M))) or (
        m := list(re.finditer(r"^Tests:\s+(.*\b\d+ (?:passed|failed)\b.*)$", tail, re.M))
    ):  # pytest
        line = m[-1].group(1)
    else:
        return None

    def count(word: str) -> int:
        return sum(int(n) for n in re.findall(rf"(\d+) {word}", line))

    passed, failed = count("passed"), count("failed") + count("errors?")
    return (passed, failed) if passed else None


_APT = "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq {pkgs}"
_TOOL_INSTALL = {
    "make": _APT.format(pkgs="make"),
    "gcc": _APT.format(pkgs="build-essential"),
    "cc": _APT.format(pkgs="build-essential"),
    "g++": _APT.format(pkgs="build-essential"),
    "git": _APT.format(pkgs="git"),
    "curl": _APT.format(pkgs="curl"),
    "pkg-config": _APT.format(pkgs="pkg-config"),
    "uv": "pip install uv",
    "poetry": "pip install poetry",
    "tox": "pip install tox",
    "nox": "pip install nox",
    "pytest": "pip install pytest",
    "pre-commit": "pip install pre-commit",
    "yarn": "corepack enable",
    "pnpm": "corepack enable",
}
_MODULE_TO_PACKAGE = {
    "yaml": "pyyaml",
    "cv2": "opencv-python-headless",
    "PIL": "pillow",
    "sklearn": "scikit-learn",
    "dateutil": "python-dateutil",
    "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv",
    "jwt": "pyjwt",
    "Crypto": "pycryptodome",
    "attr": "attrs",
    "google.protobuf": "protobuf",
}


@dataclass(frozen=True)
class Fix:
    """A fix: commands to run first, then the command to retry (possibly changed)."""

    before: tuple[str, ...]
    retry: str
    why: str
    source: str  # "known fix" or "Fixer agent"


@dataclass
class Attempt:
    fix: Fix
    results: list[RunResult]

    @property
    def worked(self) -> bool:
        return bool(self.results) and all(r.ok for r in self.results)


@dataclass
class StepOutcome:
    step: Step
    status: str  # worked | fixed | ran | failed | refused | skipped
    first: RunResult | None = None
    attempts: list[Attempt] = field(default_factory=list)
    why: str = ""

    @property
    def last_result(self) -> RunResult | None:
        """The output of the final command run for this step."""
        if self.attempts and self.attempts[-1].results:
            return self.attempts[-1].results[-1]
        return self.first

    @property
    def working_commands(self) -> list[str]:
        """The commands that made this step work, in order."""
        if self.status == "worked" or (self.status == RAN and not self.attempts):
            return [self.step.command]
        if self.status in ("fixed", RAN):
            done: list[str] = []
            for attempt in self.attempts:
                done.extend(c for c in attempt.fix.before if c not in done)
            last = self.attempts[-1]
            return [*done, last.fix.retry]
        return []


# Shared libraries that slim images lack, and the Debian package that provides each.
_LIBRARY_PACKAGE = {
    "tk": "tk",
    "tcl": "tcl",
    "GL": "libgl1",
    "glib": "libglib2.0-0",
    "gthread": "libglib2.0-0",
    "X11": "libx11-6",
    "Xext": "libxext6",
    "SM": "libsm6",
    "Xrender": "libxrender1",
    "gomp": "libgomp1",
    "sndfile": "libsndfile1",
    "magic": "libmagic1",
    "cairo": "libcairo2",
}


def known_fix(step_command: str, output: str) -> Fix | None:
    """Rules for common setup errors."""
    if re.search(
        r"setuptools[-_]scm was unable to detect version|Error getting the version from source `vcs`"
        r"|unable to detect version for /work",
        output,
    ):
        return Fix(
            (_TOOL_INSTALL["git"],),
            step_command,
            "The project reads its version from Git, and Git was not installed.",
            "known fix",
        )
    if re.search(r"no such option: --group", output) and "--group" in step_command:
        return Fix(
            ("pip install -q --upgrade pip",),
            step_command,
            "The image's pip was too old for `--group` (it needs pip 25.1 or later).",
            "known fix",
        )
    m = re.search(r"lib([A-Za-z]+?)(?:-?[\d.]+)?\.so[\d.]*: cannot open shared object file", output)
    if m and m.group(1) in _LIBRARY_PACKAGE:
        package = _LIBRARY_PACKAGE[m.group(1)]
        return Fix(
            (_APT.format(pkgs=package),), step_command, f"The system library lib{m.group(1)} was missing.", "known fix"
        )
    m = re.search(r"No module named '?([A-Za-z_][\w.]*)'?", output)
    if m:
        module = m.group(1)
        top = module.split(".")[0]
        package = _MODULE_TO_PACKAGE.get(module) or _MODULE_TO_PACKAGE.get(top) or top.replace("_", "-")
        return Fix((f"pip install {package}",), step_command, f"Python module '{module}' was missing.", "known fix")
    m = re.search(r"(?:^|\s|:)([\w.+-]+): (?:command )?not found", output, re.MULTILINE)
    if m is None:
        m = re.search(r"unable to execute '([\w.+-]+)'|exec: \"([\w.+-]+)\": executable file not found", output)
    if m:
        tool = next(g for g in m.groups() if g)
        if tool in _TOOL_INSTALL:
            return Fix((_TOOL_INSTALL[tool],), step_command, f"The tool '{tool}' was not installed.", "known fix")
    if re.search(r"command '(x86_64-linux-gnu-)?gcc' failed|gcc: (error|not found)|error: command 'cc' failed", output):
        return Fix((_TOOL_INSTALL["gcc"],), step_command, "A C compiler was needed to build a package.", "known fix")
    if "pg_config executable not found" in output:
        return Fix(
            (_APT.format(pkgs="libpq-dev build-essential"),),
            step_command,
            "PostgreSQL headers were needed.",
            "known fix",
        )
    if re.search(
        r"npm ci.{0,80}(can only install|in sync)|`npm ci` can only install"
        r"|lock file's .* does not satisfy|package-lock\.json.{0,40}(out of sync|not in sync)",
        output,
        re.DOTALL,
    ) and step_command.startswith("npm ci"):
        return Fix(
            (),
            step_command.replace("npm ci", "npm install", 1),
            "The lock file did not match package.json.",
            "known fix",
        )
    if (
        "ERESOLVE" in output
        and re.match(r"npm (install|ci|i)\b", step_command)
        and "--legacy-peer-deps" not in step_command
    ):
        return Fix((), step_command + " --legacy-peer-deps", "npm could not settle package versions.", "known fix")
    if (
        "externally-managed-environment" in output
        and step_command.startswith("pip")
        and "--break-system-packages" not in step_command
    ):
        return Fix(
            (), step_command + " --break-system-packages", "The system Python refuses pip installs.", "known fix"
        )
    return None


FIXER_INSTRUCTION = (
    "You help a beginner get an open-source project running inside a Debian-based Docker "
    "container where they are root, in the folder /work. A setup command failed. Propose ONE "
    "shell command to run before retrying it, or a corrected version of the command itself. "
    "Do not use sudo, docker, ssh, or pipe downloads into a shell, and never write outside /work. "
    'Answer only with JSON: {"before": "<command or empty>", "retry": "<command to retry>", '
    '"why": "<one plain sentence>"}. If you cannot help, answer {"before": "", "retry": "", "why": "<reason>"}.'
)


def model_fix(brain: Brain, step: Step, result: RunResult, tried: list[Fix]) -> Fix | None:
    tried_text = "\n".join(f"- before: {f.before} retry: {f.retry}" for f in tried) or "nothing yet"
    prompt = (
        f"Failed command: {step.command}\n"
        f"Exit code: {result.exit_code}\n"
        f"Fixes already tried (do not repeat them):\n{tried_text}\n\n"
        f"Error output:\n{wrap_untrusted('sandbox output', trim(result.output, 4000))}"
    )
    try:
        data = parse_json_object(brain.ask("setup_fixer", FIXER_INSTRUCTION, prompt))
    except (BrainError, ValueError):
        return None
    before = str(data.get("before") or "").strip()
    retry = str(data.get("retry") or "").strip() or step.command
    why = str(data.get("why") or "Suggested by the Fixer agent.").strip()
    if not before and retry == step.command:
        return None
    for cmd in filter(None, (before, retry)):
        if refusal_reason(cmd) is not None:
            return None
    return Fix((before,) if before else (), retry, why, "Fixer agent")


def _commands(fix: Fix) -> tuple[tuple[str, ...], str]:
    return tuple(" ".join(c.split()) for c in fix.before), " ".join(fix.retry.split())


def replaces_project(fix: Fix, own_names: set[str]) -> bool:
    """True when a fix would install or remove the project's own package, replacing the cloned code."""
    for cmd in (*fix.before, fix.retry):
        for part in re.split(r"\s*(?:&&|\|\||;)\s*", cmd):
            if installs_published_package(part, own_names):
                return True
            m = re.match(r"^(?:python3?\s+-m\s+)?pip3?\s+(?:install|uninstall)\s+(.*)$", part.strip())
            if not m:
                continue
            for word in m.group(1).split():
                word = word.strip("'\"")
                if word.startswith(("-", ".", "/")) or "://" in word:
                    continue  # options, the local clone, URLs
                name = re.split(r"[\[<>=~!;]", word, maxsplit=1)[0].lower().replace("_", "-")
                if name in own_names:
                    return True
    return False


def run_step(
    step: Step,
    sandbox: Sandbox,
    brain: Brain | None = None,
    approve_fix: Callable[[Fix], bool] | None = None,
    timeout: float = 900,
    own_names: set[str] | None = None,
) -> StepOutcome:
    """Run one step and, if it fails, try up to three fixes."""
    own = own_names or set()
    first = sandbox.run(step.command, timeout=timeout)
    if first.refused:
        return StepOutcome(step, "refused", first, why=f"Not run: this command {first.refused}.")
    if first.ok:
        return StepOutcome(step, "worked", first)
    if step.kind == "test" and (counts := test_summary(first.output)):
        passed, failed = counts
        return StepOutcome(
            step,
            RAN,
            first,
            why=f"The tests ran: {passed} passed, {failed} failed. These failures happen before any change of yours.",
        )
    outcome = StepOutcome(step, "failed", first)
    last = first
    tried: list[Fix] = []
    for _ in range(MAX_FIXES):
        done = {_commands(f) for f in tried}  # same commands, even explained differently, are a repeat
        fix = known_fix(step.command, last.output)
        if fix is not None and _commands(fix) in done:
            fix = None
        if fix is None and brain is not None:
            fix = model_fix(brain, step, last, tried)
        if fix is None or _commands(fix) in done:
            break
        if replaces_project(fix, own):
            outcome.why = (
                "A suggested fix would replace the project's own code with a published version, so it was not run."
            )
            break
        if fix.source == "Fixer agent" and approve_fix is not None and not approve_fix(fix):
            outcome.why = "A suggested fix was not approved."
            break
        tried.append(fix)
        results = []
        for cmd in fix.before:
            r = sandbox.run(cmd, timeout=timeout)
            results.append(r)
            if not r.ok:
                break
        if all(r.ok for r in results):
            results.append(sandbox.run(fix.retry, timeout=timeout))
        attempt = Attempt(fix, results)
        outcome.attempts.append(attempt)
        last = results[-1]
        if attempt.worked:
            outcome.status = "fixed"
            outcome.why = fix.why
            return outcome
        if step.kind == "test" and (counts := test_summary(last.output)):
            passed, failed = counts
            outcome.status = RAN
            outcome.why = (
                f"After the fix ({fix.why.rstrip('.')}), the tests ran: {passed} passed, {failed} failed. "
                "These failures happen before any change of yours."
            )
            return outcome
    if not outcome.why:
        outcome.why = explain_failure_briefly(last)
    return outcome


_EXCEPTION_LINE = re.compile(r"^(E\s+)?([\w.]*(Error|Exception)|npm ERR!|error(\[\w+\])?:|fatal:)", re.IGNORECASE)


def explain_failure_briefly(result: RunResult) -> str:
    if result.timed_out:
        return "The command took too long and was stopped."
    lines = [ln.strip() for ln in result.output.splitlines() if ln.strip()]
    for ln in lines:
        if _EXCEPTION_LINE.match(ln):
            return f"It failed with: {ln[:300]}"
    for ln in reversed(lines):
        if re.search(r"error|fail|not found|missing|denied|refused|cannot|could not", ln, re.IGNORECASE):
            return f"It ended with: {ln[:300]}"
    return f"It exited with code {result.exit_code}." + (f" Last line: {lines[-1][:300]}" if lines else "")
