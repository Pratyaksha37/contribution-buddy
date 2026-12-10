# Contribution Buddy

[![CI](https://github.com/Pratyaksha37/contribution-buddy/actions/workflows/ci.yml/badge.svg)](https://github.com/Pratyaksha37/contribution-buddy/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

A command-line assistant that guides beginners through their first open-source contribution, from
choosing an issue to getting the pull request accepted.

Contribution Buddy is built on [Google's Agent Development Kit (ADK)](https://google.github.io/adk-docs/)
and runs entirely on free tools: Groq or Gemini free-tier models, the public GitHub API, and Docker.
It explains and guides; it never writes your fix and never posts anything on your behalf.

## Contents

- [Why](#why)
- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [Safety and privacy](#safety-and-privacy)
- [Project status](#project-status)
- [Development](#development)
- [License](#license)

## Why

Most first-time contributors give up at one of three points:

1. **Choosing an issue.** Many "good first issues" are already claimed or sit in inactive projects.
2. **Setting up the project.** Setup instructions are often incomplete or out of date.
3. **Getting the PR accepted.** Each project has its own rules for commits, tests, changelogs and
   AI use, and they are easy to miss.

Contribution Buddy helps at each of these points and cites the source of every fact it shows,
so you can check it yourself.

## Features

**Issue Finder**

- Builds a skills profile from a few questions or from your public GitHub profile.
- Finds open issues labelled `good first issue` or `help wanted` in your languages.
- Leaves out issues that are already claimed: assigned, linked to an open PR, or with a recent
  "I'll take this" comment.
- Ranks issues by fit, freshness and project health (how recently PRs were merged and how quickly
  maintainers reply), and explains each ranking with links.
- Explains an issue in plain words and points to the files to read, without writing the fix.

**Setup Helper**

- Finds setup steps in the README, CONTRIBUTING guide, Makefile, package files and CI config,
  each with its file and line.
- Runs them in a locked-down Docker container, after you approve the commands.
- When a step fails, reads the error and tries up to three fixes.
- Writes `SETUP-NOTES.md` with the steps that worked (re-checked in a fresh container) and the
  ones that did not, with the reason.

**PR Coach**

- Reads the project's rules: contributing guide, PR template, code style, commit format and
  AI-use policy.
- Checks your local change against them and runs the project's tests and linters in the sandbox.
- Explains failing tests and CI logs in plain words, quoting the log lines it relied on.
- Drafts a PR description that fills in the project's template.
- Explains each review comment on your PR and suggests what to change.

### Example

```console
$ buddy rules ./my-clone
This project has rules about AI tools. Read them before you submit:
  - If you used AI tools such as ChatGPT or Copilot, you must say so in the PR description
    and check every line yourself.    (CONTRIBUTING.md:16)

[commit_format] Commit messages must follow Conventional Commits, for example fix: handle empty carts.    (CONTRIBUTING.md:9)
[dco] Sign off every commit (git commit -s) to agree to the Developer Certificate of Origin.    (CONTRIBUTING.md:10)
[tests] Every pull request must include tests for the code it changes.    (CONTRIBUTING.md:7)
[changelog] Please add a changelog entry in CHANGELOG.md under "Unreleased".    (CONTRIBUTING.md:8)
[style] Code must be formatted with Ruff before you open a pull request.    (CONTRIBUTING.md:11)
...
```

## How it works

A coordinator agent passes each request to one of three specialist agents. Plain code gathers the
facts (GitHub data, repository files, sandbox output); the model is used only for judgment and
plain-language explanations, and its answers are checked before they are shown.

```text
                 buddy CLI  /  adk web
                          |
                   Coordinator agent
        __________________|__________________
       |                  |                  |
  Issue Finder       Setup Helper         PR Coach
       |__________________|__________________|
                          |
  GitHub API (read-only) · Docker sandbox · Groq / Gemini · SQLite cache
```

## Requirements

- Python 3.12 or later and [uv](https://docs.astral.sh/uv/)
- Docker Desktop or Docker Engine, running (needed for `setup`, `check` and `start`)
- A free model API key, either of:
  - [Groq](https://console.groq.com/keys) (recommended: answers in seconds on the free tier)
  - [Google AI Studio](https://aistudio.google.com/apikey) for Gemini
- Optional: a [GitHub personal access token](https://github.com/settings/tokens) with no scopes,
  to raise the GitHub API limit from 60 to 5,000 requests an hour

No credit card is needed for any of these.

## Installation

```bash
git clone https://github.com/Pratyaksha37/contribution-buddy.git
cd contribution-buddy
uv sync
```

Check that it works:

```bash
uv run buddy --help
```

## Configuration

Keys are read from environment variables and are never logged or written to disk. A simple way to
keep them out of the repository is a private file in your home folder:

```bash
mkdir -p ~/.config/contribution-buddy
cat > ~/.config/contribution-buddy/env <<'EOF'
export GROQ_API_KEY=your-groq-key
# export GOOGLE_API_KEY=your-gemini-key
# export GITHUB_TOKEN=your-github-token
EOF
chmod 600 ~/.config/contribution-buddy/env
```

Then load it in each new terminal before running the buddy:

```bash
source ~/.config/contribution-buddy/env
```

| Variable | Description | Default |
| --- | --- | --- |
| `GROQ_API_KEY` | Groq API key. When set, Groq is the main model. | — |
| `GOOGLE_API_KEY` | Gemini API key (`GEMINI_API_KEY` also works). | — |
| `GITHUB_TOKEN` | GitHub token for a higher rate limit. | — |
| `BUDDY_MODEL` | Main model. Names starting with `gemini` use Gemini; others go through LiteLLM (for example `groq/...`). | `groq/openai/gpt-oss-120b` with a Groq key, else `gemini-3.5-flash` |
| `BUDDY_FALLBACK_MODEL` | Model used when the main one is busy or out of quota. Set it to empty to turn it off. | `gemini-3.5-flash` if both keys are set, else a smaller model from the same provider |
| `BUDDY_SANDBOX_ENGINE` | Container engine. Only `docker` is tested; `podman` is accepted but untested. | `docker` |
| `BUDDY_HOME` | Where the cache, profile and clones are stored. | `~/.contribution-buddy` |
| `BUDDY_DEBUG` | Set to `1` to show library logs and tracebacks. | off |

Without any model key, the buddy still works for everything that does not need a model:
finding and ranking issues, listing setup steps, built-in setup fixes, and reading project rules.

## Usage

### Guided mode

```bash
uv run buddy start
```

Walks you through the whole journey: profile, choosing an issue, understanding it, and setting up
the project.

### Chat

```bash
uv run buddy chat
```

Describe where you are ("I want a Python issue", "set up this repo", "is my PR ready?") and the
coordinator hands you to the right helper. The same agents are also available in ADK's browser UI:

```bash
uv run adk web src/buddy/adk_apps
```

### Commands

| Step | Command | What it does |
| --- | --- | --- |
| Profile | `buddy profile` | Create or edit your skills profile (`--github <username>` to read it from GitHub) |
| Find | `buddy find` | List open, unclaimed issues that fit you, with reasons and links |
| Understand | `buddy explain <issue-url>` | Explain an issue and list the files to read |
| Set up | `buddy steps <repo>` | List setup steps with their source file and line |
| | `buddy setup <repo>` | Run them in the sandbox, fix what it can, write `SETUP-NOTES.md` |
| Check | `buddy rules <path>` | Show the project's rules, AI-use policy first |
| | `buddy check <path> --issue <issue-url>` | Check your change, run tests, draft the PR description |
| | `buddy draft-pr <path>` | Draft only the PR description |
| | `buddy explain-log <file>` | Explain a failing test log (`--pr <pr-url>` for CI logs) |
| Review | `buddy review <pr-url>` | Explain each review comment and what to change |

`<repo>` can be a GitHub link or a local folder. Run `uv run buddy <command> --help` for all options.

## Safety and privacy

- **Sandboxed commands.** Setup and test commands run only inside a Docker container with no
  access to your home folder, SSH keys or environment variables, and with memory, CPU and time
  limits. You approve the commands before the first run.
- **Refused commands.** Commands that could affect your machine or other people, such as `sudo`,
  piping downloads into a shell, `git push`, or writing outside the project, are never run.
- **Read-only on GitHub.** The buddy never comments, opens pull requests or contacts maintainers.
- **Untrusted text.** Issues, comments, READMEs and logs are treated as data, never as
  instructions to the agents.
- **What is sent to the model.** Only public repository data and your own change. Free tiers may
  use prompts to improve the provider's models.

## Project status

All three helpers and the coordinator are built and covered by offline tests. Live runs against GitHub, Groq and Gemini are recorded in
[results/live-runs.md](https://github.com/Pratyaksha37/contribution-buddy/blob/main/results/live-runs.md).

### Results of the quality checks

| Part | Check | Target | Result |
| --- | --- | --- | --- |
| Issue Finder | Of 10 suggested issues, how many are really free and in an active project (checked by hand) | 8 of 10 | **8 of 10** (5 of 10 before the fixes the first check led to) |
| Setup Helper | Of 10 real projects, how many end with tests running in the sandbox | 7 of 10 | **10 of 10** (6 of 10 before the fixes the first run led to) |
| Sources | Every link the buddy shows opens | All | **21 of 21** across `find`, `explain` and `review` |

See [results/live-runs.md](https://github.com/Pratyaksha37/contribution-buddy/blob/main/results/live-runs.md) for every case.

## Development

```bash
uv sync
uv run ruff check src tests     # lint
uv run ruff format src tests    # format
uv run mypy                     # type check (strict)
uv run pytest                   # tests
```

The tests run offline on recorded GitHub data and a scripted stand-in model, so they need no keys.
Tests marked `docker` start real containers and are skipped when Docker is not running.
The current suite has 147 tests with 89% line coverage.

```text
src/buddy/
  agents/     coordinator, specialist agents and their tools
  finder/     profile, issue search, taken check, project health, ranking
  setup/      step reader, sandbox, command policy, fixer, setup notes
  coach/      rules reader, change checker, log and review explainers, PR writer
  github/     read-only GitHub client with caching
  models/     model wrapper: caching, retries, backup model
  store/      SQLite storage for cache, profile and run history
  cli.py      command-line interface
tests/        unit, sandbox-safety, untrusted-text and CLI tests
fixtures/     sample projects and recorded GitHub data
```

## License

[MIT](https://github.com/Pratyaksha37/contribution-buddy/blob/main/LICENSE)
