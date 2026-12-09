#!/usr/bin/env python3
"""Run a swarm wave: plan, start, status, integrate, finish.

  wave.py plan saved-list checkout --goal saved-list="Save from search" \\
               --tracer "pytest tests/e2e/test_saved.py"
  wave.py start [--ttl 4h]          check the anchor, claim leases, make worktrees, write briefs
  wave.py status                    where every worker stands (resume here after a break)
  wave.py integrate saved-list      lease check, fresh green result, merge, tracer
  wave.py finish                    verify the whole wave, tighten, release, clean up, report

Workers are feature ids (.agents/features/<id>.json) or name:path,path. The wave's
state lives in the git common dir (.git/wright/wave.json), shared by every
worktree and never committed, so a lead whose context was compacted, or a new
session, picks up with `wave.py status`.

What each step refuses to do:
  start      without a GO placement, with uncommitted changes (the anchor must be
             committed), if a worker would refactor untested branch-heavy code
             (crap.py --gate: pin it first), or if the tracer test is red
  integrate  if the worker's worktree has uncommitted work, its recorded slice
             result is missing, failed or stale (verify.py --record-worker), its
             branch touched another worker's leased files, or the merge conflicts
  finish     until every worker is integrated or dropped (--drop NAME), or if the
             combined verify fails (leases are kept so the swarm can fix it)
"""
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lease  # noqa: E402
import verify  # noqa: E402
from harness_lib import ROOT, glob_match, repo_files, write_json  # noqa: E402

PY = sys.executable


def state_path(root: Path) -> Path:
    return lease.store_dir(root) / "wave.json"


def load(root: Path) -> dict | None:
    p = state_path(root)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def save(root: Path, state: dict) -> None:
    write_json(state_path(root), state)


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=check)


