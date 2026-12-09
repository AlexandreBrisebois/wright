#!/usr/bin/env python3
"""Install the Wright agent harness into a project, and manage its packs.

    python3 install.py /path/to/project [--name "Project Name"] [--pack NAME ...] [--force] [--dry-run]
    python3 install.py /path/to/project --detect           which packs fit this project
    python3 install.py /path/to/project --add-pack NAME     add a pack to an installed harness
    python3 install.py /path/to/project --update-packs      update installed packs (local edits are kept)
    python3 install.py /path/to/project --remove-pack NAME
    python3 install.py --list-packs

--pack auto installs every detected pack. Packs pull in the packs they require.

Copies template/ into the target without overwriting existing files (unless
--force), creates the .claude/skills symlink, fills {{PROJECT_NAME}}, captures
ratchet baselines (existing debt is frozen, not failed), then runs the harness
check and prints the placeholders that are still to fill.
"""
from __future__ import annotations

import argparse
import os

import packs as packlib
import shutil
import subprocess
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent / "template"
MERGE_HINTS = {
    "AGENTS.md": "existing AGENTS.md kept; move its rules into the template's sections or .agents/core/, then replace it",
    "CLAUDE.md": "existing CLAUDE.md kept; move its content into AGENTS.md or .agents/adapters/claude.md, then make it '@AGENTS.md' + '@.agents/adapters/claude.md'",
    "GEMINI.md": "existing GEMINI.md kept; make it '@AGENTS.md' + '@.agents/adapters/gemini.md'",
    ".claude/settings.json": "existing settings kept; merge the PreToolUse guard hook from template/.claude/settings.json",
    ".github/copilot-instructions.md": "existing Copilot instructions kept; route them to AGENTS.md",
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", type=Path, nargs="?")
    ap.add_argument("--name", help="project name (default: target folder name)")
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--pack", action="append", default=[], help="install a pack with the harness ('auto' = detected)")
    ap.add_argument("--add-pack", action="append", default=[])
    ap.add_argument("--update-packs", action="store_true")
    ap.add_argument("--remove-pack")
    ap.add_argument("--detect", action="store_true")
    ap.add_argument("--list-packs", action="store_true")
    args = ap.parse_args(argv)

    if args.list_packs:
        for name, meta in packlib.available().items():
            req = f" (requires {', '.join(meta['requires'])})" if meta.get("requires") else ""
            print(f"{name:<18} {meta['version']:<7} {meta['summary']}{req}")
        return 0
    if not args.target:
        ap.error("a target project folder is required")
    target = args.target.resolve()
    if not target.is_dir():
        print(f"error: {target} is not a directory", file=sys.stderr)
        return 2
    try:
        if args.detect:
            found = packlib.detect(target)
            for name, why in found:
                print(f"{name:<18} {why}")
            if found:
                print(f"\ninstall: python3 install.py {target} --add-pack " + " --add-pack ".join(n for n, _ in found))
            else:
                print("no pack matches this project")
            return 0
        if args.add_pack or args.update_packs or args.remove_pack:
            if not (target / "scripts/harness/check.py").is_file():
                print("error: install the harness first (python3 install.py <target>)", file=sys.stderr)
                return 2
            names = expand(target, args.add_pack)
            lines = (packlib.install(target, names, args.dry_run) if names else []) + \
                (packlib.update(target, args.force, args.dry_run) if args.update_packs else []) + \
                (packlib.remove(target, args.remove_pack) if args.remove_pack else [])
            print("\n".join(lines), flush=True)
            if not args.dry_run:
                refresh(target)
            return 0
    except packlib.PackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    name = args.name or target.name
    written, skipped = [], []

    for src in sorted(TEMPLATE.rglob("*")):
        rel = src.relative_to(TEMPLATE)
        if "__pycache__" in rel.parts or src.is_dir() and not src.is_symlink():
            continue
        if any(p.is_symlink() for p in list(src.parents)[: len(rel.parts) - 1]):
            continue  # files reached through a symlinked folder (.claude/skills/*)
        dst = target / rel
        if dst.exists() or dst.is_symlink():
            if not args.force:
                skipped.append(rel.as_posix())
                continue
            if not args.dry_run:
                if dst.is_symlink() or dst.is_file():
                    dst.unlink()
                else:
                    shutil.rmtree(dst)
        written.append(rel.as_posix())
        if args.dry_run:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_symlink():
            os.symlink(os.readlink(src), dst)
        else:
            text = src.read_text(encoding="utf-8").replace("{{PROJECT_NAME}}", name)
            dst.write_text(text, encoding="utf-8")
            shutil.copymode(src, dst)

    print(f"{'would write' if args.dry_run else 'wrote'} {len(written)} files into {target}")
    for rel in skipped:
        print(f"  skipped {rel}: {MERGE_HINTS.get(rel, 'already exists')}")
    sys.stdout.flush()
    if args.dry_run:
        return 0

    try:
        names = expand(target, args.pack)
        if names:
            print("\n".join(packlib.install(target, names)), flush=True)
            subprocess.run([sys.executable, str(target / "scripts/harness/check.py"), "--root", str(target),
                            "--write-index", "--only", "skills"], capture_output=True)
            subprocess.run([sys.executable, str(target / "scripts/harness/feature_map.py"), "--root", str(target)],
                           capture_output=True)
    except packlib.PackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("\nratchets: freezing existing debt as the baseline", flush=True)
    subprocess.run([sys.executable, str(target / "scripts/harness/ratchet.py"), "--root", str(target), "--init"])
    print("\nsetup checklist (fill or delete each placeholder; start with the north star in AGENTS.md):", flush=True)
    subprocess.run([sys.executable, str(target / "scripts/harness/check.py"), "--root", str(target), "--setup"])
    print("\nnext: fill the placeholders, delete rows you don't need, add project skills,"
          "\n      add one .agents/features/<id>.json per feature (see scripts/harness/features.py),"
          "\n      set a mutation tool for non-Python code in .agents/mutation.json,"
          "\n      then run: python3 scripts/harness/check.py --write-index && python3 scripts/harness/feature_map.py"
          "\n                && python3 scripts/harness/check.py")
    return 0


def expand(target: Path, names: list[str]) -> list[str]:
    out: list[str] = []
    for n in names:
        if n == "auto":
            found = [p for p, _ in packlib.detect(target)]
            print(f"detected packs: {', '.join(found) or 'none'}")
            out += found
        else:
            out.append(n)
    return out


def refresh(target: Path) -> None:
    """After packs change: regenerate the skills index and feature map, freeze new ratchets."""
    py = sys.executable
    subprocess.run([py, str(target / "scripts/harness/check.py"), "--root", str(target), "--write-index",
                    "--only", "skills"], capture_output=True)
    subprocess.run([py, str(target / "scripts/harness/feature_map.py"), "--root", str(target)], capture_output=True)
    subprocess.run([py, str(target / "scripts/harness/ratchet.py"), "--root", str(target), "--init"])
    print("next: python3 scripts/harness/check.py (and commit the pack files with .agents/packs.lock.json)")


if __name__ == "__main__":
    sys.exit(main())
