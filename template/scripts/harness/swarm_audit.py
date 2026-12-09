#!/usr/bin/env python3
"""Read-only swarm-friction audit: where will parallel agents collide?

  swarm_audit.py                          rank the repository's worst files (Mode B)
  swarm_audit.py --area billing           only paths containing "billing"
  swarm_audit.py --paths a.py b.py        metrics for planned targets (Mode A)
  swarm_audit.py --workers api:src/api/ ui:src/ui/Cart.tsx,src/ui/cart/
  swarm_audit.py --workers saved-list checkout      (feature ids from .agents/features)
                                          placement table: is this fan-out safe?
  add --format json for machine output; --include-tests to rank test files inline

Friction = context cost x contention x coupling x change risk x blast radius:
  (loc/100) * (1 + churn) * (1 + ln(1 + co-change peers)) * (2 if CRAP risk) * (1 + blast)
CRAP risk = many decision points (>= crap_branches and >= crap_density per 100 LOC)
with no direct test (see crap.py for what counts as direct). Blast = share of checks verify.py selects.
Thresholds and excludes live in .agents/swarm.json; tune them per stack.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness_lib import ROOT, any_match, git, load_json, read_text, repo_files  # noqa: E402
import crap  # noqa: E402

DEFAULTS: dict[str, Any] = {
    "commits": 300, "bulk_commit_files": 100, "source_extensions": [".py", ".ts", ".tsx", ".js", ".go", ".cs"],
    "exclude": [], "test_patterns": ["**/test_*.py", "**/*.test.*", "**/*.spec.*", "**/tests/**"],
    "test_support": ["**/e2e/**", "**/mocks/**", "**/__mocks__/**", "**/fixtures/**", "**/testing/**"],
    "thresholds": {"min_loc": 250, "hotspot_loc": 400, "god_file_loc": 1500, "test_monolith_loc": 1500,
                   "imports": 15, "crap_branches": 35, "crap_density": 12, "yes_churn": 12, "yes_peers": 35,
                   "smell_churn": 8, "leaf_max_churn": 3, "leaf_max_peers": 20, "coupling_pairs": 3},
}
IMPORT_RE = re.compile(r"^\s*(?:import\b|from\s+\S+\s+import\b|using\s+[\w.]+;|#include\b|require\(|use\s+[\w:]+)", re.M)


def load_config(root: Path) -> dict:
    path = root / ".agents/swarm.json"
    cfg: dict[str, Any] = {**DEFAULTS, **(load_json(path) if path.is_file() else {})}
    cfg["thresholds"] = {**DEFAULTS["thresholds"], **cfg.get("thresholds", {})}
    return cfg


def history(root: Path, commits: int, bulk: int) -> tuple[dict[str, int], dict[str, dict[str, int]]]:
    churn: dict[str, int] = defaultdict(int)
    pairs: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    try:
        log = git(root, "log", "--name-only", "--pretty=format:@@", f"-n{commits}")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return churn, pairs
    for block in log.split("@@"):
        files = [f for f in block.split("\n") if f.strip()]
        if not files or len(files) > bulk:  # mass renames/formatting say nothing about coupling
            continue
        for f in files:
            churn[f] += 1
            for g in files:
                if g != f:
                    pairs[f][g] += 1
    return churn, pairs


def blast_radius(root: Path, path: str) -> tuple[float, bool]:
    try:
        import verify  # noqa: PLC0415
        sel = verify.plan(root, [path])
        return sel["blast_radius"], sel["union"]
    except Exception:
        return 0.0, False


def analyze(root: Path, cfg: dict, explicit: list[str], area: str | None, include_tests: bool) -> dict:
    th = cfg["thresholds"]
    files = repo_files(root)
    churn, pairs = history(root, cfg["commits"], cfg["bulk_commit_files"])
    is_test = lambda p: any_match(p, cfg["test_patterns"])  # noqa: E731
    index = crap.build_index(root, cfg, files)

    explicit_set = set(explicit)
    candidates = []
    for f in files:
        if f in explicit_set:
            candidates.append(f)
        elif not explicit_set and Path(f).suffix in cfg["source_extensions"] and not any_match(f, cfg["exclude"]):
            if area is None or area in f:
                candidates.append(f)

    records: list[dict[str, Any]] = []
    monoliths: list[dict[str, Any]] = []
    for f in candidates:
        text = read_text(root / f)
        if text is None:
            continue
        loc = sum(1 for line in text.splitlines() if line.strip())
        test = is_test(f)
        if test and not include_tests and not explicit_set:
            if loc >= th["test_monolith_loc"]:
                monoliths.append({"path": f, "loc": loc, "churn": churn.get(f, 0), "peers": len(pairs.get(f, {}))})
            continue
        if loc < th["min_loc"] and not explicit_set:
            continue
        branches = crap.count_branches(f, text)
        density = round(branches * 100 / loc, 1) if loc else 0.0
        tested = test or index.has_direct_test(f)
        risky = branches >= th["crap_branches"] and density >= th["crap_density"] and not tested
        imports = len(IMPORT_RE.findall(text))
        c, peers = churn.get(f, 0), len(pairs.get(f, {}))
        blast, union = blast_radius(root, f)
        smells = []
        if loc >= th["hotspot_loc"]:
            smells.append(f"size {loc} LOC")
        if imports >= th["imports"]:
            smells.append(f"{imports} imports")
        if risky:
            smells.append(f"CRAP risk: {branches} branches ({density}/100 LOC), no direct test")
        if union:
            smells.append("unclassified path: verify runs every check")
        friction = (loc / 100) * (1 + c) * (1 + math.log1p(peers)) * (2 if risky else 1) * (1 + blast)
        records.append({
            "path": f, "loc": loc, "branches": branches, "density": density, "imports": imports,
            "churn": c, "peers": peers, "has_direct_test": tested, "crap_risk": risky,
            "blast_radius": blast, "union": union, "smells": smells, "friction": round(friction),
            "hotspot": loc >= th["hotspot_loc"] or risky or (c >= th["yes_churn"] and peers >= th["yes_peers"]),
            "verdict": verdict(c, peers, loc, smells, risky, th),
        })
    records.sort(key=lambda r: r["friction"], reverse=True)
    monoliths.sort(key=lambda r: r["loc"], reverse=True)
    return {"records": records, "test_monoliths": monoliths, "pairs": pairs, "missing": sorted(explicit_set - set(files))}


def verdict(churn: int, peers: int, loc: int, smells: list[str], crap: bool, th: dict) -> str:
    if (churn >= th["yes_churn"] and peers >= th["yes_peers"]) or (churn >= th["smell_churn"] and smells) or loc >= th["god_file_loc"]:
        return "YES: swarm bottleneck; divert new behavior into a new seam"
    if churn <= th["leaf_max_churn"] and peers <= th["leaf_max_peers"]:
        if crap:
            return "CONDITIONAL: quiet but untested branching; pin behavior with a test before editing"
        return "NO / DEFER: stable leaf; refactor only when a change targets it"
    return "CONDITIONAL: split within the next authorized slice that touches it"


def placement(root: Path, cfg: dict, workers: dict[str, list[str]]) -> dict:
    """Mode A: check a proposed fan-out before any worker starts."""
    files = repo_files(root)
    th = cfg["thresholds"]

    def expand(claim: str) -> list[str]:
        if claim.endswith("/"):
            return [f for f in files if f.startswith(claim)]
        return [claim]

    owned = {w: sorted({f for c in claims for f in expand(c)}) for w, claims in workers.items()}
    report = analyze(root, cfg, sorted({f for fs in owned.values() for f in fs if (root / f).is_file()}), None, True)
    by_path = {r["path"]: r for r in report["records"]}
    pairs = report["pairs"]
    rows, problems = [], []
    names = list(owned)
    for i, w in enumerate(names):
        overlaps = sorted({f for o in names if o != w for f in set(owned[w]) & set(owned[o])})
        hot = [f for f in owned[w] if by_path.get(f, {}).get("verdict", "").startswith("YES")]
        pin_first = [f for f in owned[w] if by_path.get(f, {}).get("crap_risk")]
        coupled = []
        for o in names[i + 1:]:
            for f in owned[w]:
                for g in owned[o]:
                    n = pairs.get(f, {}).get(g, 0)
                    if n >= th["coupling_pairs"]:
                        coupled.append(f"{f} <-> {g} ({o}, {n} co-changes)")
        try:
            import verify  # noqa: PLC0415
            sel: dict[str, Any] = verify.plan(root, owned[w]) if owned[w] else {"checks": [], "union": False}
            checks = [c["command"] for c in sel["checks"]]
            union = sel["union"]
        except Exception:
            checks, union = [], False
        safe = not overlaps and not hot and not coupled and not union and bool(owned[w])
        rows.append({"worker": w, "files": owned[w], "overlaps": overlaps, "hotspots": hot, "pin_first": pin_first,
                     "coupled_with_other_workers": coupled, "slice_checks": checks,
                     "union_verify": union, "parallel_safe": safe})
        if not safe:
            problems.append(w)
    return {"workers": rows, "go": not problems, "blocked_workers": problems}


def render(report: dict, top: int) -> str:
    out = ["# Swarm friction audit", ""]
    if report["missing"]:
        out.append(f"Not found (new files are fine in Mode A): {', '.join(report['missing'])}\n")
    for i, r in enumerate(report["records"][:top], 1):
        out.append(f"{i}. `{r['path']}`: {r['loc']} LOC | branches {r['branches']} | churn {r['churn']} | "
                   f"peers {r['peers']} | blast {r['blast_radius']} | friction {r['friction']}")
        if r["smells"]:
            out.append(f"   - signals: {'; '.join(r['smells'])}")
        out.append(f"   - verdict: **{r['verdict']}**")
    if report["test_monoliths"]:
        out += ["", "## Catch-all test files (append-only collision points)"]
        out += [f"- `{m['path']}`: {m['loc']} LOC | churn {m['churn']} | peers {m['peers']}" for m in report["test_monoliths"][:top]]
    return "\n".join(out)


def render_placement(p: dict) -> str:
    out = ["| Worker | Files | Hotspots | Pin first (CRAP) | Cross-worker coupling | Slice checks | Parallel-safe |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in p["workers"]:
        problems = r["overlaps"] and f"OVERLAP: {', '.join(r['overlaps'])}" or ""
        out.append(f"| {r['worker']} | {len(r['files'])} | {', '.join(r['hotspots']) or '-'} | "
                   f"{', '.join(r['pin_first']) or '-'} | "
                   f"{'; '.join(r['coupled_with_other_workers']) or '-'} | "
                   f"{'UNION (unclassified paths)' if r['union_verify'] else '<br>'.join(r['slice_checks']) or '-'} | "
                   f"{'yes' if r['parallel_safe'] else 'NO ' + problems} |")
    out.append("")
    pins = [f for r in p["workers"] for f in r["pin_first"]]
    if pins:
        out.append(f"Phase 0: pin with direct tests before fan-out: {', '.join(pins)}")
    out.append("GO: fan out." if p["go"] else f"NO-GO: fix placement for {', '.join(p['blocked_workers'])} "
               "(anchor shared files in phase 0, split hotspots, or merge coupled workers).")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--paths", nargs="*", default=[])
    ap.add_argument("--area")
    ap.add_argument("--workers", nargs="*", default=[], help="name:path,dir/,... per worker")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--include-tests", action="store_true")
    ap.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    cfg = load_config(root)

    if args.workers:
        workers = {}
        for spec in args.workers:
            name, sep, claims = spec.partition(":")
            if sep:
                workers[name] = [c for c in claims.split(",") if c]
                continue
            import features  # noqa: PLC0415
            from harness_lib import claims_for  # noqa: PLC0415
            try:
                m = features.feature(features.load(root), name)
            except features.ConfigError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            workers[name] = claims_for(m["paths"] + m["tests"], repo_files(root))
        p = placement(root, cfg, workers)
        print(json.dumps(p, indent=2) if args.format == "json" else render_placement(p))
        return 0 if p["go"] else 1

    report = analyze(root, cfg, args.paths, args.area, args.include_tests)
    report.pop("pairs")
    if args.format == "json":
        report["records"] = report["records"][: max(args.top, len(args.paths))]
        print(json.dumps(report, indent=2))
    else:
        print(render(report, max(args.top, len(args.paths))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
