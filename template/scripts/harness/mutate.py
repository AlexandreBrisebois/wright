#!/usr/bin/env python3
"""Mutation testing, scoped to the changed source files: can the tests fail?

  mutate.py [PATHS...]            mutate these files (verify.py passes the changed paths)
  mutate.py --base origin/main    files changed against a base
  mutate.py --list PATH           print the mutants for one Python file; runs nothing

A mutant is a small, deliberate bug. If the tests still pass with the bug in
place, the mutant "survived": nothing checks that behavior. Survivors find the
test smells review can miss:

  hollow     a function body replaced by `return None`. If this survives, the
             tests would pass with every function returning nothing: they are
             tautological, check a side channel, or never call it.
  flip       a comparison, boolean operator, constant or arithmetic operator
             swapped (== for !=, and for or, True for False, + for -). If this
             survives, a branch is untested, or the code is dead.

For each changed file:
  - a tool in .agents/mutation.json "tools" (or a pack's .agents/mutation.d/*.json)
    whose paths match runs it (Stryker, mutmut, Stryker.NET, PIT, cargo-mutants,
    ...), with {paths} (space-separated) or {paths_csv} (comma-separated);
  - otherwise a .py file uses the built-in mutator. It runs only the file's
    direct tests (crap.py's rule) with the "python.test" command, and
    it restores the file afterwards, even when interrupted;
  - otherwise the file is reported as blocked: no tool configured.

Results: exit 0 no survivors; 1 survivors, or a changed file with no direct
test ("cover the uncovered"); 77 blocked (no tool, or the tests fail before
mutation); 78 nothing to mutate (verify.py reports not-applicable).
"""
from __future__ import annotations

import argparse
import ast
import copy
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crap  # noqa: E402
from harness_lib import ROOT, any_match, changed_paths, load_json, repo_files  # noqa: E402

CONFIG = ".agents/mutation.json"
DEFAULTS: dict[str, Any] = {"python": {"test": "python3 -m pytest -x -q {tests}", "max_mutants": 40, "timeout_factor": 4},
            "tools": [], "exclude": [], "fail_on_survivors": True}
BLOCKED, NOTHING = 77, 78
HUNK_RE = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", re.M)

FLIP_CMP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE,
            ast.LtE: ast.Gt, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is}
FLIP_BIN = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.Div: ast.Mult, ast.FloorDiv: ast.Mult}
SYMBOL = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.GtE: ">=", ast.Gt: ">", ast.LtE: "<=",
          ast.In: "in", ast.NotIn: "not in", ast.Is: "is", ast.IsNot: "is not", ast.Add: "+", ast.Sub: "-",
          ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "//", ast.And: "and", ast.Or: "or"}


def load_config(root: Path) -> dict:
    """.agents/mutation.json, plus one fragment per pack in .agents/mutation.d/*.json
    (their "tools" and "exclude" are appended), so a pack never edits a shared file."""
    path = root / CONFIG
    cfg: dict[str, Any] = {**DEFAULTS, **(load_json(path) if path.is_file() else {})}
    cfg["python"] = {**DEFAULTS["python"], **cfg.get("python", {})}
    cfg["tools"], cfg["exclude"] = list(cfg["tools"]), list(cfg["exclude"])
    folder = root / ".agents/mutation.d"
    for frag in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        data = load_json(frag)
        cfg["tools"] += data.get("tools", [])
        cfg["exclude"] += data.get("exclude", [])
    return cfg


# ---------- built-in Python mutator ----------

