"""FR-01: a skills profile built from questions or a public GitHub profile, saved locally. No email is stored."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from buddy.github import GitHub
from buddy.store import Store

LEVELS = ("beginner", "some", "experienced")
_ALLOWED_KEYS = {"languages", "experience", "interests", "github_login"}


@dataclass
class Profile:
    languages: list[str] = field(default_factory=list)
    experience: str = "beginner"
    interests: list[str] = field(default_factory=list)
    github_login: str | None = None

    def __post_init__(self) -> None:
        self.languages = _clean_list(self.languages)
        self.interests = _clean_list(self.interests, lower=True)
        if self.experience not in LEVELS:
            raise ValueError(f"experience must be one of {', '.join(LEVELS)}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Profile:
        return cls(**{k: v for k, v in data.items() if k in _ALLOWED_KEYS})


def _clean_list(items: list[str], lower: bool = False) -> list[str]:
    out: list[str] = []
    for item in items:
        value = str(item).strip()
        if lower:
            value = value.lower()
        if value and value.lower() not in {o.lower() for o in out}:
            out.append(value)
    return out


def parse_csv(text: str) -> list[str]:
    return [p.strip() for p in text.split(",") if p.strip()]


def from_github(gh: GitHub, login: str, experience: str = "beginner", max_languages: int = 3) -> Profile:
    """Languages and topics from the person's own public, non-fork repositories."""
    repos = gh.paginate(f"/users/{login}/repos", {"type": "owner", "sort": "pushed"}, max_items=100)
    langs: Counter[str] = Counter()
    topics: Counter[str] = Counter()
    for r in repos:
        if r.get("fork"):
            continue
        if r.get("language"):
            langs[r["language"]] += 1
        for t in r.get("topics") or []:
            topics[t] += 1
    return Profile(
        languages=[lang for lang, _ in langs.most_common(max_languages)],
        experience=experience,
        interests=[t for t, _ in topics.most_common(5)],
        github_login=login,
    )


def save(store: Store, profile: Profile) -> None:
    store.save_profile(profile.to_dict())


def load(store: Store) -> Profile | None:
    data = store.load_profile()
    return Profile.from_dict(data) if data else None


def edit(profile: Profile, **changes: Any) -> Profile:
    data = profile.to_dict()
    for key, value in changes.items():
        if key not in _ALLOWED_KEYS:
            raise ValueError(f"unknown profile field: {key}")
        if value is not None:
            data[key] = value
    return Profile.from_dict(data)


def describe(profile: Profile) -> str:
    lines = [
        f"Languages:  {', '.join(profile.languages) or '(none)'}",
        f"Experience: {profile.experience}",
        f"Interests:  {', '.join(profile.interests) or '(none)'}",
    ]
    if profile.github_login:
        lines.append(f"GitHub:     {profile.github_login}")
    return "\n".join(lines)
