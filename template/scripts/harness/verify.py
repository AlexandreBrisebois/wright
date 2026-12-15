#!/usr/bin/env python3
"""Select and run checks for changed paths, from the feature manifests.

  verify.py --plan [PATHS...]        print the selection as JSON; runs nothing
  verify.py --run  [PATHS...]        run each selected check independently
  verify.py --run --base origin/main # paths changed against a base
  verify.py --run --record-worker    # record the result for this worker (wave.py reads it)
  verify.py --status [--worker W | --record FILE]
                                     # is the recorded result still current?

Every record carries the checkout's revision (HEAD + uncommitted changes +
untracked files). Any later edit makes the record stale: a result proves only
the exact state it ran on. --status exits 0 if the record is current and
passed, 1 if it is stale, missing or failed.

With no PATHS, uses files changed against --base (default HEAD), including
untracked files. Each manifest in .agents/features/*.json (see features.py)
claims paths and names the checks they need; a manifest's "always" checks run
on any change. A path that no manifest claims selects every check (union):
verification is never silently reduced.

A check that did not pass keeps the end of its output in the record ("tail"),
so the reason survives a lost session; --status prints it.

Check commands may use {paths}: the changed paths that selected the check.
Result per check: passed (exit 0), failed, blocked (exit 77 or 127: missing
tool, service or data), not-run (timeout or interrupted), not-applicable
(not selected, or the check exited 78: nothing it applies to). Exit code: 0 all passed, 1 any failed, 2 blocked/not-run only.
"""
from __future__ import annotations

import argparse
import codecs
import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness_lib import ROOT, any_match, changed_paths, load_json, revision, write_json  # noqa: E402
import features  # noqa: E402

BLOCKED_CODES = {77, 127}
PLACEHOLDER_RE = __import__("re").compile(r"\{\{[A-Z0-9_]+\}\}")
NOT_APPLICABLE_CODE = 78  # the check ran and found nothing it applies to
TAIL_LINES, TAIL_CHARS = 40, 4000
SHOWN_COMMAND = 300  # a command naming every changed file would bury the output


ConfigError = features.ConfigError


def load_config(root: Path) -> tuple[dict, list[dict]]:
    return features.checks_and_classes(features.load(root))


def plan(root: Path, paths: list[str]) -> dict:
    checks, classes = load_config(root)
    selected: dict[str, dict] = {}
    unmatched = []
    for cls in (c for c in classes if c.get("always") and paths):
        for name in cls.get("checks", []):
            entry = selected.setdefault(name, {"classes": set(), "paths": set()})
            entry["classes"].add(cls["name"])
            entry["paths"].update(paths)
    touched: set[str] = set()
    for path in paths:
        hits = [c for c in classes if not c.get("always") and any_match(path, c["paths"])
                and not any_match(path, c.get("exclude", []))]
        if not hits:
            unmatched.append(path)
        touched.update(c["name"] for c in hits if c.get("kind") == "feature")
        for cls in hits:
            for name in cls.get("checks", []):
                entry = selected.setdefault(name, {"classes": set(), "paths": set()})
                entry["classes"].add(cls["name"])
                entry["paths"].add(path)
    union = bool(unmatched)
    if union:
        for name in checks:
            entry = selected.setdefault(name, {"classes": set(), "paths": set()})
            entry["classes"].add("unknown (union)")
            entry["paths"].update(unmatched)
    out = []
    for name in sorted(selected):
        entry, spec = selected[name], checks[name]
        sel_paths = sorted(entry["paths"])
        command = spec["run"].replace("{paths}", " ".join(shlex.quote(p) for p in sel_paths))
        out.append({"name": name, "command": command, "classes": sorted(entry["classes"]),
                    "paths": sel_paths, "timeout": spec.get("timeout", 1800), "_from": spec["_from"]})
    return {
        "paths": paths,
        "features": sorted(touched),
        "union": union,
        "unmatched": unmatched,
        "checks": out,
        "not_applicable": sorted(set(checks) - set(selected)),
        "blast_radius": round(len(selected) / len(checks), 2) if checks else 0.0,
    }


def kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        proc.kill()
    proc.wait()


def run_command(command: str, root: Path, timeout: float) -> tuple[int | None, str, str]:
    """Run one check, streaming its output. Returns (exit code or None, why, tail of the output)."""
    proc = subprocess.Popen(command, shell=True, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=os.name == "posix", env={**os.environ, "PYTHONUNBUFFERED": "1"})
    kept = [""]

    def pump() -> None:
        decode = codecs.getincrementaldecoder("utf-8")(errors="replace").decode
        while chunk := proc.stdout.read1(65536):  # type: ignore[union-attr]
            text = decode(chunk)
            kept[0] = (kept[0] + text)[-TAIL_CHARS:]
            sys.stdout.write(text)
            sys.stdout.flush()

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    code, why = None, ""
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        why = f"timeout after {timeout}s"
        kill_tree(proc)
    except KeyboardInterrupt:
        why = "interrupted"
        kill_tree(proc)
    reader.join(timeout=5)
    return code, why, "\n".join(kept[0].splitlines()[-TAIL_LINES:])


