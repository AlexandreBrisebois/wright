#!/usr/bin/env python3
"""Find worktrees that are safe to remove, and reclaim their disk.

  worktree.py                     audit: one row per worktree, with a verdict
  worktree.py --base origin/main  what "merged" means (default: main, else master)
  worktree.py --clean             remove the SAFE ones (worktree + merged branch)
  worktree.py --format json

Long swarm sessions leave a worktree (plus node_modules, bin/obj, venvs) per
worker. A worktree is SAFE to remove only when every one of these holds:

  merged      its branch head is already in the base (nothing would be lost)
  clean       no uncommitted or untracked changes
  unleased    no live lease names its worker (nobody is still using it)
  unlocked    not `git worktree lock`ed, and not the worktree running this

Anything else is KEEP, with the reason. Uncommitted work is never removed: it
waits for a person's decision. --clean deletes a branch only with `git branch -d`,
which refuses unmerged branches, and then runs `git worktree prune`.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness_lib import ROOT  # noqa: E402
import lease  # noqa: E402


def git(cwd: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and proc.returncode:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout.strip() if proc.returncode == 0 else ""


def worktrees(root: Path) -> list[dict]:
    out: list[dict] = []
    cur: dict[str, str | bool] = {}
    for line in git(root, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not line:
            if cur:
                out.append(cur)
            cur = {}
            continue
        key, _, val = line.partition(" ")
        cur[key] = val or True
    return out


def default_base(root: Path) -> str:
    for ref in ("main", "master", "origin/main", "origin/master"):
        if git(root, "rev-parse", "--verify", "--quiet", ref, check=False):
            return ref
    return "HEAD"


def size_mb(path: Path) -> float:
    try:
        out = subprocess.run(["du", "-sk", str(path)], capture_output=True, text=True, timeout=60).stdout
        return round(int(out.split()[0]) / 1024, 1)
    except (subprocess.SubprocessError, ValueError, IndexError):
        return 0.0


def audit(root: Path, base: str) -> list[dict]:
    here = Path(git(root, "rev-parse", "--show-toplevel")).resolve()
    trees = worktrees(root)
    main_tree = Path(trees[0]["worktree"]).resolve() if trees else here
    live = lease.live_leases(root)
    rows = []
    for t in trees[1:]:
        path = Path(t["worktree"]).resolve()
        branch = str(t.get("branch", "")).removeprefix("refs/heads/")
        reasons = []
        if t.get("prunable"):
            rows.append({"path": str(path), "branch": branch, "verdict": "SAFE", "reasons": ["directory is gone (prune)"],
                         "size_mb": 0.0, "prunable": True})
            continue
        if path == here or path == main_tree:
            reasons.append("this is the worktree running the audit")
        if t.get("locked"):
            reasons.append("locked")
        head = str(t.get("HEAD", ""))
        if not head or subprocess.run(["git", "merge-base", "--is-ancestor", head, base], cwd=root).returncode:
            ahead = git(root, "rev-list", "--count", f"{base}..{head}", check=False) if head else "?"
            reasons.append(f"not merged into {base} ({ahead} commits ahead)")
        dirty = git(path, "status", "--porcelain", check=False)
        if dirty:
            reasons.append(f"uncommitted work ({len(dirty.splitlines())} paths): waits for a decision")
        names = {str(path), path.name, branch, branch.rsplit("/", 1)[-1]}
        holders = sorted({entry["worker"] for entry in live if entry["worker"] in names})
        if holders:
            reasons.append(f"live lease held by {', '.join(holders)}")
        rows.append({"path": str(path), "branch": branch, "verdict": "KEEP" if reasons else "SAFE",
                     "reasons": reasons or [f"merged into {base}, clean, unleased"], "size_mb": size_mb(path),
                     "prunable": False})
    return rows


def clean(root: Path, rows: list[dict]) -> list[str]:
    done = []
    for r in rows:
        if r["verdict"] != "SAFE":
            continue
        if not r["prunable"]:
            res = subprocess.run(["git", "worktree", "remove", r["path"]], cwd=root, capture_output=True, text=True)
            if res.returncode:
                done.append(f"skipped {r['path']}: {res.stderr.strip()}")
                continue
            if Path(r["path"]).exists():  # ignored build output left behind
                shutil.rmtree(r["path"], ignore_errors=True)
        if r["branch"]:
            res = subprocess.run(["git", "branch", "-d", r["branch"]], cwd=root, capture_output=True, text=True)
            note = "" if res.returncode == 0 else f" (kept branch {r['branch']}: {res.stderr.strip()})"
        else:
            note = ""
        done.append(f"removed {r['path']} ({r['size_mb']} MB){note}")
    git(root, "worktree", "prune", check=False)
    return done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base")
    ap.add_argument("--clean", action="store_true")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    try:
        rows = audit(root, args.base or default_base(root))
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.format == "json":
        print(json.dumps(rows, indent=2))
    else:
        if not rows:
            print("no extra worktrees")
        for r in rows:
            print(f"{r['verdict']:<5} {r['size_mb']:>8} MB  {r['path']}  [{r['branch'] or 'detached'}]")
            for reason in r["reasons"]:
                print(f"        {reason}")
        safe = [r for r in rows if r["verdict"] == "SAFE"]
        if safe and not args.clean:
            print(f"\n{len(safe)} safe to remove ({sum(r['size_mb'] for r in safe):.1f} MB): "
                  "python3 scripts/harness/worktree.py --clean")
    if args.clean:
        for line in clean(root, rows):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
