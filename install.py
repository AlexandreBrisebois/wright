#!/usr/bin/env python3
"""Install the Wright agent harness into a project, and manage its packs.

    python3 install.py /path/to/project [--name "Project Name"] [--pack NAME ...] [--force] [--dry-run]
    python3 install.py /path/to/project --detect           which packs fit this project
    python3 install.py /path/to/project --add-pack NAME     add a pack to an installed harness
    python3 install.py /path/to/project --update-packs      update installed packs (local edits are kept)
    python3 install.py /path/to/project --update-core       update scripts/harness and .agents/hooks (local edits are kept)
    python3 install.py /path/to/project --update            --update-core and --update-packs
    python3 install.py /path/to/project --remove-pack NAME
    python3 install.py /path/to/project --verify            smoke-test the installed harness
    python3 install.py --list-packs

Installed as a package, `wright` replaces `python3 install.py`.

--pack auto installs every detected pack. Packs pull in the packs they require.

Copies template/ into the target without overwriting existing files (unless
--force), creates the .claude/skills symlink, fills {{PROJECT_NAME}}, captures
ratchet baselines (existing debt is frozen, not failed), then runs the harness
check and prints the placeholders that are still to fill.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os

import packs as packlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent / "template"
# Created here, not copied: a built package cannot carry symlinks.
LINKS = {".claude/skills": "../.agents/skills"}
# Wright's code, as opposed to project content: --update-core may replace these, and only these.
CORE_PATHS = ("scripts/harness/", ".agents/hooks/")
CORE_LOCK = ".agents/wright.lock.json"
# The lint rules the harness is kept clean against (pyproject.toml selects the same set).
RUFF_RULES = "E4,E7,E9,F,B"
# {src} is Wright's copy of the skipped file.
MERGE_HINTS = {
    "AGENTS.md": """kept yours, so the harness protocol is not installed.
      1. rename yours to AGENTS.old.md
      2. run the installer again (it writes only what is missing)
      3. move your rules from AGENTS.old.md into AGENTS.md or .agents/core/, then delete AGENTS.old.md""",
    "CLAUDE.md": """kept yours, so Claude may not load the harness.
      1. move your text into AGENTS.md (every agent) or .agents/adapters/claude.md (Claude only)
      2. make CLAUDE.md exactly these two lines:
           @AGENTS.md
           @.agents/adapters/claude.md""",
    "GEMINI.md": """kept yours, so Gemini may not load the harness.
      1. move your text into AGENTS.md (every agent) or .agents/adapters/gemini.md (Gemini only)
      2. make GEMINI.md exactly these two lines:
           @AGENTS.md
           @.agents/adapters/gemini.md""",
    ".claude/settings.json": """kept yours, so the edit guard may not be active in Claude Code.
      Add the hooks.PreToolUse entry from {src}
      to your file. If you already have a PreToolUse list, append the entry to it.""",
    ".github/copilot-instructions.md": """kept yours, so Copilot may not follow the harness.
      1. move your rules into AGENTS.md
      2. replace the file's content with that of {src}""",
    ".claude/skills": """kept yours, so Claude cannot see the harness skills.
      1. move your skills into .agents/skills/
      2. remove .claude/skills
      3. run the installer again to create the link""",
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
    ap.add_argument("--update-core", action="store_true", help="update the harness scripts and hooks")
    ap.add_argument("--update", action="store_true", help="--update-core and --update-packs")
    ap.add_argument("--remove-pack")
    ap.add_argument("--detect", action="store_true")
    ap.add_argument("--verify", action="store_true", help="run harness check, ruff and pyright on an installed target")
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
    args.update_core, args.update_packs = args.update_core or args.update, args.update_packs or args.update
    if args.verify:
        return verify(target)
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
        if args.add_pack or args.update_packs or args.remove_pack or args.update_core:
            if not (target / "scripts/harness/check.py").is_file():
                print("error: install the harness first (python3 install.py <target>)", file=sys.stderr)
                return 2
            names = expand(target, args.add_pack)
            lines = (update_core(target, args.force, args.dry_run) if args.update_core else []) + \
                (packlib.install(target, names, args.dry_run) if names else []) + \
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

    sources = {src.relative_to(TEMPLATE) for src in TEMPLATE.rglob("*")} | {Path(link) for link in LINKS}
    for rel in sorted(sources):
        src, link = TEMPLATE / rel, LINKS.get(rel.as_posix())
        if "__pycache__" in rel.parts or not link and src.is_dir():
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
        if link:
            os.symlink(link, dst)
        else:
            text = src.read_text(encoding="utf-8").replace("{{PROJECT_NAME}}", name)
            dst.write_text(text, encoding="utf-8")
            shutil.copymode(src, dst)

    if not args.dry_run:
        record_core(target, [rel for rel in written if rel.startswith(CORE_PATHS)])
    print(f"{'would write' if args.dry_run else 'wrote'} {len(written)} files into {target}")
    for rel in skipped:
        print(f"  skipped {rel}: {MERGE_HINTS.get(rel, 'already exists').format(src=TEMPLATE / rel)}")
    if skipped:
        print(f"  to compare a skipped file with Wright's copy: diff <file> {TEMPLATE}/<file>")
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


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_core_lock(target: Path) -> dict[str, str]:
    path = target / CORE_LOCK
    return json.loads(path.read_text(encoding="utf-8"))["files"] if path.is_file() else {}


