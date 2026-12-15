#!/usr/bin/env python3
"""Mutation testing for Go, scoped to changed lines: can the tests fail?

  gomutate.py FILE.go...           mutate lines changed against HEAD
  gomutate.py --base REF FILE.go   mutate lines changed against REF
  gomutate.py --all FILE.go        mutate every line

Source files are never written: each mutant is compiled through `go test
-overlay`. Only the file's own package tests run. A mutant inside a function
body that no test executes survives without running. A mutant that does not compile is skipped.

Exit 0 no survivors; 1 survivors; 77 blocked (no go, or tests fail before
mutation); 78 nothing to mutate.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crap  # noqa: E402
import mutate  # noqa: E402
from harness_lib import ROOT  # noqa: E402

BLOCKED, NOTHING = 77, 78

LISTER = Path(__file__).resolve().parent / "_gomutants" / "main.go"
BLOCK_RE = re.compile(r"^(.*):(\d+)\.\d+,(\d+)\.\d+ \d+ (\d+)$")


def run(command: list[str], root: Path, timeout: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=timeout)


def covered_lines(profile: Path, path: str) -> set[int]:
    lines: set[int] = set()
    for row in profile.read_text(encoding="utf-8").splitlines():
        found = BLOCK_RE.match(row)
        if found and int(found[4]) and ("/" + found[1]).endswith("/" + path):
            lines.update(range(int(found[2]), int(found[3]) + 1))
    return lines


def mutate_file(root: Path, lister: Path, path: str, lines: set[int] | None, cap: int,
                factor: float) -> tuple[int, list[str]]:
    listed = run([str(lister), str(root / path)], root)
    if listed.returncode != 0:
        return BLOCKED, [f"{path}: blocked: cannot list mutants: {listed.stderr.strip()}"]
    sites = [m for m in json.loads(listed.stdout)
             if lines is None or not lines.isdisjoint(range(m["line"], m["last"] + 1))]
    if not sites:
        return NOTHING, [f"{path}: nothing to mutate on the changed lines"]
    module, inside, package = crap.go_module(root, path)
    original = (root / path).read_bytes()
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        profile = work / "cover.out"
        start = time.monotonic()
        baseline = run(["go", "test", "-count=1", f"-coverprofile={profile}", package], module)
        if baseline.returncode != 0:
            return BLOCKED, [f"{path}: blocked: tests in {package} fail before mutation. Make them pass first."]
        limit = max(30.0, (time.monotonic() - start) * factor)
        covered = covered_lines(profile, inside)
        survivors, killed, invalid, tried = [], 0, 0, 0
        chosen = mutate.pick([(m["kind"], m["line"], m["desc"]) for m in sites], cap)
        for i in chosen + [i for i in range(len(sites)) if i not in set(chosen)]:
            if tried == cap:
                break
            m = sites[i]
            if m["body"] and covered.isdisjoint(range(m["line"], m["last"] + 1)):
                survivors.append((m, "no test executes it"))
                tried += 1
                continue
            mutant = work / Path(path).name
            mutant.write_bytes(original[:m["start"]] + m["repl"].encode() + original[m["end"]:])
            overlay = work / "overlay.json"
            overlay.write_text(json.dumps({"Replace": {str(root / path): str(mutant)}}), encoding="utf-8")
            test = ["go", "test", f"-overlay={overlay}", "-vet=off", "-count=1", "-failfast"]
            if run([*test, "-run=^$", package], module).returncode != 0:
                invalid += 1
                continue
            tried += 1
            try:
                passed = run([*test, package], module, timeout=limit).returncode == 0
            except subprocess.TimeoutExpired:
                passed = False
            if passed:
                survivors.append((m, "the tests still pass"))
            else:
                killed += 1
    if not tried:
        return NOTHING, [f"{path}: no mutant compiles"]
    report = [f"{path}: {killed}/{tried} mutants killed by {package} tests"
              f" (of {len(sites)} sites on the selected lines, {invalid} did not compile)"]
    report += [f"  survived  {path}:{m['line']}  {m['desc']}  -> {why}" for m, why in survivors]
    return (1 if survivors else 0), report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--max", type=int, default=10, help="mutants tried per file")
    ap.add_argument("--timeout-factor", type=float, default=3)
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    if not hasattr(mutate, "changed_lines"):
        print("gomutate: blocked: the harness scripts are older than this pack; run `wright . --update`")
        return BLOCKED
    if not shutil.which("go"):
        print("gomutate: blocked: go is not installed")
        return BLOCKED
    codes = []
    with tempfile.TemporaryDirectory() as tools:
        lister = Path(tools) / "gomutants"
        built = run(["go", "build", "-o", str(lister), str(LISTER)], root)
        if built.returncode != 0:
            print(f"gomutate: blocked: cannot build the mutant lister: {built.stderr.strip()}")
            return BLOCKED
        for path in args.paths:
            lines = None if args.all else mutate.changed_lines(root, path, args.base)
            code, report = mutate_file(root, lister, path, lines, args.max, args.timeout_factor)
            print("\n".join(report), flush=True)
            codes.append(code)
    for code in (1, BLOCKED, 0):
        if code in codes:
            return code
    return NOTHING


if __name__ == "__main__":
    sys.exit(main())
