#!/usr/bin/env python3
"""File leases: mechanical ownership for parallel writers.

Leases live in the git common dir (<repo>/.git/wright/leases.json), so every
worktree of the repository sees the same claims. The guard hook denies an edit
to a file another worker holds, and asks before a leased worker edits outside
its own claims.

  lease.py claim  --worker api --ttl 4h src/api/ tests/api/test_orders.py
  lease.py claim  --worker saved --feature saved-list   # a feature's paths + tests
  lease.py check  --worker api --base main   # did branch swarm/api stay in api's lease?
  lease.py renew  --worker api --ttl 4h
  lease.py release --worker api            # all of api's claims
  lease.py list [--json]
  lease.py who src/api/orders.py

Paths are repo-relative. A path ending in "/" claims a whole folder. A claim
fails, naming the holder, if it overlaps another worker's live lease, so a
lead can claim every worker's files up front and get a disjointness check for
free. Worker identity: --worker, else $WRIGHT_WORKER, else <name> when the
checkout is on branch swarm/<name>, else the worktree path.

`check` is the backstop for hosts without the guard hook: it compares the files a
worker's branch changed (since its merge-base with --base) with the worker's
lease. A file leased by another worker fails; an unleased file outside the
lease is reported as a widened slice (the guard asked about it) but passes.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def store_dir(root: Path) -> Path:
    out = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=root,
                         capture_output=True, text=True, check=True).stdout.strip()
    common = Path(out)
    return (common if common.is_absolute() else (root / common)).resolve() / "wright"


BRANCH_PREFIX = "swarm/"


def worktree_root(path: Path) -> Path | None:
    """The checkout (main or worktree) that contains path, even if path doesn't exist yet."""
    probe = path if path.is_dir() else path.parent
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=probe,
                             capture_output=True, text=True, check=True).stdout.strip()
        return Path(out).resolve()
    except (subprocess.CalledProcessError, FileNotFoundError, NotADirectoryError):
        return None


def default_worker(root: Path) -> str:
    """$WRIGHT_WORKER; else <name> for a checkout on branch swarm/<name>; else worktree:<path>.

    The branch rule means a worker in a worktree made by `git worktree add ... -b
    swarm/<name>` (or wave.py start) is identified with no environment setup,
    which matters for hosts that can't give each subagent its own environment.
    """
    if os.environ.get("WRIGHT_WORKER"):
        return os.environ["WRIGHT_WORKER"]
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root,
                             capture_output=True, text=True, check=True).stdout.strip()
        branch = subprocess.run(["git", "symbolic-ref", "--quiet", "--short", "HEAD"], cwd=root,
                                capture_output=True, text=True).stdout.strip()
        if branch.startswith(BRANCH_PREFIX):
            return branch[len(BRANCH_PREFIX):]
        return f"worktree:{Path(top).resolve()}"
    except (subprocess.CalledProcessError, FileNotFoundError):
        return f"worktree:{root}"


def normalize(root: Path, path: str) -> str:
    keep_dir = path.endswith("/")
    p = Path(path)
    rel = os.path.relpath((p if p.is_absolute() else root / p).resolve(), root.resolve()).replace(os.sep, "/")
    if (root / rel).is_dir():
        keep_dir = True
    return rel.rstrip("/") + "/" if keep_dir else rel


def overlaps(a: str, b: str) -> bool:
    return a == b or (a.endswith("/") and b.startswith(a)) or (b.endswith("/") and a.startswith(b))


def parse_ttl(text: str) -> int:
    m = re.fullmatch(r"(\d+)([smhd]?)", text.strip())
    if not m:
        raise ValueError(f"bad --ttl '{text}' (use 90m, 4h, 1d)")
    return int(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]


@contextmanager
def locked(root: Path):
    d = store_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    lock = d / "leases.lock"
    deadline = time.monotonic() + 10
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError as exc:
            if time.time() - lock.stat().st_mtime > 30:  # stale lock from a crashed process
                lock.unlink(missing_ok=True)
                continue
            if time.monotonic() > deadline:
                raise TimeoutError(f"lease store is locked: {lock}") from exc
            time.sleep(0.05)
    try:
        yield d / "leases.json"
    finally:
        os.close(fd)
        lock.unlink(missing_ok=True)