def script(root: Path, name: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([PY, str(HERE / name), "--root", str(root), *args], cwd=root, capture_output=True, text=True)


def event(state: dict, text: str) -> None:
    state.setdefault("events", []).append({"t": time.time(), "text": text})


def files_for(root: Path, claims: list[str]) -> list[str]:
    files = repo_files(root)
    out = []
    for c in claims:
        if c.endswith("/"):
            out += [f for f in files if f.startswith(c)]
        elif any(ch in c for ch in "*?["):
            out += [f for f in files if glob_match(f, c)]
        elif (root / c).is_file():
            out.append(c)
    return sorted(set(out))


def run_tracer(root: Path, state: dict) -> bool | None:
    if not state.get("tracer"):
        return None
    print(f"$ {state['tracer']}", flush=True)
    return subprocess.run(state["tracer"], shell=True, cwd=root).returncode == 0


# ---------- plan ----------

def claims_of(root: Path, spec: str) -> tuple[str, list[str]]:
    """'name:a/,b.py' -> its paths; 'feature-id' -> the manifest's paths and tests as lease claims."""
    name, sep, rest = spec.partition(":")
    if sep:
        return name, [c for c in rest.split(",") if c]
    import features  # noqa: PLC0415
    from harness_lib import claims_for  # noqa: PLC0415
    m = features.feature(features.load(root), name)
    return name, claims_for(m["paths"] + m["tests"], repo_files(root))


def cmd_plan(root: Path, args: argparse.Namespace) -> int:
    current = load(root)
    if current and current.get("phase") == "running":
        print("error: a wave is running; finish it (wave.py finish) before planning another", file=sys.stderr)
        return 1
    res = subprocess.run([PY, str(HERE / "swarm_audit.py"), "--root", str(root), "--workers", *args.workers,
                          "--format", "json"], cwd=root, capture_output=True, text=True)
    if res.returncode not in (0, 1):
        print(res.stderr or res.stdout, file=sys.stderr)
        return 2
    placement = json.loads(res.stdout)
    goals = dict(g.split("=", 1) for g in args.goal)
    branch = git(root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
    state = {"phase": "planned", "planned_at": time.time(), "go": placement["go"], "tracer": args.tracer,
             "base_branch": branch or "HEAD", "workers": {}}
    claims = dict(claims_of(root, s) for s in args.workers)
    for row in placement["workers"]:
        state["workers"][row["worker"]] = {"claims": claims.get(row["worker"], row["files"]),
                                           "goal": goals.get(row["worker"], ""),
                                           "pin_first": row.get("pin_first", []), "parallel_safe": row["parallel_safe"],
                                           "blockers": row.get("reasons", [])}
    event(state, f"planned: {', '.join(state['workers'])} ({'GO' if state['go'] else 'NO-GO'})")
    save(root, state)
    text = subprocess.run([PY, str(HERE / "swarm_audit.py"), "--root", str(root), "--workers", *args.workers],
                          cwd=root, capture_output=True, text=True).stdout
    print(text.rstrip())
    if not args.tracer:
        print("note: no --tracer: integrate can't prove the slices still connect end to end")
    print("next: wave.py start" if state["go"] else "next: fix the placement, then plan again")
    return 0 if state["go"] else 1


# ---------- start ----------

def brief(root: Path, state: dict, name: str, w: dict) -> str:
    files = files_for(root, w["claims"])
    sel = verify.plan(root, files) if files else {"checks": []}
    slice_cmds = "\n".join(f"   - `{c['command']}`" for c in sel["checks"]) or "   - (no checks selected)"
    tracer = state.get("tracer")
    return f"""# Brief: {name}

1. **Goal:** {w['goal'] or '(the lead fills this in)'}
   State it as how it widens the tracer: the new behavior the end-to-end test must now show.
2. **Where:** work only in `{w['worktree']}` (branch `{w['branch']}`; the guard knows you by it).
3. **Owned files:** {', '.join(f'`{c}`' for c in w['claims'])}. Edits to another worker's files are
   denied; edits outside your lease ask first. Need one? Stop and ask the lead.
4. **Red first:** your new test fails before your change, for the reason you expect.
5. **Slice checks** (from `verify.py --plan`):
{slice_cmds}
   Done means: `python3 scripts/harness/verify.py --run {' '.join(shlex.quote(f) for f in files) or '<files>'} --record-worker`
   passes, recorded on your final commit. Any later edit makes the record stale.
6. **Tracer:** {f'`{tracer}` stays green.' if tracer else 'none recorded for this wave.'}
7. **Log** consequential decisions: `python3 scripts/harness/log.py add "<what> because <why>"`.
   Renew on long runs: `python3 scripts/harness/lease.py renew`.
8. **Forbidden:** regenerating shared artifacts, editing the anchor, full-suite verification,
   killing shared processes, merging other branches.
9. **Stop:** commit your work, then report the diff summary, the slice results (passed / failed /
   blocked / not-run / not-applicable) and anything you needed but did not own.
"""


def cmd_start(root: Path, args: argparse.Namespace) -> int:
    state = load(root)
    if not state or state["phase"] != "planned":
        print("error: no planned wave; run wave.py plan first", file=sys.stderr)
        return 1
    if not state["go"] and not args.force:
        print("error: the placement was NO-GO; fix it and plan again (or --force, and say why)", file=sys.stderr)
        return 1
    if git(root, "status", "--porcelain").stdout.strip():
        print("error: uncommitted changes. Commit the anchor (tracer, contracts, pins) first, "
              "so every worktree starts from it.", file=sys.stderr)
        return 1
    all_files = sorted({f for w in state["workers"].values() for f in files_for(root, w["claims"])})
    if all_files:
        gate = script(root, "crap.py", "--gate", *all_files)
        if gate.returncode:
            print(gate.stderr.strip(), file=sys.stderr)
            print("error: pin these with direct tests in the anchor before fan-out", file=sys.stderr)
            return 1
    tracer = run_tracer(root, state)
    if tracer is False:
        print("error: the tracer is red. Phase 0 ends with it green.", file=sys.stderr)
        return 1
    repo = root.name
    for name, w in state["workers"].items():
        claim = script(root, "lease.py", "claim", "--worker", name, "--ttl", args.ttl, "--note", "wave", *w["claims"])
        if claim.returncode:
            print(claim.stderr.strip(), file=sys.stderr)
            return 1
        w["branch"] = lease.BRANCH_PREFIX + name
        w["worktree"] = str((root.parent / f"{repo}-{name}").resolve())
        if not Path(w["worktree"]).exists():
            git(root, "worktree", "add", "-q", w["worktree"], "-b", w["branch"])
        w["integrated"] = False
        path = lease.store_dir(root) / "briefs" / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(brief(root, state, name, w), encoding="utf-8")
        w["brief"] = str(path)
        print(f"{name}: worktree {w['worktree']}  brief {path}")
    state.update(phase="running", anchor=git(root, "rev-parse", "HEAD").stdout.strip(), started_at=time.time())
    event(state, "started")
    save(root, state)
    print("next: give each worker its brief; then wave.py status")
    return 0


# ---------- status ----------

def worker_status(root: Path, state: dict, name: str, w: dict) -> dict:
    wt = Path(w.get("worktree", ""))
    row = {"worker": name, "integrated": w.get("integrated", False), "dropped": w.get("dropped", False)}
    live = {entry["worker"]: entry for entry in lease.live_leases(root)}
    row["lease_min"] = int((live[name]["expires"] - time.time()) / 60) if name in live else None
    if wt.is_dir():
        row["ahead"] = int(git(root, "rev-list", "--count", f"{state['anchor']}..{w['branch']}", check=False).stdout or 0)
        row["dirty"] = len(git(wt, "status", "--porcelain", check=False).stdout.splitlines())
        row["result"], row["result_detail"] = verify.record_state(wt, verify.worker_record(root, name))
        if row["result"] == "current":
            row["result"] = verify.load_json(verify.worker_record(root, name)).get("outcome", "?")
    else:
        row.update(ahead=None, dirty=None, result="no worktree", result_detail="")
    return row


def next_step(row: dict) -> str:
    if row["dropped"]:
        return "dropped"
    if row["integrated"]:
        return "integrated"
    if row["lease_min"] is None:
        return "lease expired: check on the worker before reassigning"
    if row["dirty"]:
        return "working (uncommitted changes)"
    if not row["ahead"]:
        return "not started"
    if row["result"] == "passed":
        return f"ready: wave.py integrate {row['worker']}"
    return f"needs a fresh green slice result ({row['result']})"


def cmd_status(root: Path, args: argparse.Namespace) -> int:
    state = load(root)
    if not state:
        print("no wave")
        return 0
    if state["phase"] != "running":
        print(f"wave {state['phase']}: {', '.join(state['workers'])}")
        return 0
    rows = [worker_status(root, state, n, w) for n, w in state["workers"].items()]
    if args.format == "json":
        print(json.dumps({"anchor": state["anchor"], "tracer": state.get("tracer"), "workers": rows}, indent=2))
        return 0
    print(f"wave running from anchor {state['anchor'][:10]}; tracer: {state.get('tracer') or 'none'}")
    print("| Worker | Commits | Uncommitted | Lease (min) | Slice result | Next |")
    print("| --- | --- | --- | --- | --- | --- |")
    for r in rows:
        print(f"| {r['worker']} | {r['ahead']} | {r['dirty']} | {r['lease_min']} | {r['result']} | {next_step(r)} |")
    if all(r["integrated"] or r["dropped"] for r in rows):
        print("next: wave.py finish")
    return 0


# ---------- integrate ----------

def cmd_integrate(root: Path, args: argparse.Namespace) -> int:
    state = load(root)
    if not state or state["phase"] != "running" or args.worker not in state["workers"]:
        print("error: no running wave with that worker (wave.py status)", file=sys.stderr)
        return 1
    w = state["workers"][args.worker]
    if w.get("integrated"):
        print(f"{args.worker} is already integrated")
        return 0
    row = worker_status(root, state, args.worker, w)
    problems = []
    if row["dirty"]:
        problems.append(f"{row['dirty']} uncommitted paths in {w['worktree']}: the worker must commit")
    if not row["ahead"]:
        problems.append("no commits on the branch")
    if row["result"] != "passed" and not args.allow_stale:
        problems.append(f"slice result is {row['result']}: {row['result_detail'] or 'rerun verify.py --run ... --record-worker'}")
    check = script(root, "lease.py", "check", "--worker", args.worker, "--base", state["anchor"], "--branch", w["branch"])
    print(check.stdout.strip())
    if check.returncode:
        problems.append(check.stderr.strip() or "branch touched another worker's files")
    if git(root, "status", "--porcelain").stdout.strip():
        problems.append("the lead's checkout has uncommitted changes")
    if problems:
        for p in problems:
            print(f"refused: {p}", file=sys.stderr)
        return 1
    merge = git(root, "merge", "--no-ff", "--no-edit", w["branch"], check=False)
    if merge.returncode:
        conflicts = git(root, "diff", "--name-only", "--diff-filter=U", check=False).stdout.split()
        git(root, "merge", "--abort", check=False)
        print(f"refused: merging {w['branch']} conflicts in {', '.join(conflicts) or '(see git)'}; merge aborted. "
              "Generated files: reset to the anchor and regenerate. Otherwise re-plan the overlap.", file=sys.stderr)
        return 1
    tracer = run_tracer(root, state)
    w.update(integrated=True, integrated_at=time.time(), tracer_after=tracer)
    event(state, f"integrated {args.worker}" + (" (tracer RED)" if tracer is False else ""))
    save(root, state)
    script(root, "log.py", "add", f"integrated {args.worker} because its slice passed and stayed in its lease",
           "--worker", "lead")
    if tracer is False:
        print(f"error: the tracer is red after merging {args.worker}. Fix it now, or undo the merge with "
              "`git reset --merge ORIG_HEAD`, before integrating anyone else.", file=sys.stderr)
        return 1
    print(f"integrated {args.worker}")
    return 0


# ---------- finish ----------

def cmd_finish(root: Path, args: argparse.Namespace) -> int:
    state = load(root)
    if not state or state["phase"] != "running":
        print("error: no running wave", file=sys.stderr)
        return 1
    for name in args.drop:
        if name in state["workers"]:
            state["workers"][name]["dropped"] = True
            event(state, f"dropped {name}")
    waiting = [n for n, w in state["workers"].items() if not (w.get("integrated") or w.get("dropped"))]
    if waiting:
        save(root, state)
        print(f"error: not integrated yet: {', '.join(waiting)} (integrate them, or --drop NAME)", file=sys.stderr)
        return 1
    record = lease.store_dir(root) / "results" / "wave.json"
    res = subprocess.run([PY, str(HERE / "verify.py"), "--root", str(root), "--run", "--base", state["anchor"],
                          "--record", str(record)], cwd=root)
    if res.returncode == 1:
        print("error: the combined verify failed; leases are kept. Fix, commit, and run wave.py finish again.",
              file=sys.stderr)
        return 1
    if res.returncode == 2 and not args.accept_blocked:
        print("error: some checks were blocked or not run. Resolve them, or rerun with --accept-blocked "
              "and report them as blocked.", file=sys.stderr)
        return 2
    tighten = script(root, "ratchet.py", "--tighten")
    print(tighten.stdout.strip())
    for name in state["workers"]:
        script(root, "lease.py", "release", "--worker", name)
    clean = subprocess.run([PY, str(HERE / "worktree.py"), "--root", str(root), "--clean"], cwd=root,
                           capture_output=True, text=True)
    print(clean.stdout.strip())
    print("\n## Wave log")
    print(script(root, "log.py", "show").stdout.strip() or "(empty)")
    state.update(phase="finished", finished_at=time.time())
    event(state, "finished")
    archive = lease.store_dir(root) / "waves" / f"wave-{int(state['planned_at'])}.json"
    write_json(archive, state)
    state_path(root).unlink()
    for f in (lease.store_dir(root) / "log").glob("*.jsonl"):
        f.unlink()
    print(f"\nwave finished; state archived at {archive}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=ROOT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("workers", nargs="+")
    p.add_argument("--goal", action="append", default=[], metavar="WORKER=TEXT")
    p.add_argument("--tracer", help="the end-to-end test command that must stay green")
    s = sub.add_parser("start")
    s.add_argument("--ttl", default="4h")
    s.add_argument("--force", action="store_true")
    st = sub.add_parser("status")
    st.add_argument("--format", choices=("text", "json"), default="text")
    i = sub.add_parser("integrate")
    i.add_argument("worker")
    i.add_argument("--allow-stale", action="store_true")
    f = sub.add_parser("finish")
    f.add_argument("--drop", action="append", default=[])
    f.add_argument("--accept-blocked", action="store_true")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    handlers = {"plan": cmd_plan, "start": cmd_start, "status": cmd_status, "integrate": cmd_integrate,
                "finish": cmd_finish}
    try:
        return handlers[args.cmd](root, args)
    except subprocess.CalledProcessError as exc:
        print(f"error: git: {(exc.stderr or '').strip()}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
