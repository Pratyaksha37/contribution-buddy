"""Commands the sandbox refuses to run, even though they would run inside a container."""

from __future__ import annotations

import re

_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(^|[;&|(\s])sudo\b"), "uses sudo"),
    (re.compile(r"(^|[;&|(\s])su(\s|$)"), "switches user"),
    (re.compile(r"\b(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(ba|z|da)?sh\b"), "pipes a downloaded script into a shell"),
    (re.compile(r"\brm\s+(-\w+\s+)*(/|/\*|~|\$HOME)(\s|$)"), "deletes outside the project"),
    (re.compile(r"(>|>>)\s*(/(?!work\b|work/|tmp\b|tmp/|dev/null)|~|\$HOME)"), "writes outside the project folder"),
    (
        re.compile(r"\b(tee|cp|mv|ln)\b[^;&|]*\s(/(?!work\b|work/|tmp\b|tmp/|usr/local\b)\S*|~\S*|\$HOME\S*)\s*$"),
        "writes outside the project folder",
    ),
    (re.compile(r"\b(mkfs|fdisk|dd\s+if=|shutdown|reboot|halt)\b"), "touches disks or the system"),
    (re.compile(r":\(\)\s*\{"), "is a fork bomb"),
    (re.compile(r"\b(docker|podman|ssh|scp|rsync)\b"), "reaches outside the sandbox"),
    (re.compile(r"\bgit\s+push\b"), "pushes to a remote"),
    (re.compile(r"\bchmod\s+(-\w+\s+)*[0-7]*\s*/(?!work)"), "changes permissions outside the project"),
]


def refusal_reason(command: str) -> str | None:
    """Return why a command is refused, or None if it may run in the sandbox."""
    if "\n" in command.strip():
        return "contains more than one line"
    for pattern, reason in _RULES:
        if pattern.search(command):
            return reason
    return None