def read(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    now = time.time()
    return [entry for entry in data.get("leases", []) if entry.get("expires", 0) > now]


def write(path: Path, leases: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"leases": leases}, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def live_leases(root: Path) -> list[dict]:
    """Read-only snapshot for the guard hook (no lock: writes are atomic replaces)."""
    try:
        return read(store_dir(root) / "leases.json")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []


def holder(leases: list[dict], rel: str) -> dict | None:
    for lease in leases:
        if any(overlaps(rel, p) for p in lease["paths"]):
            return lease
    return None


def branch_changes(root: Path, branch: str, base: str) -> list[str]:
    def git(*a: str) -> str:
        return subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    merge_base = git("merge-base", base, branch)
    return [p for p in git("diff", "--name-only", merge_base, branch).splitlines() if p]


def check_branch(root: Path, worker: str, branch: str, base: str) -> int:
    leases = live_leases(root)
    mine = [p for entry in leases if entry["worker"] == worker for p in entry["paths"]]
    if not mine:
        print(f"error: {worker} holds no live lease to check against", file=sys.stderr)
        return 1
    bad = widened = 0
    for path in branch_changes(root, branch, base):
        if any(overlaps(path, p) for p in mine):
            continue
        other = holder([entry for entry in leases if entry["worker"] != worker], path)
        if other:
            print(f"outside lease: {path} is leased by {other['worker']}", file=sys.stderr)
            bad += 1
        else:
            print(f"widened: {path} is outside {worker}'s lease (unleased; review it)")
            widened += 1
    print(f"lease check {branch}: {'failed' if bad else 'passed'} ({bad} in others' leases, {widened} widened)")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=ROOT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("claim", "renew", "release", "list", "who", "check"):
        sp = sub.add_parser(name)
        sp.add_argument("--worker")
        if name in ("claim", "renew"):
            sp.add_argument("--ttl", default="4h")
        if name in ("claim", "release", "who"):
            sp.add_argument("paths", nargs="*")
        if name == "claim":
            sp.add_argument("--note", default="")
            sp.add_argument("--feature", action="append", default=[], help="claim a feature manifest's paths and tests")
        if name == "list":
            sp.add_argument("--json", action="store_true")
        if name == "check":
            sp.add_argument("--base", default="main")
            sp.add_argument("--branch", help="default: swarm/<worker>")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    worker = args.worker or default_worker(root)

    try:
        if args.cmd == "check":
            return check_branch(root, worker, args.branch or BRANCH_PREFIX + worker, args.base)
        if args.cmd in ("list", "who"):
            leases = live_leases(root)
            if args.cmd == "who":
                for p in args.paths:
                    h = holder(leases, normalize(root, p))
                    print(f"{p}: {h['worker'] if h else 'free'}")
                return 0
            if args.json:
                print(json.dumps(leases, indent=2))
            for entry in [] if args.json else leases:
                left = int((entry["expires"] - time.time()) / 60)
                print(f"{entry['worker']}  ({left} min left)  {' '.join(entry['paths'])}  {entry.get('note', '')}")
            return 0

        with locked(root) as store:
            leases = read(store)
            if args.cmd == "claim":
                paths = list(args.paths)
                if args.feature:
                    sys.path.insert(0, str(Path(__file__).resolve().parent))
                    import features  # noqa: PLC0415
                    from harness_lib import claims_for, repo_files  # noqa: PLC0415
                    manifests, files = features.load(root), repo_files(root)
                    for fid in args.feature:
                        m = features.feature(manifests, fid)
                        paths += claims_for(m["paths"] + m["tests"], files)
                if not paths:
                    ap.error("claim needs at least one path or --feature")
                wanted = [normalize(root, p) for p in paths]
                conflicts = [(p, entry["worker"]) for p in wanted for entry in leases
                             if entry["worker"] != worker and any(overlaps(p, q) for q in entry["paths"])]
                if conflicts:
                    for p, w in conflicts:
                        print(f"conflict: {p} is leased by {w}", file=sys.stderr)
                    return 1
                expires = time.time() + parse_ttl(args.ttl)
                mine = next((entry for entry in leases if entry["worker"] == worker), None)
                if mine:
                    mine["paths"] = sorted(set(mine["paths"]) | set(wanted))
                    mine["expires"] = max(mine["expires"], expires)
                    mine["note"] = args.note or mine.get("note", "")
                else:
                    leases.append({"worker": worker, "paths": sorted(set(wanted)), "expires": expires, "note": args.note})
                print(f"{worker} holds {', '.join(sorted(set(wanted)))}")
            elif args.cmd == "renew":
                for entry in leases:
                    if entry["worker"] == worker:
                        entry["expires"] = time.time() + parse_ttl(args.ttl)
            elif args.cmd == "release":
                drop = {normalize(root, p) for p in args.paths}
                for entry in leases:
                    if entry["worker"] == worker:
                        entry["paths"] = [p for p in entry["paths"] if drop and p not in drop]
                leases = [entry for entry in leases if entry["paths"]]
            write(store, leases)
        return 0
    except (ValueError, TimeoutError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
