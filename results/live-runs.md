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
