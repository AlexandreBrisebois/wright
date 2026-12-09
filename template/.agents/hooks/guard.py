#!/usr/bin/env python3
"""PreToolUse guard: protected paths and file leases.

Reads the host's hook JSON on stdin and prints a Claude Code permission
decision for the edit target:

  deny  path matches a `deny` rule in .agents/protected-paths
  deny  another worker holds a live lease on the path (scripts/harness/lease.py)
  ask   path matches an `ask` rule
  ask   this worker holds leases and the path is outside all of them

Paths and the worker's identity are taken from the checkout that contains the
edited file (the main checkout or any worktree, beside the project or nested in
it), so leases hold inside worktrees. Identity: $WRIGHT_WORKER, else <name> for a
checkout on branch swarm/<name> (see scripts/harness/lease.py).

Unknown input never blocks: the guard fails open, and CI remains the
enforcement of record.

protected-paths format, one rule per line, first match wins:
    <ask|deny>  <glob relative to repo root>  <reason shown to the user>
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
RULES = ROOT / ".agents/protected-paths"
sys.path.insert(0, str(ROOT / "scripts/harness"))


def load_rules(rules_file: Path = RULES) -> list[tuple[str, str, str]]:
    """protected-paths, then each pack's fragment in protected-paths.d/ (first match wins)."""
    rules: list[tuple[str, str, str]] = []
    folder = rules_file.parent / "protected-paths.d"
    files = [rules_file] + (sorted(folder.iterdir()) if folder.is_dir() else [])
    for raw in (line for f in files if f.is_file() for line in f.read_text(encoding="utf-8").splitlines()):
        line = raw.split("#", 1)[0].strip()
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0] in ("ask", "deny"):
            rules.append((parts[0], parts[1], parts[2]))
    return rules


def protected(rel: str, rules_file: Path = RULES) -> tuple[str, str] | None:
    from harness_lib import glob_match  # noqa: PLC0415
    for decision, glob, reason in load_rules(rules_file):
        if glob_match(rel, glob):
            return decision, f"{rel} is protected ({glob}): {reason}"
    return None


def leased(rel: str, checkout: Path = ROOT) -> tuple[str, str] | None:
    import lease  # noqa: PLC0415
    leases = lease.live_leases(checkout)
    if not leases:
        return None
    me = lease.default_worker(checkout)
    other = next((entry for entry in leases if entry["worker"] != me and any(lease.overlaps(rel, p) for p in entry["paths"])), None)
    if other:
        mins = int((other["expires"] - time.time()) / 60)
        return "deny", (f"{rel} is leased by {other['worker']} for {mins} more min. "
                        "Stay in your owned files; ask the lead to re-plan if you need it.")
    mine = [entry for entry in leases if entry["worker"] == me]
    if mine and not any(lease.overlaps(rel, p) for entry in mine for p in entry["paths"]):
        return "ask", f"{rel} is outside the files leased by {me}; editing it widens your slice."
    return None


def main() -> int:
    try:
        event = json.load(sys.stdin)
        tool_input = event.get("tool_input") or {}
        target = tool_input.get("file_path") or tool_input.get("notebook_path")
        if not target:
            return 0
        import lease  # noqa: PLC0415
        path = Path(target)
        if not path.is_absolute():
            path = Path(event.get("cwd") or ROOT) / path
        path = path.resolve()
        # Judge the edit inside the checkout that holds the file: a worker's
        # worktree may sit beside the project or nested inside it.
        checkout = lease.worktree_root(path) or ROOT.resolve()
        rel = os.path.relpath(path, checkout).replace(os.sep, "/")
        if rel.startswith(".."):
            return 0
        rules = checkout / ".agents/protected-paths"
        hits = [h for h in (protected(rel, rules if rules.is_file() else RULES), leased(rel, checkout)) if h]
    except Exception:  # fail open: a broken guard must not wedge the session
        return 0
    if not hits:
        return 0
    decision, reason = next((h for h in hits if h[0] == "deny"), hits[0])
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
