"""The model behind every agent.

Each question runs one Google ADK ``LlmAgent`` through an in-memory runner. Answers are cached by
(model, agent, instruction, prompt). In replay mode answers come from a recorded cassette file, so
tests and evaluations run offline and give the same result every time.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import AsyncGenerator, Callable
from pathlib import Path
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import Field

from buddy.config import Settings
from buddy.store import Store
from buddy.text import UNTRUSTED_RULE


class BrainError(RuntimeError):
    pass


def question_key(agent: str, instruction: str, prompt: str) -> str:
    raw = json.dumps([agent, instruction, prompt], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


class ScriptedLlm(BaseLlm):
    """A stand-in model for tests: ``responder(instruction, prompt)`` returns the answer.

    The answer is text, or ``{"call": name, "args": {...}}`` to make the model call a tool.
    The prompt it sees is every text part of the conversation so far, including tool results.
    """

    model: str = "scripted"
    responder: Callable[[str, str], Any]
    calls: list[tuple[str, str]] = Field(default_factory=list)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        instruction = ""
        if llm_request.config and llm_request.config.system_instruction:
            instruction = str(llm_request.config.system_instruction)
        pieces: list[str] = []
        for c in llm_request.contents:
            for p in c.parts or []:
                if p.text:
                    pieces.append(p.text)
                elif p.function_response is not None:
                    result = json.dumps(p.function_response.response, default=str)
                    pieces.append(f"[{p.function_response.name} returned] {result}")
        prompt = "\n".join(pieces)
        self.calls.append((instruction, prompt))
        answer = self.responder(instruction, prompt)
        if isinstance(answer, dict) and "call" in answer:
            call = types.FunctionCall(name=answer["call"], args=answer.get("args", {}))
            part = types.Part(function_call=call)
        else:
            part = types.Part(text=str(answer))
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


class _CassetteLlm(BaseLlm):
    """Replays recorded answers. The key is set by Brain before each run."""

    model: str = "cassette"
    answers: dict[str, str] = Field(default_factory=dict)
    next_key: str = ""

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        if self.next_key not in self.answers:
            raise BrainError(
                "no recorded answer for this question; run once with BUDDY_LLM_MODE=record "
                "and a GOOGLE_API_KEY to record it"
            )
        text = self.answers[self.next_key]
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]))


def _is_busy(exc: BaseException) -> bool:
    """Free-tier limit hit (429) or model overloaded (503): worth waiting and trying again."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc)
    return code in (429, 503) or "RESOURCE_EXHAUSTED" in text or "UNAVAILABLE" in text or "rate limit" in text.lower()


def short_error(exc: BaseException | None) -> str:
    """First line of an error, without the long JSON body model hosts attach."""
    return str(exc).split("{", 1)[0].strip().rstrip(".") or type(exc).__name__


