# Live runs

Runs against the real GitHub API, recorded so the offline tests can replay them.

## buddy find, 2026-12-08 (FR-02 to FR-05)

- Profile: Python, beginner, interests "cli, testing". No `GITHUB_TOKEN`, so the buddy checked 6 issues.
- Issues came from **5 repositories**: gaurjin/omna-plugin, Hoaiduc195/rhinotape, neuml/txtai,
  kubestellar/console-marketplace and mateopinto56-go/agent-ops-toolkit.
- 2 issues were correctly left out as taken: agent-ops-toolkit#8 (linked open PR #11 and a recent
  "can I work on this" comment) and console-marketplace#1229 (linked open PR #1232).
- GitHub's unauthenticated limit (60 requests an hour) ran out before the last 2 issues were checked.
  The buddy now says so on those issues instead of showing them as free.
- The answers are saved in `fixtures/github/finder_live.json` (made with `scripts/record_github.py`).

## Live Gemini runs, 2026-12-08

Free-tier key from Google AI Studio, default model `gemini-3.5-flash`, no `GITHUB_TOKEN`.

| Command | Result | Time |
| --- | --- | --- |
| `buddy explain-log` on a real failing pytest log | Correct cause (subtraction instead of addition), quoted the two log lines it used | 70 s first try (model busy), 1 s cached |
| `buddy chat`: "what rules does this project have?" on `fixtures/coach-project` | Coordinator handed off to the PR Coach; AI-use policy first, every rule with its file and line | 22 s |
| `buddy setup fixtures/projects/py-undeclared-yaml` | Missing package found and fixed; 2 of 2 steps worked in a fresh sandbox | 7 s |
| `buddy setup fixtures/projects/py-needs-database` | Failed as expected; 3 fixes tried and listed, reason recorded. Model was busy (503) once; the buddy waited 15 s and went on | 52 s |
| `buddy explain Dash10107/dsa-cheatsheet#24` | Plain-words summary and steps, no code; 3 related files, all real, each linked | 39 s after a 390 s GitHub rate-limit wait |

What the runs changed:

- `gemini-flash-latest` returned 503 "high demand" most of the time, so the default is now
  `gemini-3.5-flash` with `gemini-3.5-flash-lite` as backup. Busy (503) errors are retried like rate limits.
- Library tracebacks are hidden; errors are one short line (`BUDDY_DEBUG=1` shows them).
- The first database sample only checked the variable's name, so the model "fixed" it with a fake
  URL. The sample now needs a real server, and the buddy correctly reports it as failed.

## Live Groq runs, 2026-12-08

Free-tier Groq key, model `groq/openai/gpt-oss-120b` unless noted.

| Command | Result | Time |
| --- | --- | --- |
| `buddy explain-log` on the same failing log | Correct cause, quoted the two log lines | 6.5 to 7 s (`qwen3.8-27b`: 5.4 s) |
| `buddy chat`: rules of `fixtures/coach-project` | Handed off to the PR Coach; all 8 rules with file and line, AI-use policy first. `qwen3.8-27b` failed at the tool call | 8.5 s |
| Same chat, 3 runs in a row | 1st correct; 2nd asked for a GitHub link instead of the local path (tool descriptions fixed after); 3rd hit Groq's per-minute limit | — |
| `buddy setup fixtures/projects/py-needs-database` | Failed as expected, reason recorded; the Fixer repeated one fix, so repeats are now skipped | 15 s (Gemini: 52 s) |

## Full live check, 2026-12-09

Groq `gpt-oss-120b`, Docker running, no `GITHUB_TOKEN`.

| Command | Result | Fixed after the run |
| --- | --- | --- |
| `buddy check` on a clone of `fixtures/coach-project` with a rule-breaking commit | Caught commit format, missing sign-off, missing tests and changelog; good PR draft (12 s) | Ruff now runs from the `[tool.ruff]` config when the docs name no lint command; sandbox results are listed; the "I added tests" checkbox is checked too |
| `buddy draft-pr` | Template filled, unknown sections left for the user | — |
| `buddy eval setup` | 4 of 5 sample projects work; `py-needs-database` fails with its reason (37 s) | — |
| `buddy steps https://github.com/psf/requests` | Cloned and listed steps | It picked the README's `pip install requests` (the published package) and a build step from `publish.yml`; user installs of the project itself and release workflows are now skipped |
| `buddy profile --github octocat` | Profile built from public repositories | — |
| `buddy review psf/requests#3884` | 4 comments explained, each linked (11 s) | A Codecov comment was treated as a review ("you can merge as is"); bot and service accounts are now left out |
| `buddy explain psf/requests#6711` | Correct summary, 2 real files linked, steps, no code (10 s) | — |
| `buddy find --top 5` | 4 projects checked, 3 claimed issues left out (21 s) | All 3 results came from one project; projects now take turns, so the few issues checked without a token span more projects |
| `adk web` | Starts and lists `contribution_buddy`; team built on Groq with all 11 tools | — |

Not run live: `buddy start` (GitHub's hourly limit was nearly used up; it combines `profile`, `find`,
`explain` and `setup`, which were run separately, and has an offline end-to-end test), . A full setup on a third-party
project was run afterwards with the user's approval (below).

## buddy setup psf/requests, 2026-12-09 (run with the user's approval)

| Run | Result | Time |
| --- | --- | --- |
| First | Installs and pre-commit worked (the Fixer installed Git for pre-commit). The test suite ran (612 passed, 6 failed, 1 error) but was reported as "tests did not run". The Fixer then tried `pip install "requests<3"` and `pip install -U requests`, which replaced the cloned code with the published package and broke the second test command, `make test` | 563 s |
| After the fixes | 4 of 4 steps worked; tests ran, 615 passed, 4 failed; all steps passed again in a fresh sandbox | 248 s |

What changed:

- A test suite that runs to the end with some failing tests now counts as working ("ran"). No fixes
  are tried, and the notes list the tests that already fail, so a beginner knows they did not cause them.
- Fixes that install or remove the project's own package (`pip install requests`, `pip install -U
  requests urllib3`, `pip uninstall requests`) are not run.
- Once the tests have run, a second test command (`make test`) is skipped and noted.
