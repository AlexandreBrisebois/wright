#!/usr/bin/env python3
"""Mutation testing for TypeScript with Stryker, scoped to changed lines.

  tsmutate.py FILE.ts...           mutate lines changed against HEAD
  tsmutate.py --base REF FILE.ts   mutate lines changed against REF
  tsmutate.py --all FILE.ts        mutate every line
  tsmutate.py --probe              exit 0 if Stryker is installed and configured, else 127

Each file runs from the nearest folder that has a Stryker config, which names
the test runner. A mutant no test executes counts as a survivor.

Exit 0 no survivors; 1 survivors; 77 blocked (Stryker not installed or
configured, or tests fail before mutation); 78 nothing to mutate.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mutate  # noqa: E402
from harness_lib import ROOT, repo_files  # noqa: E402

BLOCKED, NOTHING, MISSING = 77, 78, 127
CONFIGS = tuple(f"{prefix}{stem}.{kind}" for prefix in ("", ".") for stem in ("stryker.config", "stryker.conf")
                for kind in ("json", "mjs", "cjs", "js"))
REPORT = "reports/mutation/mutation.json"
SURVIVING = {"Survived": "the tests still pass", "NoCoverage": "no test executes it"}
SHOWN = 20
COLOR_RE = re.compile(r"\x1b\[[0-9;]*m")


def spans(lines: set[int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for line in sorted(lines):
        if out and line == out[-1][1] + 1:
            out[-1] = (out[-1][0], line)
        else:
            out.append((line, line))
    return out


def reason(output: str) -> str:
    """Stryker's own error lines and the tests they name, without the stack trace."""
    lines = COLOR_RE.sub("", output).strip().splitlines()
    named = [line for line in lines if " ERROR " in line or line.startswith("\t")]
    return "\n".join(named[:12] or lines[-15:])


def config_in(folder: Path) -> Path | None:
    return next((folder / name for name in CONFIGS if (folder / name).is_file()), None)


def package_of(root: Path, path: str) -> Path | None:
    for folder in (root / path).parents:
        if config_in(folder):
            return folder
        if folder == root:
            break
    return None


def stryker_for(root: Path, package: Path) -> Path | None:
    """The package's own Stryker, or one a workspace hoisted above it."""
    for folder in (package, *package.parents):
        binary = folder / "node_modules/.bin/stryker"
        if binary.is_file():
            return binary
        if folder == root:
            break
    return None


def report_path(package: Path) -> Path:
    config = config_in(package)
    if config and config.suffix == ".json":
        try:
            named = json.loads(config.read_text(encoding="utf-8")).get("jsonReporter", {}).get("fileName")
        except ValueError:
            named = None
        if named:
            return package / named
    return package / REPORT


def installed(root: Path) -> bool:
    packages = {(root / f).parent for f in repo_files(root) if Path(f).name in CONFIGS}
    return any(stryker_for(root, package) for package in packages)


def summarize(name: str, mutants: list[dict], lines: set[int] | None) -> tuple[int, list[str]]:
    scored = [m for m in mutants if m["status"] in {"Killed", "Timeout", *SURVIVING}
              and (lines is None or m["location"]["start"]["line"] in lines)]
    if not scored:
        return NOTHING, [f"{name}: nothing to mutate on the selected lines"]
    alive = sorted((m for m in scored if m["status"] in SURVIVING), key=lambda m: m["location"]["start"]["line"])
    report = [f"{name}: {len(scored) - len(alive)}/{len(scored)} mutants killed"]
    for m in alive[:SHOWN]:
        replacement = " ".join(m.get("replacement", "").split())[:60]
        report.append(f"  survived  {name}:{m['location']['start']['line']}  {m['mutatorName']} -> {replacement!r}"
                      f"  -> {SURVIVING[m['status']]}")
    if len(alive) > SHOWN:
        report.append(f"  ... and {len(alive) - SHOWN} more")
    return (1 if alive else 0), report


def run_package(root: Path, package: Path, files: dict[str, set[int] | None]) -> tuple[int, list[str]]:
    binary = stryker_for(root, package)
    prefix = package.relative_to(root)
    if not binary:
        return BLOCKED, [f"tsmutate: blocked: Stryker is not installed for {prefix.as_posix()}"]
    targets = []
    for name, lines in files.items():
        targets += [name] if lines is None else [f"{name}:{first}-{last}" for first, last in spans(lines)]
    report = report_path(package)
    existed = report.is_file()
    report.unlink(missing_ok=True)
    run = subprocess.run([str(binary), "run", "--mutate", ",".join(targets), "--reporters", "json",
                          "--cleanTempDir", "always"], cwd=package, capture_output=True, text=True)
    if run.returncode != 0 or not report.is_file():
        return BLOCKED, [f"tsmutate: blocked: Stryker did not finish\n{reason(run.stdout + run.stderr)}"]
    results = json.loads(report.read_text(encoding="utf-8"))["files"]
    if not existed:
        report.unlink()
        for folder in report.parents:
            if folder == package or any(folder.iterdir()):
                break
            folder.rmdir()
    codes, output = [], []
    for name, lines in files.items():
        code, text = summarize((prefix / name).as_posix(), results.get(name, {}).get("mutants", []), lines)
        codes.append(code)
        output += text
    for code in (1, 0):
        if code in codes:
            return code, output
    return NOTHING, output


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    if args.probe:
        return 0 if installed(root) else MISSING
    if not hasattr(mutate, "changed_lines"):
        print("tsmutate: blocked: the harness scripts are older than this pack; run `wright . --update`")
        return BLOCKED
    targets: dict[Path, dict[str, set[int] | None]] = {}
    for path in args.paths:
        package = package_of(root, path)
        if package is None:
            print(f"tsmutate: blocked: Stryker is not installed or configured (no stryker.config.* above {path})")
            return BLOCKED
        lines = None if args.all else mutate.changed_lines(root, path, args.base)
        if lines is None or lines:
            targets.setdefault(package, {})[(root / path).relative_to(package).as_posix()] = lines
    codes = []
    for package, files in targets.items():
        code, output = run_package(root, package, files)
        print("\n".join(output), flush=True)
        codes.append(code)
    for code in (1, BLOCKED, 0):
        if code in codes:
            return code
    if not codes:
        print("tsmutate: nothing to mutate on the changed lines")
    return NOTHING


if __name__ == "__main__":
    sys.exit(main())
