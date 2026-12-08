"""Settings read from the environment. Secrets are never printed or stored."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# Groq is the main model when its key is set: its free tier answers in seconds.
# Gemini's named models are used otherwise (the "-latest" aliases were often overloaded).
GROQ_MODEL = "groq/openai/gpt-oss-120b"
GROQ_BACKUP_MODEL = "groq/openai/gpt-oss-20b"
GEMINI_MODEL = "gemini-3.5-flash"
GEMINI_BACKUP_MODEL = "gemini-3.5-flash-lite"


def default_models(env: dict[str, str]) -> tuple[str, str | None]:
    """Main and backup model, picked from the API keys that are set."""
    has_groq = bool(env.get("GROQ_API_KEY"))
    has_gemini = bool(env.get("GOOGLE_API_KEY") or env.get("GEMINI_API_KEY"))
    if has_groq:
        return GROQ_MODEL, GEMINI_MODEL if has_gemini else GROQ_BACKUP_MODEL
    return GEMINI_MODEL, GEMINI_BACKUP_MODEL


def has_model_key(env: dict[str, str]) -> bool:
    return any(env.get(k) for k in ("GROQ_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"))


@dataclass(frozen=True)
class Settings:
    home: Path
    model: str = GEMINI_MODEL
    fallback_model: str | None = None
    # live: call the model; replay: read recorded answers only; record: call and save answers.
    llm_mode: str = "live"
    cassette: Path | None = None
    github_api: str = "https://api.github.com"
    github_token: str | None = field(default=None, repr=False)
    sandbox_engine: str = "docker"

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        e = dict(os.environ if env is None else env)
        home = Path(e.get("BUDDY_HOME") or Path.home() / ".contribution-buddy").expanduser()
        cassette = e.get("BUDDY_CASSETTE")
        main, backup = default_models(e)
        return cls(
            home=home,
            model=e.get("BUDDY_MODEL") or main,
            # An empty BUDDY_FALLBACK_MODEL turns the backup off.
            fallback_model=e.get("BUDDY_FALLBACK_MODEL", backup) or None,
            llm_mode=e.get("BUDDY_LLM_MODE", "live"),
            cassette=Path(cassette) if cassette else None,
            github_api=e.get("BUDDY_GITHUB_API", "https://api.github.com").rstrip("/"),
            github_token=e.get("GITHUB_TOKEN") or e.get("GH_TOKEN") or None,
            sandbox_engine=e.get("BUDDY_SANDBOX_ENGINE", "docker"),
        )

    def secrets(self) -> list[str]:
        """Values that must never appear in logs or saved files."""
        values = [self.github_token, os.environ.get("GOOGLE_API_KEY"), os.environ.get("GEMINI_API_KEY")]
        values.append(os.environ.get("GROQ_API_KEY"))
        return [v for v in values if v]
