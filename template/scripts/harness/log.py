#!/usr/bin/env python3
"""A per-worker action log, with reasons, shared by every worktree of the repo.

  log.py add "split scheduleActions into moves/defer because both workers needed it"
  log.py show                    every worker, in time order
  log.py show --worker api       one worker
  log.py show --since 2h         recent entries only
  log.py clear --worker api      drop a worker's log after integration

Entries live next to the leases, in the git common dir (.git/wright/log/), so a
worker in its own worktree and the lead in the main checkout read the same log,
and nothing is committed. Log consequential actions and decisions, not every
command: the log is for the lead's integration and the final report.
Worker identity: --worker, else $WRIGHT_WORKER, else the worktree path.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness_lib import ROOT  # noqa: E402
import lease  # noqa: E402


def log_dir(root: Path) -> Path:
    return lease.store_dir(root) / "log"


def safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)[-80:]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=ROOT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add")
    add.add_argument("text")
    add.add_argument("--worker")
    show = sub.add_parser("show")
    show.add_argument("--worker")
    show.add_argument("--since", help="e.g. 30m, 2h, 1d")
    clear = sub.add_parser("clear")
    clear.add_argument("--worker")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    folder = log_dir(root)

    if args.cmd == "add":
        worker = args.worker or lease.default_worker(root)
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / f"{safe(worker)}.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": time.time(), "worker": worker, "text": args.text}) + "\n")
        return 0
    if args.cmd == "clear":
        worker = args.worker or lease.default_worker(root)
        (folder / f"{safe(worker)}.jsonl").unlink(missing_ok=True)
        return 0

    since = time.time() - lease.parse_ttl(args.since) if args.since else 0
    entries = []
    files = [folder / f"{safe(args.worker)}.jsonl"] if args.worker else sorted(folder.glob("*.jsonl"))
    for f in files:
        if f.is_file():
            entries += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
    for e in sorted((e for e in entries if e["t"] >= since), key=lambda e: e["t"]):
        print(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(e['t']))}  {e['worker']}: {e['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