def run_checks(root: Path, selection: dict) -> list[dict]:
    results = []
    interrupted = False
    for check in selection["checks"]:
        if interrupted:
            results.append({"name": check["name"], "result": "not-run", "detail": "interrupted"})
            continue
        holes = PLACEHOLDER_RE.findall(check["command"])
        if holes:
            results.append({"name": check["name"], "result": "blocked",
                            "detail": f"setup incomplete: fill {', '.join(holes)} in .agents/features/{check['_from']}"})
            continue
        command = check["command"]
        if len(command) > SHOWN_COMMAND:
            command = f"{command[:200]} ... ({len(check['paths'])} paths)"
        print(f"--> {check['name']}: {command}", flush=True)
        start = time.monotonic()
        code, why, tail = run_command(check["command"], root, check["timeout"])
        if code is None:
            result, detail, interrupted = "not-run", why, why == "interrupted"
        else:
            result = ("passed" if code == 0 else "blocked" if code in BLOCKED_CODES
                      else "not-applicable" if code == NOT_APPLICABLE_CODE else "failed")
            detail = f"exit {code}"
        entry = {"name": check["name"], "result": result, "detail": detail, "command": check["command"],
                 "seconds": round(time.monotonic() - start, 1)}
        if result not in ("passed", "not-applicable") and tail:
            entry["tail"] = tail
        results.append(entry)
    results += [{"name": n, "result": "not-applicable"} for n in selection["not_applicable"]]
    return results


def worker_record(root: Path, worker: str | None = None) -> Path:
    import lease  # noqa: PLC0415
    w = worker or lease.default_worker(root)
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in w)[-80:]
    return lease.store_dir(root) / "results" / f"{safe}.json"


def record_state(root: Path, path: Path) -> tuple[str, str]:
    """('current'|'stale'|'missing', detail) for a recorded run against this checkout."""
    if not path.is_file():
        return "missing", f"no recorded result at {path}"
    rec = load_json(path)
    ignore = tuple(str(path.resolve().relative_to(root)) for _ in [0] if path.resolve().is_relative_to(root))
    now = revision(root, ignore)
    if rec.get("revision") != now:
        return "stale", f"recorded on revision {rec.get('revision')}, checkout is now {now}: rerun verify"
    return "current", f"{rec.get('outcome', '?')} on revision {now}"


def status(root: Path, path: Path) -> int:
    state, detail = record_state(root, path)
    print(f"{state}: {detail}")
    for r in load_json(path).get("results", []) if state != "missing" else []:
        if r["result"] in ("failed", "blocked", "not-run"):
            print(f"\n{r['result']}: {r['name']}  {r.get('detail', '')}")
            if r.get("tail"):
                print(r["tail"])
    return 0 if state == "current" and load_json(path).get("outcome") == "passed" else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="print the selection as JSON")
    mode.add_argument("--run", action="store_true", help="run the selected checks")
    mode.add_argument("--status", action="store_true", help="is the recorded result still current?")
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--base", default="HEAD", help="diff base when no paths are given")
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--record", type=Path, help="also write the run record as JSON here")
    ap.add_argument("--record-worker", action="store_true", help="record in the shared store for this worker")
    ap.add_argument("--worker", help="with --status: whose record (default: this worker)")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    if args.status:
        return status(root, args.record or worker_record(root, args.worker))

    try:
        paths = sorted(set(args.paths)) or changed_paths(root, args.base)
        selection = plan(root, paths)
    except ConfigError as exc:
        print(f"error: .agents/features: {exc}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        print(f"error: git: {exc.stderr.strip()}", file=sys.stderr)
        return 1

    if args.plan:
        print(json.dumps(selection, indent=2))
        return 0
    if not paths:
        print("nothing changed; no checks selected")
        return 0
    results = run_checks(root, selection)
    ignore = tuple(str(p.resolve().relative_to(root)) for p in [args.record] if p and p.resolve().is_relative_to(root))
    states = {r["result"] for r in results}
    outcome = "failed" if "failed" in states else "blocked" if states & {"blocked", "not-run"} else "passed"
    record = {"paths": paths, "union": selection["union"], "results": results, "outcome": outcome,
              "revision": revision(root, ignore), "recorded_at": time.time()}
    if args.record:
        write_json(args.record, record)
    if args.record_worker:
        write_json(worker_record(root), record)
    print("\nresult          check")
    for r in results:
        print(f"{r['result']:<15} {r['name']}  {r.get('detail', '')}")
    states = {r["result"] for r in results}
    if "failed" in states:
        return 1
    return 2 if states & {"blocked", "not-run"} else 0


if __name__ == "__main__":
    sys.exit(main())
