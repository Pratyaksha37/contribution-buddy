#!/bin/bash
# Quality check for the Setup Helper: run `buddy setup` on 10 real projects and record the result.
# Each project's commands are shown first and run only after you approve them (type y).
# Pass --yes to approve every project's commands up front.
# Needs Docker running and your keys loaded:  source ~/.config/contribution-buddy/env
#
#   scripts/setup_check.sh [--yes] [output-folder] [owner/repo ...]
set -u
yes=()
if [ "${1:-}" = "--yes" ]; then yes=(--yes); shift; fi
out=${1:-results/setup-check}
shift || true
repos=("$@")
if [ ${#repos[@]} -eq 0 ]; then
  repos=(psf/requests pallets/click python-attrs/attrs tqdm/tqdm Textualize/rich
         marshmallow-code/marshmallow arrow-py/arrow more-itertools/more-itertools chalk/chalk expressjs/morgan)
fi
mkdir -p "$out"
: > "$out/summary.txt"
for repo in "${repos[@]}"; do
  name=${repo//\//__}
  echo "=== $repo"
  start=$(date +%s)
  uv run buddy setup "https://github.com/$repo" "${yes[@]}" --timeout 600 --notes "$out/$name.md" 2>&1 | tee "$out/$name.log"
  result=$(grep -E "steps worked|Error" "$out/$name.log" | tail -1)
  echo "$repo | $(( $(date +%s) - start ))s | $result" >> "$out/summary.txt"
done
echo
cat "$out/summary.txt"
