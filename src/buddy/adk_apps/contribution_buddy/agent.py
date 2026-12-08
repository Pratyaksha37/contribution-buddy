"""Entry point for the ADK web UI: `uv run adk web src/buddy/adk_apps`.

Commands that run in the sandbox ask for approval through ADK's tool confirmation.
"""

from __future__ import annotations

from buddy.agents import tools
from buddy.agents.team import build_team
from buddy.app import Context
from buddy.models.brain import to_llm

_ctx = Context.from_env(notify=lambda _m: None)
# ADK's confirmation step has already asked the person, so the tool itself may go ahead.
tools.configure(_ctx, approve=lambda _what, _cmds: True)
root_agent = build_team(to_llm(_ctx.settings.model), confirm_in_adk=True)
