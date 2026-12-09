#!/usr/bin/env python3
"""Ratchets: legacy debt may shrink, never grow.

Each rule is one file, .agents/ratchets/<id>.json (one file per rule, so
parallel slices rarely touch the same one):

  {"description": "why this matters",
   "paths": ["src/**"], "exclude": ["**/generated/**"],
   "metric": "loc",     "over": 500,          # file size: legacy files may not grow
   # or
   "metric": "pattern", "pattern": "regex",   # occurrences per file may not grow
   # or
   "metric": "crap",                          # untested branch-heavy files (crap.py)
   "baseline": {"src/legacy.py": 812}}        # null until captured with --init

  ratchet.py             check every rule; exit 1 if anything grew
  ratchet.py --init      capture baselines for rules whose baseline is null
  ratchet.py --tighten   lower baselines to current values (run in the integration lane)

loc:     a file may not exceed max(over, baseline[file]); files absent from the
         baseline must stay <= over.
pattern: a file may not have more matches than baseline[file] (absent = 0).
crap:    no new CRAP-risk files; a listed file may not gain decision points while
         still untested. Giving it a direct test removes it (lock in with --tighten).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness_lib import ROOT, any_match, load_json, read_text, repo_files, write_json  # noqa: E402

RULES_DIR = ".agents/ratchets"


def measure(root: Path, rule: dict, files: list[str]) -> dict[str, int]:
    if rule.get("metric") == "crap":
        import crap  # noqa: PLC0415
        paths, exclude = rule.get("paths", ["**"]), rule.get("exclude", [])
        return {f: n for f, n in crap.crap_files(root).items() if any_match(f, paths) and not any_match(f, exclude)}
    paths, exclude = rule.get("paths", ["**"]), rule.get("exclude", [])
    pattern = re.compile(rule["pattern"], re.M) if rule.get("metric") == "pattern" else None
    values: dict[str, int] = {}
    for f in files:
        if not any_match(f, paths) or any_match(f, exclude) or f.startswith(RULES_DIR):
            continue
        text = read_text(root / f)
        if text is None:
            continue
        if pattern:
            n = len(pattern.findall(text))
            if n:
                values[f] = n
        else:
            n = sum(1 for line in text.splitlines() if line.strip())
            if n > rule.get("over", 500):
                values[f] = n
    return values


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=ROOT)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--init", action="store_true")
    mode.add_argument("--tighten", action="store_true")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    rules = sorted((root / RULES_DIR).glob("*.json")) if (root / RULES_DIR).is_dir() else []
    files = repo_files(root)
    errors, notes = [], []

    for path in rules:
        rule = load_json(path)
        rid = path.stem
        if rule.get("metric") not in ("loc", "pattern", "crap"):
            errors.append(f"{rid}: metric must be 'loc', 'pattern' or 'crap'")
            continue
        current = measure(root, rule, files)
        baseline = rule.get("baseline")
        if baseline is None:
            if args.init:
                rule["baseline"] = current
                write_json(path, rule)
                notes.append(f"{rid}: baseline captured ({len(current)} files)")
            else:
                errors.append(f"{rid}: no baseline yet; run: python3 scripts/harness/ratchet.py --init")
            continue
        over = rule.get("over", 500) if rule["metric"] == "loc" else 0
        tightened = {}
        for f, n in sorted(current.items()):
            allowed = max(over, baseline.get(f, over)) if rule["metric"] == "loc" else baseline.get(f, 0)
            if n > allowed:
                errors.append(f"{rid}: {f} grew to {n} (allowed {allowed}). {rule.get('description', '')}".strip())
        for f, allowed in baseline.items():
            n = current.get(f, 0)
            if n < allowed:
                tightened[f] = n
        if tightened:
            if args.tighten:
                rule["baseline"] = {f: n for f, n in {**baseline, **tightened}.items() if n > 0 and (rule["metric"] != "loc" or n > over)}
                write_json(path, rule)
                notes.append(f"{rid}: tightened {len(tightened)} entries")
            else:
                notes.append(f"{rid}: {len(tightened)} entries shrank; lock it in with --tighten")

    for note in notes:
        print(f"note: {note}")
    for e in errors:
        print(f"error: [ratchet] {e}", file=sys.stderr)
    print(f"ratchets: {'failed' if errors else 'passed'} ({len(rules)} rules, {len(errors)} errors)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
