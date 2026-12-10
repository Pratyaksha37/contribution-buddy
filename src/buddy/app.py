"""Builds the shared pieces (settings, store, GitHub client, model) for the CLI and agents."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from buddy.config import Settings, has_model_key
from buddy.github import GitHub
from buddy.models import Brain
from buddy.store import Store

# The buddy catches model and HTTP errors and tells the user in one line, so library
# tracebacks are hidden. Set BUDDY_DEBUG=1 to see them.
_LIB_LEVEL = logging.DEBUG if os.environ.get("BUDDY_DEBUG") else logging.CRITICAL
for _name in ("google_adk", "google.adk", "google_genai", "httpx", "LiteLLM", "LiteLLM Router", "LiteLLM Proxy"):
    logging.getLogger(_name).setLevel(_LIB_LEVEL)
# LiteLLM downloads a model price list at import and warns when that is slow; the copy it ships with is enough.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
if not os.environ.get("BUDDY_DEBUG"):
    os.environ.setdefault("LITELLM_LOG", "CRITICAL")


@dataclass
class Context:
    settings: Settings
    notify: Callable[[str], None] = print
    brain_override: Brain | None = None
    github_override: GitHub | None = None
    sandbox_factory: Callable[[str], Any] | None = None
    _closers: list[Callable[[], None]] = field(default_factory=list)

    @classmethod
    def from_env(cls, notify: Callable[[str], None] = print) -> Context:
        return cls(Settings.from_env(), notify=notify)

    @cached_property
    def store(self) -> Store:
        s = Store(self.settings.home / "buddy.sqlite3")
        self._closers.append(s.close)
        return s

    @cached_property
    def github(self) -> GitHub:
        if self.github_override is not None:
            return self.github_override
        gh = GitHub(self.store, self.settings.github_token, self.settings.github_api, notify=self.notify)
        self._closers.append(gh.close)
        return gh

    @cached_property
    def brain(self) -> Brain | None:
        """The model, or None when no model is set up (the buddy then skips model-only help)."""
        if self.brain_override is not None:
            return self.brain_override
        s = self.settings
        if s.llm_mode == "replay" or has_model_key(dict(os.environ)):
            if os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
                os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]
            return Brain(s, self.store, notify=self.notify)
        return None

    def make_sandbox(self, image: str) -> Any:
        """A sandbox for the image: Docker (or Podman) unless a test put in its own."""
        if self.sandbox_factory is not None:
            return self.sandbox_factory(image)
        from buddy.setup.sandbox import DockerSandbox

        return DockerSandbox(image, engine=self.settings.sandbox_engine)

    def sandbox_ready(self) -> bool:
        if self.sandbox_factory is not None:
            return True
        from buddy.setup.sandbox import engine_available

        return engine_available(self.settings.sandbox_engine)

    def close(self) -> None:
        for close in reversed(self._closers):
            close()
