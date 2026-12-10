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
`explain` and `setup`, which were run separately, and has an offline end-to-end test). A full setup on a third-party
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

## Quality checks, 2026-12-09

Groq `gpt-oss-120b`, with a `GITHUB_TOKEN`.

### Issue Finder: 10 suggested issues, checked by hand

Each issue's state, assignees, linked PRs, latest comments and the project's merged PRs were read
directly from GitHub.

First run: **5 of 10** free and active. The 5 misses:

| Issue | Why it was not free |
| --- | --- |
| PowerGridModel/power-grid-model-io#122 | "Would it be OK if I start…" answered "Sure, you can create a PR", and that person is still working on it |
| Under-Research-Labs/SNAGLINE#984 | A commenter set out how they would fix it ("I would add the validator…") |
| dllm-labs/mojo-dllm#94 | The maintainer offered it to a named person and is waiting for their answer |
| kubestellar/console-marketplace#1201 | Claimed by bots, shown by the labels `hive/claimed-by-scanner` and `stage/020-claimed` |
| alexta69/metube#994 | Closed after the search ran |

Fixes: the issue's current state and labels are read at check time; labels such as "claimed", "in
progress" or "reserved" mark it taken; new claim phrases cover asking to start, saying how you will
fix it, and a maintainer offering or approving.

Second run: **8 of 10** free and active (11 claimed issues left out, up from 6). Of the other two,
inference-sim/sim2real#658 was labelled `stage/stalled` (no merged PR in 64 days) and
bibek200620/Omnix-CLI#74 probably has someone working on it (a detailed test run was posted the
same day). Issues labelled stalled, blocked, won't fix, duplicate or invalid are now left out, and
owners take turns so one person's projects cannot fill the list.

### Sources: every link opens

`buddy eval links --top 5 --explain 3 --review https://github.com/psf/requests/pull/3884` ran
`find`, `explain` on 3 issues and `review`, and opened every link they showed: **21 of 21 open**.
Results are in `results/link-check.json`.

### Setup Helper: 10 real projects

Run on 2026-12-08 and 2026-12-09 with `scripts/setup_check.sh --yes`, using Groq for the Fixer
agent. Target: 7 of 10 projects end with tests running in the sandbox. Result: **10 of 10**.
The setup notes and logs for each project are in [setup-check/](setup-check/).

| Project | Time | Steps | Tests |
| --- | --- | --- | --- |
| psf/requests | 212s | 4 of 4 | ran: 615 passed, 4 failed (Docker Desktop's network) |
| marshmallow-code/marshmallow | 19s | 3 of 3 | all passed |
| arrow-py/arrow | 139s | 4 of 4 | all passed |
| more-itertools/more-itertools | 41s | 2 of 2 | all passed |
| chalk/chalk | 125s | 2 of 2 | all passed |
| expressjs/morgan | 87s | 3 of 3 | all passed |
| pallets/click | 64s | 4 of 4 | all passed |
| Textualize/rich | 35s | 3 of 3 | all passed |
| python-attrs/attrs | 54s | 3 of 3 | ran: 1417 passed, 3 failed (version tests reject the `dev50` version of an unreleased checkout) |
| tqdm/tqdm | 637s | 4 of 5 | ran: 168 passed, 1 failed (`tox` failed on a coverage upload, so the buddy fell back to `pytest`) |

The first run reached the tests in 6 of 10. The four failures led to these fixes:

- **click:** the buddy picked `tox r -e stress` (timed out) and `tox r -e random`. Stress, random,
  docs, watch and release commands are no longer treated as the test suite, and plain runners such
  as `pytest` are preferred.
- **attrs:** `uv sync` failed because setuptools-scm needs Git to read the version. Added a
  built-in fix that installs Git. Its tests then ran after a second fix (installing `hypothesis`),
  which is now counted as "tests ran" instead of "failed".
- **tqdm:** a missing system library (`libtk8.6.so`). Added a built-in fix for common missing
  libraries. `tox` then failed on a coverage upload, so a plain `pytest` step now backs up a
  wrapper like `tox` when the docs only name the wrapper.
- **rich:** `uv pip install -r requirements.txt` named a file the repository no longer has, and its
  failure stopped the tests. Steps that use a missing file are now skipped, and the tests run as
  long as one install step worked.
- The sandbox now sets `LANG=C.UTF-8`, which some tests need for non-ASCII file names.
