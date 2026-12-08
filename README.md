# contribution-buddy

A command-line buddy that helps beginners make their first open-source contribution:
**find** a good issue, **set up** the project, and **submit** a PR the project will accept.
Built on [Google's Agent Development Kit (ADK)](https://google.github.io/adk-docs/) and free tools only.
See [docs/PRD.md](docs/PRD.md) for the full plan.

## Status

| Part | Requirements | State |
| --- | --- | --- |
| Setup Helper | FR-07 to FR-10 | Built and tested |
| PR Coach | FR-11 to FR-15 | Built and tested |
| Issue Finder | FR-01 to FR-06 | Built and tested (offline, plus one live run: [results/live-runs.md](results/live-runs.md)) |
| Coordinator | `buddy start`, `buddy chat`, `adk web` | Built and tested |

## Install

```sh
uv sync
```

The Setup Helper needs Docker (or Podman with `BUDDY_SANDBOX_ENGINE=podman`) running.
The model is optional for setup: built-in fixes work without it. To use Gemini's free tier, get a key
from Google AI Studio and set `GOOGLE_API_KEY`.

## Use

```sh
uv run buddy profile                                    # or: buddy profile --github <username>
uv run buddy find                                       # free, fitting issues in active projects, with reasons
uv run buddy explain <issue-url>                        # the issue in plain words and the files to read

uv run buddy steps https://github.com/owner/project     # list setup steps with their source file and line
uv run buddy setup https://github.com/owner/project     # try them in a sandbox and write SETUP-NOTES.md
uv run buddy eval setup                                 # run the Setup Helper on the sample projects

uv run buddy rules path/to/clone                        # the project's rules, AI-use policy first
uv run buddy check path/to/clone --issue <issue-url>    # check your change, run tests, draft the PR
uv run buddy draft-pr path/to/clone                     # only the PR description
uv run buddy explain-log test-output.txt                # explain a failing log (or --pr <pr-url> for CI)
uv run buddy review <pr-url>                            # explain each review comment

uv run buddy start                                      # guided: profile -> issue -> explanation -> setup
uv run buddy chat                                       # talk to the coordinator agent (needs GOOGLE_API_KEY)
uv run adk web src/buddy/adk_apps                       # the same agents in ADK's browser UI
```

The buddy never posts on GitHub. Commands only run inside the sandbox, and only after you approve them.

## Settings

| Variable | Meaning |
| --- | --- |
| `GOOGLE_API_KEY` | Gemini API key from Google AI Studio (free tier) |
| `BUDDY_MODEL` | Model name, default `gemini-3.5-flash` |
| `BUDDY_FALLBACK_MODEL` | Model used when the main one is busy or out of free quota, default `gemini-3.5-flash-lite`. A non-Gemini name such as `groq/llama-3.3-70b-versatile` goes through LiteLLM (needs the `backup` extra); empty turns the backup off |
| `GITHUB_TOKEN` | Optional, raises GitHub's rate limit; never logged |
| `BUDDY_HOME` | Where the cache and clones live, default `~/.contribution-buddy` |
| `BUDDY_DEBUG` | Set to `1` to show library logs and tracebacks |
| `BUDDY_LLM_MODE` | `live`, `record` or `replay` (recorded answers, used by tests) |

## Development

```sh
uv run ruff check src tests && uv run mypy && uv run pytest
```

Tests marked `docker` run real containers and are skipped when Docker is not running.
All other tests run offline, on recorded GitHub data and a scripted stand-in model.
Last run: 118 tests passed, 87% line coverage for the offline tests.

See [docs/architecture.md](docs/architecture.md), [docs/decisions.md](docs/decisions.md) and
[docs/limitations.md](docs/limitations.md).