def write_core_lock(target: Path, files: dict[str, str]) -> None:
    path = target / CORE_LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"files": files}, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def record_core(target: Path, rels: list[str]) -> None:
    """Remember what was installed, so a later update can tell Wright's text from local edits."""
    if rels:
        write_core_lock(target, {**read_core_lock(target), **{rel: digest(target / rel) for rel in rels}})


def core_files() -> list[str]:
    return sorted(p.relative_to(TEMPLATE).as_posix() for p in TEMPLATE.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and p.relative_to(TEMPLATE).as_posix().startswith(CORE_PATHS))


def update_core(target: Path, force: bool = False, dry_run: bool = False) -> list[str]:
    """Bring scripts/harness and .agents/hooks to this Wright's version. A file the project
    edited, or one with no record of what was installed, is kept unless --force."""
    recorded, report = read_core_lock(target), []
    files, current = {}, set(core_files())
    for rel in sorted(current):
        src, dst = TEMPLATE / rel, target / rel
        new = digest(src)
        old = recorded.get(rel)
        if dst.exists() and digest(dst) == new:
            files[rel] = new
            continue
        if dst.exists() and not force and (old is None or digest(dst) != old):
            why = "edited locally" if old else "no record of what was installed"
            report.append(f"  kept {rel} ({why}); compare: diff {dst} {src}   replace: --update-core --force")
            if old:
                files[rel] = old
            continue
        report.append(f"  {'added' if not dst.exists() else 'updated'} {rel}")
        if not dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            shutil.copymode(src, dst)
        files[rel] = new
    for rel, old in recorded.items():
        dst = target / rel
        if rel in current or not dst.exists():
            continue
        if digest(dst) == old:
            report.append(f"  removed {rel} (dropped from Wright)")
            if not dry_run:
                dst.unlink()
        else:
            report.append(f"  kept {rel} (dropped from Wright, but edited locally)")
            files[rel] = old
    if not dry_run:
        write_core_lock(target, files)
    report.append(f"core: {'checked' if dry_run else 'updated'} {len(current)} files"
                  f" (commit the changes with {CORE_LOCK})")
    return report


def verify(target: Path) -> int:
    """Smoke-test an installed harness. Reports each check; writes nothing into the target.
    Exit 0 all passed, 1 any failed, 77 none failed but a tool is missing (blocked)."""
    if not (target / "scripts/harness/check.py").is_file():
        print("error: install the harness first (python3 install.py <target>)", file=sys.stderr)
        return 2

    def find(tool: str) -> str | None:
        local = target / ".venv/bin" / tool
        return str(local) if local.exists() else shutil.which(tool)

    results = []
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "pyrightconfig.json"  # -p: the project's own pyright settings are not used
        # The harness scripts import each other (and the hook imports them) by bare name.
        config.write_text(json.dumps({"typeCheckingMode": "basic", "extraPaths": [str(target / "scripts/harness")]}),
                          encoding="utf-8")
        checks = [
            ("harness check", sys.executable, ["scripts/harness/check.py", "--template"]),
            ("ruff", find("ruff"), ["check", "--isolated", "--no-cache", "--select", RUFF_RULES,
                                    "scripts/harness", ".agents/hooks"]),
            ("pyright", find("pyright"), ["-p", str(config), "scripts/harness", ".agents/hooks"]),
        ]
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        for name, exe, argv in checks:
            if not exe:
                results.append("blocked")
                print(f"{name}: blocked ({name} is not installed; looked in .venv/bin and PATH)")
                continue
            res = subprocess.run([exe, *argv], cwd=target, env=env, capture_output=True, text=True)
            results.append("failed" if res.returncode else "passed")
            print(f"{name}: {results[-1]}")
            if res.returncode:
                print((res.stdout + res.stderr).rstrip())
    return 1 if "failed" in results else 77 if "blocked" in results else 0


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
