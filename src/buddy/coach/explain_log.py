"""FR-13: explain failing tests and CI logs in plain words, quoting the log lines the explanation is based on."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from buddy.github import GitHub, GitHubError, IssueRef
from buddy.models import Brain, BrainError
from buddy.text import parse_json_object, trim, wrap_untrusted

_ERROR_LINE = re.compile(
    r"^(FAILED |ERROR |E\s{2,}|\s*\w*(Error|Exception)\b|.*\bError:|npm ERR!|npm error|\s*✕|\s*✗|FAIL |--- FAIL|"
    r"panic:|error(\[\w+\])?:|##\[error\]|fatal:|AssertionError|\s*assert |.*Traceback|.*\b\d+ failed\b)",
)
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s")


@dataclass
class Explanation:
    summary: str
    quotes: list[str]
    next_step: str
    by_model: bool = False
    notes: list[str] = field(default_factory=list)


def clean_log(log: str) -> list[str]:
    out = []
    for raw in log.splitlines():
        line = _TIMESTAMP.sub("", _ANSI.sub("", raw)).rstrip()
        if line.strip():
            out.append(line)
    return out


def error_lines(log: str, limit: int = 15) -> list[str]:
    """The lines that show the failure, in order, without repeats."""
    seen: set[str] = set()
    found: list[str] = []
    for line in clean_log(log):
        if _ERROR_LINE.match(line) and line.strip() not in seen:
            seen.add(line.strip())
            found.append(line.strip())
    if not found:
        found = [ln.strip() for ln in clean_log(log)[-5:]]
    return found[:limit]


def _quote_in_log(quote: str, lines: list[str]) -> str | None:
    q = quote.strip().strip("`").strip()
    if len(q) < 4:
        return None
    for line in lines:
        if q in line:
            return q
    return None


EXPLAIN_INSTRUCTION = (
    "You explain a failing test run or CI log to a beginner, in plain words, without jargon. "
    "Base everything on the log. Answer only with JSON: "
    '{"summary": "<2-3 plain sentences: what failed and the likely reason>", '
    '"quotes": ["<exact lines copied from the log that show the failure>"], '
    '"next_step": "<one concrete thing to try or look at>"}. '
    "Every quote must be copied exactly from the log. Do not write code patches."
)


def explain_log(log: str, brain: Brain | None, context: str = "") -> Explanation:
    lines = clean_log(log)
    key_lines = error_lines(log)
    fallback = Explanation(
        summary="These lines from the log show what failed.",
        quotes=key_lines,
        next_step="Read the first error line and look at the file and line it names.",
    )
    if brain is None:
        fallback.notes.append("No model is set up, so only the error lines are shown.")
        return fallback
    prompt = (
        (f"What was run: {context}\n\n" if context else "")
        + "Lines that look like errors:\n"
        + wrap_untrusted("error lines", "\n".join(key_lines))
        + "\n\nFull log (trimmed):\n"
        + wrap_untrusted("log", trim("\n".join(lines), 8000))
    )
    try:
        data = parse_json_object(brain.ask("test_explainer", EXPLAIN_INSTRUCTION, prompt))
    except (BrainError, ValueError) as exc:
        fallback.notes.append(f"The model could not explain it ({exc}).")
        return fallback
    quotes = [q for q in (_quote_in_log(str(x), lines) for x in data.get("quotes") or []) if q]
    dropped = len(data.get("quotes") or []) - len(quotes)
    exp = Explanation(
        summary=str(data.get("summary") or fallback.summary).strip(),
        quotes=quotes or key_lines,
        next_step=str(data.get("next_step") or fallback.next_step).strip(),
        by_model=True,
    )
    if dropped:
        exp.notes.append(f"{dropped} quote(s) from the model were not in the log and were removed.")
    if not quotes:
        exp.notes.append("The explanation is based on the error lines shown.")
    return exp


def render(exp: Explanation) -> str:
    out = [exp.summary, "", "Based on these lines from the log:"]
    out += [f"    {q}" for q in exp.quotes]
    out += ["", f"Next step: {exp.next_step}"]
    out += [f"({n})" for n in exp.notes]
    return "\n".join(out)


@dataclass
class CiLog:
    job: str
    url: str
    log: str


def fetch_failed_ci_logs(gh: GitHub, pr: IssueRef, max_jobs: int = 3) -> list[CiLog]:
    """Logs of the failed GitHub Actions jobs for the PR's latest commit (reading logs needs GITHUB_TOKEN)."""
    repo = pr.repo.full_name
    head = gh.get_json(f"/repos/{repo}/pulls/{pr.number}")["head"]["sha"]
    runs = gh.get_json(f"/repos/{repo}/actions/runs", {"head_sha": head}).get("workflow_runs", [])
    logs: list[CiLog] = []
    for run in runs:
        if run.get("conclusion") not in ("failure", "timed_out"):
            continue
        jobs = gh.get_json(f"/repos/{repo}/actions/runs/{run['id']}/jobs").get("jobs", [])
        for job in jobs:
            if job.get("conclusion") not in ("failure", "timed_out"):
                continue
            try:
                text = gh.get_text(f"/repos/{repo}/actions/jobs/{job['id']}/logs")
            except GitHubError:
                text = ""
            logs.append(CiLog(job.get("name", "job"), job.get("html_url", run.get("html_url", "")), text))
            if len(logs) >= max_jobs:
                return logs
    return logs
