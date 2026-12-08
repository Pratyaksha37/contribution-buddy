"""Save the GitHub answers cached by a live run as small, offline test data.

Usage: uv run python scripts/record_github.py <BUDDY_HOME of the live run> <output.json>
Only the fields the buddy reads are kept, and long texts are shortened.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import sys
from typing import Any


def _user(u: Any) -> Any:
    return {"login": u.get("login")} if isinstance(u, dict) else u


def _text(t: Any, n: int) -> Any:
    return t[:n] if isinstance(t, str) else t


def slim_item(x: dict[str, Any]) -> dict[str, Any]:
    keep: dict[str, Any] = {}
    for k in (
        "number",
        "title",
        "html_url",
        "repository_url",
        "created_at",
        "updated_at",
        "merged_at",
        "comments",
        "author_association",
        "state",
        "event",
        "language",
        "fork",
        "topics",
        "default_branch",
        "path",
        "type",
    ):
        if k in x:
            keep[k] = x[k]
    if "body" in x:
        keep["body"] = _text(x["body"], 400)
    if "labels" in x:
        keep["labels"] = [{"name": lbl["name"]} if isinstance(lbl, dict) else lbl for lbl in x["labels"]]
    if "assignees" in x:
        keep["assignees"] = [_user(a) for a in x["assignees"] or []]
    if "user" in x:
        keep["user"] = _user(x["user"])
    if "pull_request" in x:
        keep["pull_request"] = {}
    if "source" in x and isinstance(x["source"], dict):
        issue = x["source"].get("issue") or {}
        keep["source"] = {"issue": {k: issue[k] for k in ("html_url", "state", "number") if k in issue}}
        if "pull_request" in issue:
            keep["source"]["issue"]["pull_request"] = {}
    return keep


def slim(value: Any) -> Any:
    if isinstance(value, list):
        return [slim_item(v) if isinstance(v, dict) else v for v in value]
    if isinstance(value, dict) and "items" in value:
        return {"total_count": value.get("total_count"), "items": slim(value["items"])}
    if isinstance(value, dict) and "tree" in value:
        return {"tree": [{"path": t["path"], "type": t["type"]} for t in value["tree"]]}
    if isinstance(value, dict):
        return slim_item(value)
    return value


def main(home: str, out: str) -> None:
    db = sqlite3.connect(f"{home}/buddy.sqlite3")
    rows = db.execute("SELECT key, value, created_at FROM cache WHERE ns = 'github' ORDER BY key").fetchall()
    recorded_at = dt.datetime.fromtimestamp(max(r[2] for r in rows), dt.UTC).isoformat()
    data = {"recorded_at": recorded_at, "responses": {k: slim(json.loads(v)) for k, v, _ in rows}}
    with open(out, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    print(f"{len(rows)} answers recorded at {recorded_at} -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
