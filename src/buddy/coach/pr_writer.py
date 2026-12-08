"""FR-14: draft a PR description that fills the project's PR template.

Every template section is kept: it is filled from the change, or marked for the user to fill.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from buddy.coach.changes import Change
from buddy.models import Brain, BrainError
from buddy.text import parse_json_object, trim, wrap_untrusted

USER_FILL = "<!-- buddy: please fill this in yourself -->"
USER_TICK = "<!-- buddy: tick these yourself once they are true -->"
DEFAULT_TEMPLATE = "## What this changes\n\n## Why\n\n## How it was tested\n"
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_CHECKBOX = re.compile(r"^\s*[-*]\s+\[[ xX]\]\s+")


@dataclass
class Section:
    heading: str  # the heading line as written, or "" for text before the first heading
    title: str
    body: str  # template text under the heading

    @property
    def hint(self) -> str:
        hints = [h.strip() for h in re.findall(r"<!--(.*?)-->", self.body, re.DOTALL)]
        plain = _COMMENT.sub("", self.body).strip()
        if plain and not self.checkboxes:
            hints.append(plain)
        return " ".join(hints)[:500]

    @property
    def checkboxes(self) -> list[str]:
        return [ln for ln in self.body.splitlines() if _CHECKBOX.match(ln)]


def parse_template(template: str) -> list[Section]:
    sections: list[Section] = []
    heading, title = "", ""
    body: list[str] = []
    in_code = False
    for line in template.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
        m = None if in_code else _HEADING.match(line)
        if m:
            if heading or "".join(body).strip():
                sections.append(Section(heading, title, "\n".join(body).strip("\n")))
            heading, title, body = line.rstrip(), m.group(2).strip(), []
        else:
            body.append(line)
    if heading or "".join(body).strip():
        sections.append(Section(heading, title, "\n".join(body).strip("\n")))
    if not any(s.heading for s in sections):
        # A template with no headings is one free-text section.
        return [Section("", "Description", template.strip())]
    return sections


WRITER_INSTRUCTION = (
    "You help a beginner write a pull request description that follows the project's template. "
    "For each section title you are given, write short, plain text based only on the change and the issue. "
    "If you cannot fill a section truthfully from what you were given (for example screenshots, "
    "how it was tested when no tests changed, or personal confirmations), use null so the person fills it in. "
    "Never tick checkboxes and never invent test results. "
    'Answer only with JSON: {"sections": {"<section title>": "<text or null>"}}.'
)


def draft_pr(
    template: str | None, change: Change, brain: Brain | None, issue_text: str = "", issue_number: int | None = None
) -> str:
    sections = parse_template(template or DEFAULT_TEMPLATE)
    filled: dict[str, str | None] = {}
    if brain is not None:
        titles = [s.title for s in sections]
        prompt = (
            "Section titles and the template's hints:\n"
            + "\n".join(f"- {s.title}: {s.hint or '(no hint)'}" for s in sections)
            + f"\n\nChanged files:\n{change.stat or chr(10).join(change.files)}\n"
            + "Commit messages:\n"
            + "\n".join(f"- {c.subject}" for c in change.commits)
            + "\n\nThe person's change (diff, trimmed):\n"
            + wrap_untrusted("the person's diff", trim(change.diff, 6000))
            + ("\n\nThe issue it fixes:\n" + wrap_untrusted("issue", trim(issue_text, 3000)) if issue_text else "")
        )
        try:
            data = parse_json_object(brain.ask("pr_writer", WRITER_INSTRUCTION, prompt)).get("sections") or {}
            if isinstance(data, dict):
                for title in titles:
                    value = data.get(title)
                    filled[title] = str(value).strip() if value not in (None, "", "null") else None
        except (BrainError, ValueError):
            filled = {}
    return render_pr(sections, filled, issue_number)


def render_pr(sections: list[Section], filled: dict[str, str | None], issue_number: int | None = None) -> str:
    out: list[str] = []
    for s in sections:
        if not s.heading and not _COMMENT.sub("", s.body).strip():
            continue  # a comment before the first heading is a note for the author, not a section
        if s.heading:
            out.append(s.heading)
            out.append("")
        text = filled.get(s.title)
        if text and _CHECKBOX.search(text):
            text = "\n".join(ln for ln in text.splitlines() if not _CHECKBOX.match(ln)).strip() or None
        only_boxes = bool(s.checkboxes) and _COMMENT.sub("", s.body).strip() == "\n".join(s.checkboxes).strip()
        if text:
            out.append(text)
        elif only_boxes:
            out.append(USER_TICK)
        else:
            out.append(USER_FILL)
        if s.checkboxes:
            out.append("")
            out.extend(re.sub(r"\[[xX]\]", "[ ]", c) for c in s.checkboxes)
        out.append("")
    body = "\n".join(out).strip() + "\n"
    if issue_number is not None and f"#{issue_number}" not in body:
        body += f"\nFixes #{issue_number}\n"
    return body
