"""FR-08: run commands in a locked-down container.

The container sees only a copy of the project at /work. It gets no host folders, no host
environment variables, a memory, CPU and process cap, and no extra privileges.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from buddy.setup.policy import refusal_reason
from buddy.text import trim

Runner = Callable[..., Any]


@dataclass(frozen=True)
class RunResult:
    command: str
    exit_code: int
    output: str
    seconds: float
    timed_out: bool = False
    refused: str | None = None

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and self.refused is None


class Sandbox(Protocol):
    image: str

    def start(self, project: Path) -> None: ...

    def run(self, command: str, timeout: float = 900) -> RunResult: ...

    def stop(self) -> None: ...


def engine_available(engine: str = "docker") -> bool:
    if shutil.which(engine) is None:
        return False
    try:
        res = subprocess.run([engine, "info"], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return res.returncode == 0


def copy_project(project: Path, dest_root: Path | None = None) -> Path:
    """Copy the project so the sandbox never changes the user's own files."""
    root = Path(tempfile.mkdtemp(prefix="buddy-sandbox-", dir=dest_root))
    target = root / "work"
    shutil.copytree(
        project,
        target,
        symlinks=True,
        ignore=shutil.ignore_patterns("node_modules", ".venv", "venv", "__pycache__", ".tox"),
    )
    return target


class DockerSandbox:
    def __init__(
        self,
        image: str,
        engine: str = "docker",
        memory: str = "2g",
        cpus: str = "2",
        pids: int = 512,
        network: str = "bridge",
        workspace_root: Path | None = None,
        runner: Runner = subprocess.run,
    ) -> None:
        self.image = image
        self.engine = engine
        self.memory = memory
        self.cpus = cpus
        self.pids = pids
        self.network = network
        self.workspace_root = workspace_root
        self._run = runner
        self.name = f"buddy-{uuid.uuid4().hex[:12]}"
        self.workdir: Path | None = None
        self.started = False

    def start_args(self, workdir: Path) -> list[str]:
        return [
            self.engine,
            "run",
            "-d",
            "--rm",
            "--name",
            self.name,
            "--memory",
            self.memory,
            "--cpus",
            self.cpus,
            "--pids-limit",
            str(self.pids),
            "--network",
            self.network,
            "--security-opt",
            "no-new-privileges",
            "--cap-drop",
            "NET_RAW",
            "--cap-drop",
            "MKNOD",
            "--cap-drop",
            "AUDIT_WRITE",
            "--cap-drop",
            "SYS_CHROOT",
            "-e",
            "HOME=/root",
            "-e",
            "CI=true",
            "-e",
            "LANG=C.UTF-8",
            "-e",
            "LC_ALL=C.UTF-8",
            "-e",
            "PIP_DISABLE_PIP_VERSION_CHECK=1",
            "-e",
            "PIP_ROOT_USER_ACTION=ignore",
            "-e",
            "npm_config_update_notifier=false",
            "-v",
            f"{workdir}:/work",
            "-w",
            "/work",
            self.image,
            "sleep",
            "infinity",
        ]

    def start(self, project: Path) -> None:
        self.workdir = copy_project(project, self.workspace_root)
        res = self._run(self.start_args(self.workdir), capture_output=True, text=True, timeout=600)
        if res.returncode != 0:
            raise RuntimeError(f"could not start the sandbox: {res.stderr.strip()[:500]}")
        self.started = True

    def exec_args(self, command: str) -> list[str]:
        return [self.engine, "exec", self.name, "sh", "-c", command]

    def run(self, command: str, timeout: float = 900) -> RunResult:
        reason = refusal_reason(command)
        if reason is not None:
            return RunResult(command, -1, f"Refused: this command {reason}.", 0.0, refused=reason)
        if not self.started:
            raise RuntimeError("sandbox is not started")
        began = time.monotonic()
        try:
            res = self._run(self.exec_args(command), capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            out = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
            self._run([self.engine, "restart", "-t", "1", self.name], capture_output=True, timeout=60)
            return RunResult(
                command, -1, trim(out + f"\nTimed out after {int(timeout)} seconds."), timeout, timed_out=True
            )
        output = (res.stdout or "") + (res.stderr or "")
        return RunResult(command, int(res.returncode), trim(output, 12000), time.monotonic() - began)

    def stop(self) -> None:
        if self.started:
            self._run([self.engine, "rm", "-f", self.name], capture_output=True, timeout=60)
            self.started = False
        if self.workdir is not None:
            shutil.rmtree(self.workdir.parent, ignore_errors=True)
            self.workdir = None

    def __enter__(self) -> DockerSandbox:
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()


class FakeSandbox:
    """A scripted sandbox for tests and offline demos.

    ``script`` maps a command to a list of (exit_code, output) answers, used in order; the last
    answer repeats. ``effects`` lets a command change later answers, e.g. installing a tool.
    """

    def __init__(
        self,
        script: dict[str, Sequence[tuple[int, str]]] | None = None,
        default: tuple[int, str] = (0, ""),
        image: str = "fake:latest",
        effects: dict[str, Callable[[FakeSandbox], None]] | None = None,
    ) -> None:
        self.image = image
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.default = default
        self.effects = effects or {}
        self.history: list[str] = []
        self.started = False

    def start(self, project: Path) -> None:
        self.started = True

    def run(self, command: str, timeout: float = 900) -> RunResult:
        reason = refusal_reason(command)
        if reason is not None:
            return RunResult(command, -1, f"Refused: this command {reason}.", 0.0, refused=reason)
        self.history.append(command)
        answers = self.script.get(command)
        if answers:
            code, out = answers.pop(0) if len(answers) > 1 else answers[0]
        else:
            code, out = self.default
        if command in self.effects:
            self.effects[command](self)
        return RunResult(command, code, out, 0.01)

    def stop(self) -> None:
        self.started = False