def sites(tree: ast.AST) -> list[tuple[str, int, str]]:
    """Every mutation site as (kind, line, description), in ast.walk order."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not is_hollow(node):
            out.append(("hollow", node.lineno, f"{node.name}() returns None"))
        elif isinstance(node, ast.Compare):
            for op in node.ops:
                if type(op) in FLIP_CMP:
                    out.append(("flip", node.lineno, f"{SYMBOL[type(op)]} -> {SYMBOL[FLIP_CMP[type(op)]]}"))
        elif isinstance(node, ast.BoolOp):
            other = ast.Or if isinstance(node.op, ast.And) else ast.And
            out.append(("flip", node.lineno, f"{SYMBOL[type(node.op)]} -> {SYMBOL[other]}"))
        elif isinstance(node, ast.BinOp) and type(node.op) in FLIP_BIN:
            out.append(("flip", node.lineno, f"{SYMBOL[type(node.op)]} -> {SYMBOL[FLIP_BIN[type(node.op)]]}"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            out.append(("flip", node.lineno, f"{node.value} -> {not node.value}"))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            out.append(("flip", node.lineno, "not x -> x"))
    return out


def is_hollow(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    body = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    return not body or (len(body) == 1 and isinstance(body[0], (ast.Pass, ast.Return))
                        and getattr(body[0], "value", None) is None)


def mutate(tree: ast.AST, index: int) -> str:
    """Source with the index-th site (in sites() order) mutated."""
    tree = copy.deepcopy(tree)
    seen = -1
    to_drop: ast.UnaryOp | None = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not is_hollow(node):
            seen += 1
            if seen == index:
                doc = node.body[:1] if (isinstance(node.body[0], ast.Expr)
                                        and isinstance(node.body[0].value, ast.Constant)) else []
                node.body = doc + [ast.Return(value=ast.Constant(value=None))]
                break
        elif isinstance(node, ast.Compare):
            hit = False
            for i, op in enumerate(node.ops):
                if type(op) in FLIP_CMP:
                    seen += 1
                    if seen == index:
                        node.ops[i] = FLIP_CMP[type(op)]()
                        hit = True
                        break
            if hit:
                break
        elif isinstance(node, ast.BoolOp):
            seen += 1
            if seen == index:
                node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
                break
        elif isinstance(node, ast.BinOp) and type(node.op) in FLIP_BIN:
            seen += 1
            if seen == index:
                node.op = FLIP_BIN[type(node.op)]()
                break
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            seen += 1
            if seen == index:
                node.value = not node.value
                break
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            seen += 1
            if seen == index:
                to_drop = node
                break
    return ast.unparse(_DropNot(to_drop).visit(tree))


class _DropNot(ast.NodeTransformer):
    """Replace the one targeted `not x` with its operand."""

    def __init__(self, target: ast.UnaryOp | None) -> None:
        self.target = target

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        self.generic_visit(node)
        return node.operand if node is self.target else node


def pick(all_sites: list[tuple[str, int, str]], cap: int) -> list[int]:
    """Hollow mutants first (they catch tautological tests), then flips spread across the file."""
    hollow = [i for i, s in enumerate(all_sites) if s[0] == "hollow"]
    flips = [i for i, s in enumerate(all_sites) if s[0] != "hollow"]
    chosen = hollow[:cap]
    room = cap - len(chosen)
    if room > 0 and flips:
        step = max(1, len(flips) / room)
        chosen += [flips[int(k * step)] for k in range(min(room, len(flips)))]
    return chosen


def run_tests(root: Path, command: str, tests: list[str], timeout: float, env: dict) -> tuple[int | None, float]:
    cmd = command.replace("{tests}", " ".join(shlex.quote(t) for t in tests))
    venv = root / ".venv/bin/python"
    if cmd.startswith(("python3 ", "python ")) and venv.exists():
        cmd = f"{shlex.quote(str(venv))} {cmd.split(' ', 1)[1]}"
    start = time.monotonic()
    try:
        proc = subprocess.run(cmd, shell=True, cwd=root, env=env, timeout=timeout,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return proc.returncode, time.monotonic() - start
    except subprocess.TimeoutExpired:
        return None, timeout


def missing_runner(root: Path, command: str, env: dict) -> str | None:
    """The `-m` module of the test command, if this Python cannot import it."""
    found = re.search(r"\s-m\s+([A-Za-z_][\w.]*)", command)
    if not found:
        return None
    probe = f"python3 -c \"import {found[1]}\""
    return found[1] if run_tests(root, probe, [], 60, env)[0] != 0 else None


def builtin_python(root: Path, cfg: dict, path: str, tests: list[str]) -> tuple[int, list[str]]:
    """Returns (exit code, report lines) for one file."""
    target = root / path
    original = target.read_bytes()
    tree = ast.parse(original.decode("utf-8"))
    all_sites = sites(tree)
    if not all_sites:
        return NOTHING, [f"{path}: nothing to mutate"]
    py = cfg["python"]
    with tempfile.TemporaryDirectory() as cache:
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPYCACHEPREFIX": cache}
        code, took = run_tests(root, py["test"], tests, 600, env)
        runner = missing_runner(root, py["test"], env) if code != 0 else None
        if runner:
            return BLOCKED, [f"{path}: blocked: the test runner {runner} is not installed. Install it, or change "
                             f"python.test in {CONFIG}."]
        if code != 0:
            return BLOCKED, [f"{path}: blocked: its direct tests fail (or time out) before mutation: {', '.join(tests)}. "
                             "Make them pass first."]
        timeout = max(10.0, took * py["timeout_factor"])
        survivors, killed = [], 0
        chosen = pick(all_sites, py["max_mutants"])
        try:
            for i in chosen:
                kind, line, desc = all_sites[i]
                target.write_text(mutate(tree, i), encoding="utf-8")
                code, _ = run_tests(root, py["test"], tests, timeout, env)
                if code == 0:
                    survivors.append((kind, line, desc))
                else:
                    killed += 1
        finally:
            target.write_bytes(original)
    lines = [f"{path}: {killed}/{len(chosen)} mutants killed by {', '.join(tests)}"
             + (f" (sampled {len(chosen)} of {len(all_sites)})" if len(chosen) < len(all_sites) else "")]
    for kind, line, desc in survivors:
        hint = ("the tests pass when it returns nothing: they are tautological, check a side channel, "
                "or never call it. Assert on what it returns or does." if kind == "hollow" else
                "no test notices this change: add an assertion it breaks, or delete the code if nothing needs it.")
        lines.append(f"  survived  {path}:{line}  {desc}  -> {hint}")
    return (1 if survivors and cfg["fail_on_survivors"] else 0), lines


def changed_lines(root: Path, path: str, base: str) -> set[int] | None:
    """Lines added or edited since base; None means the whole file is new."""
    if subprocess.run(["git", "cat-file", "-e", f"{base}:{path}"], cwd=root, capture_output=True).returncode != 0:
        return None
    diff = subprocess.run(["git", "diff", "--no-color", "--unified=0", base, "--", path], cwd=root,
                          capture_output=True, text=True, check=True)
    lines: set[int] = set()
    for start, count in HUNK_RE.findall(diff.stdout):
        lines.update(range(int(start), int(start) + int(count or 1)))
    return lines


# ---------- driver ----------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--list", metavar="PATH")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    cfg = load_config(root)

    if args.list:
        for i, (kind, line, desc) in enumerate(sites(ast.parse((root / args.list).read_text(encoding="utf-8")))):
            print(f"{i:>3}  {kind:<6} line {line:<5} {desc}")
        return 0

    swarm = crap.load_config(root)
    paths = args.paths or changed_paths(root, args.base)
    targets = [p for p in paths if (root / p).is_file()
               and Path(p).suffix in swarm["source_extensions"] and Path(p).suffix not in crap.NO_BRANCH_EXT
               and not any_match(p, swarm["exclude"]) and not any_match(p, swarm["test_patterns"])
               and not any_match(p, swarm.get("test_support", [])) and not any_match(p, cfg["exclude"])]
    if not targets:
        print("mutation: nothing to mutate (no changed source files)")
        return NOTHING

    codes: list[int] = []
    by_tool: dict[int, list[str]] = {}
    builtin, unhandled = [], []
    for p in targets:
        tool = next((i for i, t in enumerate(cfg["tools"]) if any_match(p, t.get("paths", []))), None)
        if tool is not None:
            by_tool.setdefault(tool, []).append(p)
        elif p.endswith(".py"):
            builtin.append(p)
        else:
            unhandled.append(p)

    for i, files in by_tool.items():
        cmd = (cfg["tools"][i]["run"].replace("{paths_csv}", shlex.quote(",".join(files)))
               .replace("{paths}", " ".join(shlex.quote(f) for f in files)))
        print(f"$ {cmd}", flush=True)
        code = subprocess.run(cmd, shell=True, cwd=root).returncode
        codes.append(code if code in (0, BLOCKED, NOTHING, 127) else 1)

    if builtin:
        index = crap.build_index(root, swarm, repo_files(root))
        for p in builtin:
            tests = index.direct_tests(p)
            if not tests:
                print(f"{p}: uncovered: no direct test, so every mutant would survive. "
                      "Cover the uncovered: add a test named after it or importing it.", file=sys.stderr)
                codes.append(1)
                continue
            code, lines = builtin_python(root, cfg, p, tests)
            print("\n".join(lines), file=sys.stderr if code == 1 else sys.stdout)
            if code != NOTHING:
                codes.append(code)

    if unhandled:
        print(f"not mutation tested (no tool configured): {', '.join(unhandled)}. "
              f"Add one to {CONFIG} \"tools\" to test them.")
        codes.append(NOTHING)

    codes = [c for c in codes if c != NOTHING]
    if not codes:
        return NOTHING
    if any(c not in (0, BLOCKED, 127) for c in codes):
        print("mutation: failed")
        return 1
    if any(c in (BLOCKED, 127) for c in codes):
        print("mutation: blocked")
        return BLOCKED
    print("mutation: passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
