#!/usr/bin/env python3
"""CRAP change risk: branch-heavy code with no direct test.

A module is a CRAP risk when it has many decision points (>= crap_branches and
>= crap_density per 100 LOC, from .agents/swarm.json) and no *direct* test:

  direct test = a test file named after the module (test_orders.py,
                orders.test.ts, orders.voting.spec.ts, OrdersServiceTests.cs,
                orders_test.go), or a test that imports the module by path
                (from app.api.orders import ..., import "../api/orders").
                For C#/Java/Kotlin/Swift, a test that names the type also counts.

Generic names (index, utils, helpers, page, ...) only count when the test sits
next to the module, so one `utils.test.ts` doesn't vouch for every utils file.

  crap.py --gate [--base REF] [PATHS...]
      fail if a changed source file is a CRAP risk: pin its behavior with a
      direct test in the same change (that also clears the risk)
      A Go file also passes when its package tests cover at least
      thresholds.go_coverage percent of its statements (.agents/swarm.json)
  crap.py --list
      list every CRAP-risk file in the repository
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness_lib import ROOT, any_match, changed_paths, read_text, repo_files  # noqa: E402

STRIP_RE = re.compile(r"//[^\n]*|#[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S)
DECISION_RE = re.compile(r"\b(?:if|elif|else\s+if|case|catch|except|for|foreach|while|when)\b|&&|\|\||\?\?|\s\?\s")
WORD_OPS_RE = re.compile(r"\b(?:and|or|unless)\b")  # Python/Ruby boolean operators
NO_BRANCH_EXT = {".yml", ".yaml", ".json", ".css", ".scss", ".sql", ".md", ".toml", ".xml", ".html"}
TYPE_NAMED_EXT = {".cs", ".java", ".kt", ".swift"}
IMPORT_LINE_RE = re.compile(
    r"^\s*(?:import\b.*|from\s+\S+\s+import\b.*|.*\brequire\(.*|.*\bimport\(.*|using\s+[\w.]+;|#include\b.*|use\s+[\w:]+.*|export\s+.*\bfrom\b.*)$",
    re.M)
GENERIC_STEMS = {"index", "utils", "util", "helpers", "helper", "main", "__init__", "types", "constants",
                 "page", "layout", "route", "routes", "mod", "lib", "common", "config", "app", "service"}
TEST_AFFIX_RE = re.compile(r"(?:[._-](?:test|tests|spec|specs)|Tests?|Spec)$")


def load_config(root: Path) -> dict:
    import swarm_audit  # noqa: PLC0415
    return swarm_audit.load_config(root)


def count_branches(path: str, text: str) -> int:
    ext = PurePosixPath(path).suffix
    if ext in NO_BRANCH_EXT:
        return 0
    code = STRIP_RE.sub("", text)
    n = len(DECISION_RE.findall(code))
    if ext in (".py", ".rb"):
        n += len(WORD_OPS_RE.findall(code))
    return n


def subject_of(test_path: str) -> str:
    """'tests/api/test_orders.py' -> 'orders'; 'Cart.voting.test.tsx' -> 'cart'."""
    name = PurePosixPath(test_path).name
    base = name.rsplit(".", 1)[0] if "." in name else name
    base = TEST_AFFIX_RE.sub("", base)
    base = re.sub(r"^(?:test_|test-)", "", base)
    return base.split(".")[0].lower()


class TestIndex:
    """Everything the direct-test rule needs from the test files, read once."""

    def __init__(self, root: Path, tests: list[str]):
        self.by_subject: dict[str, list[str]] = {}
        self.import_refs: list[tuple[str, str]] = []   # (test file, normalized import line)
        self.type_tokens: dict[str, set[str]] = {}     # test file -> type names it mentions
        for t in tests:
            self.by_subject.setdefault(subject_of(t), []).append(t)
            text = read_text(root / t) or ""
            for line in IMPORT_LINE_RE.findall(text):
                ref = re.sub(r"/+", "/", line.replace("\\", "/").replace(".", "/"))
                self.import_refs.append((t, ref))
            if PurePosixPath(t).suffix in TYPE_NAMED_EXT:
                self.type_tokens[t] = set(re.findall(r"\b[A-Z][A-Za-z0-9_]{2,}\b", text))

    def direct_tests(self, path: str) -> list[str]:
        """The test files that test this module directly (by name, import path or type)."""
        p = PurePosixPath(path)
        stem = p.name.split(".")[0]
        generic = stem.lower() in GENERIC_STEMS
        module_dir = p.parent.as_posix()
        found: list[str] = []
        for t in self.by_subject.get(stem.lower(), []):
            tdir = PurePosixPath(t).parent
            near = tdir.as_posix() == module_dir or tdir.parent.as_posix() == module_dir or \
                (module_dir not in ("", ".") and module_dir.split("/")[-1] in tdir.parts)
            if near or not generic:
                found.append(t)
        parent = p.parent.name
        tail = f"{parent}/{stem}" if parent else stem
        boundary = r"(?=$|[/'\"\s;),])"
        tail_re = re.compile(r"(?:^|[/'\"\s])" + re.escape(tail) + boundary)
        stem_re = re.compile(r"(?:^|[/'\"\s])" + re.escape(stem) + boundary)
        for t, ref in self.import_refs:
            if tail_re.search(ref) or (not generic and stem_re.search(ref)):
                found.append(t)
        if p.suffix in TYPE_NAMED_EXT and not generic:
            found += [t for t, names in self.type_tokens.items() if stem in names]
        return sorted(set(found))

    def has_direct_test(self, path: str) -> bool:
        return bool(self.direct_tests(path))


def build_index(root: Path, cfg: dict, files: list[str]) -> TestIndex:
    return TestIndex(root, [f for f in files if any_match(f, cfg["test_patterns"])])


def assess(root: Path, cfg: dict, path: str, index: TestIndex) -> dict | None:
    """Branch metrics and CRAP verdict for one source file (None if not source)."""
    if any_match(path, cfg["test_patterns"]) or PurePosixPath(path).suffix not in cfg["source_extensions"]:
        return None
    if any_match(path, cfg["exclude"]) or any_match(path, cfg.get("test_support", [])):
        return None  # test helpers and mocks are exercised by the tests that use them
    text = read_text(root / path)
    if text is None:
        return None
    th = cfg["thresholds"]
    loc = sum(1 for line in text.splitlines() if line.strip())
    branches = count_branches(path, text)
    density = round(branches * 100 / loc, 1) if loc else 0.0
    tested = index.has_direct_test(path)
    risky = branches >= th["crap_branches"] and density >= th["crap_density"]
    return {"path": path, "loc": loc, "branches": branches, "density": density,
            "has_direct_test": tested, "crap_risk": risky and not tested}


def go_module(root: Path, path: str) -> tuple[Path, str, str]:
    """(folder of the nearest go.mod, path inside it, that file's package)."""
    folder = next((f for f in (root / path).parents if f == root or (f / "go.mod").is_file()), root)
    inside = (root / path).relative_to(folder).as_posix()
    return folder, inside, "./" + PurePosixPath(inside).parent.as_posix()


def go_coverage(root: Path, path: str) -> float | None:
    """Share of a Go file's statements its package tests execute; None if unmeasured."""
    module, inside, package = go_module(root, path)
    with tempfile.TemporaryDirectory() as scratch:
        profile = Path(scratch) / "cover.out"
        try:
            run = subprocess.run(["go", "test", "-count=1", f"-coverprofile={profile}", package],
                                 cwd=module, capture_output=True)
        except FileNotFoundError:
            return None
        if run.returncode != 0 or not profile.is_file():
            return None
        total = covered = 0
        for row in profile.read_text(encoding="utf-8").splitlines()[1:]:
            where, statements, hits = row.rsplit(" ", 2)
            if ("/" + where.rsplit(":", 1)[0]).endswith("/" + inside):
                total += int(statements)
                covered += int(statements) if int(hits) else 0
    return 100 * covered / total if total else None


def covered_enough(root: Path, cfg: dict, path: str) -> bool:
    """Go tests are named for behavior, so measured coverage also counts as tested."""
    floor = cfg["thresholds"].get("go_coverage")
    if not floor or not path.endswith(".go"):
        return False
    share = go_coverage(root, path)
    if share is None:
        return False
    print(f"crap gate: {path}: package tests cover {share:.0f}% of statements (floor {floor}%)")
    return share >= floor


def crap_files(root: Path) -> dict[str, int]:
    """Every CRAP-risk file -> branch count (used by the 'crap' ratchet metric)."""
    cfg = load_config(root)
    files = repo_files(root)
    index = build_index(root, cfg, files)
    out = {}
    for f in files:
        r = assess(root, cfg, f, index)
        if r and r["crap_risk"]:
            out[f] = r["branches"]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--gate", action="store_true")
    mode.add_argument("--list", action="store_true")
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args(argv)
    root = args.root.resolve()

    if args.list:
        for f, n in sorted(crap_files(root).items(), key=lambda kv: -kv[1]):
            print(f"{n:5d} branches  {f}")
        return 0

    try:
        paths = sorted(set(args.paths)) or changed_paths(root, args.base)
    except subprocess.CalledProcessError as exc:
        print(f"error: git: {exc.stderr.strip()}", file=sys.stderr)
        return 1
    cfg = load_config(root)
    index = build_index(root, cfg, repo_files(root))
    failures = [r for r in (assess(root, cfg, p, index) for p in paths if (root / p).is_file()) if r and r["crap_risk"]
                and not covered_enough(root, cfg, r["path"])]
    for r in failures:
        print(f"error: [crap] {r['path']}: {r['branches']} decision points ({r['density']}/100 LOC) and no "
              f"direct test. Pin its current behavior with a test named after it or importing it, in this "
              f"same change, before (or while) editing it.", file=sys.stderr)
    print(f"crap gate: {'failed' if failures else 'passed'} ({len(paths)} paths, {len(failures)} untested risky modules)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