class Brain:
    """Asks a model a question through a one-off ADK agent."""

    def __init__(
        self,
        settings: Settings,
        store: Store | None = None,
        model: BaseLlm | str | None = None,
        notify: Callable[[str], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        waits: tuple[float, ...] = (15.0, 45.0),
    ) -> None:
        self.settings = settings
        self.store = store
        self.notify = notify or (lambda _m: None)
        self.sleep = sleep
        self.waits = waits
        self.calls = 0
        self._cassette: dict[str, str] = {}
        self._cassette_llm: _CassetteLlm | None = None
        if settings.cassette and settings.cassette.exists():
            self._cassette = json.loads(settings.cassette.read_text())
        if model is not None:
            self._model: BaseLlm | str = model
        elif settings.llm_mode == "replay":
            self._cassette_llm = _CassetteLlm(answers=self._cassette)
            self._model = self._cassette_llm
        else:
            self._model = settings.model

    @property
    def llm(self) -> BaseLlm | str:
        """The model object or name, for building other ADK agents."""
        return self._model

    @property
    def model_name(self) -> str:
        return self._model if isinstance(self._model, str) else self._model.model

    def ask(self, agent: str, instruction: str, prompt: str) -> str:
        """Return the model's answer. ``prompt`` should wrap other people's text in <untrusted>."""
        full_instruction = f"{instruction}\n\n{UNTRUSTED_RULE}"
        key = question_key(agent, full_instruction, prompt)
        cache_key = f"{self.model_name}:{key}"
        if self.store is not None and self.settings.llm_mode != "replay":
            hit = self.store.cache_get("llm", cache_key)
            if hit is not None:
                return hit[0]
        if self._cassette_llm is not None:
            self._cassette_llm.next_key = key
        answer = self._ask_with_retries(agent, full_instruction, prompt)
        if self.store is not None and self.settings.llm_mode != "replay":
            self.store.cache_put("llm", cache_key, answer)
        if self.settings.llm_mode == "record" and self.settings.cassette:
            self._cassette[key] = answer
            self.settings.cassette.parent.mkdir(parents=True, exist_ok=True)
            self.settings.cassette.write_text(json.dumps(self._cassette, indent=1, sort_keys=True))
        return answer

    def _ask_with_retries(self, agent: str, instruction: str, prompt: str) -> str:
        last: BaseException | None = None
        for wait in (*self.waits, None):
            try:
                return self._run(self._model, agent, instruction, prompt)
            except BrainError:
                raise
            except Exception as exc:  # model hosts raise many error types
                last = exc
                if not _is_busy(exc) or wait is None:
                    break
                self.notify(f"The model is busy or its free-tier limit was hit, waiting {int(wait)} seconds.")
                self.sleep(wait)
        backup = self.settings.fallback_model
        if backup and backup != self.model_name and last is not None and _is_busy(last):
            self.notify(f"Switching to the backup model {backup}.")
            try:
                return self._run(self._backup_llm(backup), agent, instruction, prompt)
            except BrainError:
                raise
            except Exception as exc:
                last = exc
        raise BrainError(f"the model could not answer: {short_error(last)}") from last

    @staticmethod
    def _backup_llm(name: str) -> BaseLlm | str:
        """Gemini backups go straight through ADK; others (Groq, Ollama) need LiteLLM."""
        if name.startswith("gemini"):
            return name
        try:
            from google.adk.models.lite_llm import LiteLlm
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise BrainError("install the 'backup' extra to use a non-Gemini backup model") from exc
        return LiteLlm(model=name)

    def _run(self, model: BaseLlm | str, agent: str, instruction: str, prompt: str) -> str:
        self.calls += 1

        def provide(_ctx: ReadonlyContext) -> str:
            return instruction

        llm_agent = LlmAgent(
            name=agent,
            model=model,
            instruction=provide,
            generate_content_config=types.GenerateContentConfig(temperature=0),
        )
        return _run_sync(_run_agent(llm_agent, prompt))


async def _run_agent(agent: LlmAgent, prompt: str) -> str:
    runner = InMemoryRunner(agent=agent, app_name="contribution_buddy")
    session = await runner.session_service.create_session(app_name="contribution_buddy", user_id="me")
    parts: list[str] = []
    message = types.Content(role="user", parts=[types.Part(text=prompt)])
    async for event in runner.run_async(user_id="me", session_id=session.id, new_message=message):
        if event.content and event.content.parts and not event.partial:
            parts.extend(p.text for p in event.content.parts if p.text and not p.thought)
    await runner.close()
    text = "".join(parts).strip()
    if not text:
        raise BrainError("the model returned an empty answer")
    return text


def _run_sync(coro: Any) -> str:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return str(asyncio.run(coro))
    # Called from inside a running loop (for example from an ADK tool): use a worker thread.
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return str(pool.submit(asyncio.run, coro).result())


def load_cassette(path: Path) -> dict[str, str]:
    return dict(json.loads(path.read_text())) if path.exists() else {}
