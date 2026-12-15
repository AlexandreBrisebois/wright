#!/usr/bin/env python3
"""Install the Wright agent harness into a project, and manage its packs.

    python3 install.py /path/to/project [--name "Project Name"] [--pack NAME ...] [--force] [--dry-run]
    python3 install.py /path/to/project --detect           which packs fit this project
    python3 install.py /path/to/project --add-pack NAME     add a pack to an installed harness
    python3 install.py /path/to/project --update-packs      update installed packs (local edits are kept)
    python3 install.py /path/to/project --update-core       update harness scripts and hooks, add new ratchets and skills
                                                            (local edits are kept)
    python3 install.py /path/to/project --update            --update-core and --update-packs
    python3 install.py /path/to/project --remove-pack NAME
    python3 install.py /path/to/project --verify            smoke-test the installed harness
    python3 install.py --list-packs

Installed as a package, `wright` replaces `python3 install.py`.

--purpose, --users and --contracts fill the three things only a person knows; the commands are
derived from the project. New check commands are tried once (skip with --no-probe).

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

import fit as fitting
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
# Files added since the first release. --update-core delivers each one once (deleting it
# sticks), after the script it needs, if any, is current.
ADDED = {
    ".agents/ratchets/code-comments.json": "scripts/harness/ratchet.py",
    ".agents/ratchets/skipped-tests.json": None,
    ".agents/skills/tech-debt/SKILL.md": None,
}
# Core files as released before installs recorded hashes: untouched copies are safe to replace.
PRIOR_CORE = {
    "scripts/harness/mutate.py": (
        "0f77282c1b8e5bdd8458ea57716694c57948462666058228bdfcbf10433433dd",
        "4ddff860e743616f7d634faef6ad6f6e2c2ec3a04545899207bee5f1d676637b",
    ),
    "scripts/harness/ratchet.py": (
        "554f7224691db6214601db2a64583c4cbf87de4ccf62ca40e858ae79571e1b00",
        "8bcecb3413775b79be006739fce42e009a6e7c88d3dac54cd0e8c267a80fc904",
    ),
    "scripts/harness/verify.py": (
        "a62b118131b1f801cf3cb34786c212455017a1e4ad0448e5efb444279423a79a",
    ),
}
APP_BASELINE = ".agents/features/app.json"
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
    ap.add_argument("--purpose", help="one line: what the project is for")
    ap.add_argument("--users", help="who uses it, and under what conditions")
    ap.add_argument("--contracts", help="where the approved specs or contracts live")
    ap.add_argument("--no-probe", action="store_true", help="do not run the new checks against the project")
    ap.add_argument("--pack", action="append", default=[], help="install a pack with the harness ('auto' = detected)")
    ap.add_argument("--add-pack", action="append", default=[])
    ap.add_argument("--update-packs", action="store_true")
    ap.add_argument("--update-core", action="store_true", help="update the harness scripts and hooks, and add new core files")
    ap.add_argument("--update", action="store_true", help="--update-core and --update-packs")
    ap.add_argument("--remove-pack")
    ap.add_argument("--detect", action="store_true")
    ap.add_argument("--verify", action="store_true", help="run harness check, ruff and pyright on an installed target")
    ap.add_argument("--list-packs", action="store_true")
    args = ap.parse_args(argv)
    args.probe = not (args.no_probe or os.environ.get("WRIGHT_NO_PROBE"))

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
            overlap = drop_app_baseline(target, names, args.dry_run) if names else []
            before = set(packlib.read_lock(target)["packs"])
            lines = (update_core(target, args.force, args.dry_run) if args.update_core else []) + \
                (packlib.install(target, names, args.dry_run, args.name) if names else []) + \
                (packlib.update(target, args.force, args.dry_run) if args.update_packs else []) + \
                (packlib.remove(target, args.remove_pack) if args.remove_pack else []) + overlap
            print("\n".join(lines), flush=True)
            if not args.dry_run:
                fit_new(target, before, args.probe)
                if args.probe and args.update_packs:
                    for pack in sorted(before):
                        print("".join(f"{line}\n" for line in fitting.prune_mutation(target, pack)), end="")
                warn_uncovered(target)
                refresh(target)
            return 0
    except packlib.PackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    name = args.name or target.name
    written, skipped = [], []
    try:
        names = expand(target, args.pack)
        covered = baseline_packs(target, names)
        missing = fitting.uncovered(target, covered) if covered else []
    except packlib.PackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    sources = {src.relative_to(TEMPLATE) for src in TEMPLATE.rglob("*")} | {Path(link) for link in LINKS}
    for rel in sorted(sources):
        src, link = TEMPLATE / rel, LINKS.get(rel.as_posix())
        if "__pycache__" in rel.parts or not link and src.is_dir():
            continue
        if any(p.is_symlink() for p in list(src.parents)[: len(rel.parts) - 1]):
            continue  # files reached through a symlinked folder (.claude/skills/*)
        dst = target / rel
        if covered and not missing and rel.as_posix() == APP_BASELINE:
            continue
        needs = ADDED.get(rel.as_posix())
        if needs and not args.force and (target / needs).is_file() and digest(target / needs) != digest(TEMPLATE / needs):
            print(f"  not written {rel.as_posix()}: it needs the current {needs}; run with --update first")
            continue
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
        record_core(target, [rel for rel in written if rel.startswith(CORE_PATHS) or rel in ADDED])
    print(f"{'would write' if args.dry_run else 'wrote'} {len(written)} files into {target}")
    for rel in skipped:
        print(f"  skipped {rel}: {MERGE_HINTS.get(rel, 'already exists').format(src=TEMPLATE / rel)}")
    if skipped:
        print(f"  to compare a skipped file with Wright's copy: diff <file> {TEMPLATE}/<file>")
    sys.stdout.flush()
    if covered and missing:
        print(f"  kept {APP_BASELINE} for {', '.join(missing)}: no pack checks it; fill in its commands")
    elif covered:
        print(f"  not written {APP_BASELINE}: the {', '.join(covered)} pack supplies the baseline checks"
              " (add a manifest for any other language)")
        if not args.dry_run:
            print("\n".join(drop_app_baseline(target, names, False)), end="")
    sys.stdout.flush()
    if args.dry_run:
        return 0

    if missing:
        app = target / APP_BASELINE
        if app.is_file():
            globs = ", ".join(f'"**/*{suffix}"' for suffix in missing)
            app.write_text(app.read_text(encoding="utf-8").replace('"{{SOURCE_GLOB}}"', globs), encoding="utf-8")
    try:
        before = set(packlib.read_lock(target)["packs"])
        if names:
            print("\n".join(packlib.install(target, names, project=name)), flush=True)
            subprocess.run([sys.executable, str(target / "scripts/harness/check.py"), "--root", str(target),
                            "--write-index", "--only", "skills"], capture_output=True)
            subprocess.run([sys.executable, str(target / "scripts/harness/feature_map.py"), "--root", str(target)],
                           capture_output=True)
    except packlib.PackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    fit_new(target, before, args.probe)
    fitting.fit_openspec(target)
    if args.probe and ".agents/mutation.json" in written:
        fitting.fit_python_runner(target)
    subprocess.run([sys.executable, str(target / "scripts/harness/feature_map.py"), "--root", str(target)],
                   capture_output=True)
    if "AGENTS.md" in written:
        agents = target / "AGENTS.md"
        text = agents.read_text(encoding="utf-8")
        for key, value in fitting.answers(target, args.purpose, args.users, args.contracts).items():
            text = text.replace("{{%s}}" % key, value)
        agents.write_text(text, encoding="utf-8")
    print("\nratchets: freezing existing debt as the baseline", flush=True)
    subprocess.run([sys.executable, str(target / "scripts/harness/ratchet.py"), "--root", str(target), "--init"])
    print("\nsetup checklist (fill or delete each placeholder; start with the north star in AGENTS.md):", flush=True)
    subprocess.run([sys.executable, str(target / "scripts/harness/check.py"), "--root", str(target), "--setup"])
    print("\nnext: fill any placeholder listed above (--purpose, --users and --contracts do it at install),"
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


def baseline_packs(target: Path, names: list[str]) -> list[str]:
    """Installed or requested packs that bring their own lint and test checks."""
    wanted = [*packlib.resolve(names), *packlib.read_lock(target)["packs"]]
    meta = packlib.available()
    return sorted({n for n in wanted if meta.get(n, {}).get("baseline")})


def fit_new(target: Path, before: set[str], run_checks: bool) -> None:
    """Fit the manifests of packs installed by this run to the project's own commands."""
    lock = packlib.read_lock(target)["packs"]
    new = sorted(set(lock) - before)
    seeded = {n: f".agents/features/{n}.json" for n in new if f".agents/features/{n}.json" in lock[n]["seed"]}
    report = fitting.fit(target, seeded, run_checks)
    if run_checks:
        for name in new:
            report += fitting.prune_mutation(target, name)
    if report:
        print("\n".join(["checks, tried on this project:" if run_checks else "checks:", *report]), flush=True)


def warn_uncovered(target: Path) -> None:
    """Say which languages have neither a pack nor a manifest of their own."""
    packs = list(packlib.read_lock(target)["packs"])
    globs = []
    for path in (target / ".agents/features").glob("*.json"):
        if path.name != "harness.json":
            data = json.loads(path.read_text(encoding="utf-8"))
            globs += data.get("paths", [])
    files = fitting.source_files(target)
    missing = [s for s in fitting.uncovered(target, packs)
               if not any(f.endswith(s) and any(packlib.glob_match(f, g) for g in globs) for f in files)]
    if missing:
        print(f"  warning: no check covers {', '.join(missing)} files; add a pack (--add-pack) or a manifest")


def drop_app_baseline(target: Path, names: list[str], dry_run: bool) -> list[str]:
    """A language pack and app.json would run the same checks twice: remove app.json if
    nobody filled it in, otherwise say so."""
    app, covered = target / APP_BASELINE, baseline_packs(target, names)
    if not covered or not app.is_file() or fitting.uncovered(target, covered):
        return []
    if digest(app) == digest(TEMPLATE / APP_BASELINE):
        if not dry_run:
            app.unlink()
        return [f"  removed {APP_BASELINE} (unfilled; the {', '.join(covered)} pack supplies these checks)"]
    return [f"  note: {APP_BASELINE} and the {', '.join(covered)} pack may run lint and tests twice;"
            f" compare them and keep one (verify.py --plan shows the commands)"]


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
    """Bring scripts/harness and .agents/hooks to this Wright's version, and add the files in
    ADDED. A file the project edited, or one that matches no known release, is kept unless --force."""
    recorded, report = read_core_lock(target), []
    files, current = {}, set(core_files())
    for rel in sorted(current):
        src, dst = TEMPLATE / rel, target / rel
        new = digest(src)
        old = recorded.get(rel)
        if old is None and dst.exists() and digest(dst) in PRIOR_CORE.get(rel, ()):
            old = digest(dst)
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
    for rel, needs in ADDED.items():
        src, dst = TEMPLATE / rel, target / rel
        if rel in recorded:
            files[rel] = recorded[rel]
        elif not dst.exists():
            if needs and files.get(needs) != digest(TEMPLATE / needs):
                report.append(f"  held back {rel} (needs the current {needs})")
                continue
            report.append(f"  added {rel}")
            files[rel] = digest(src)
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
    for rel, old in recorded.items():
        dst = target / rel
        if rel in current or rel in ADDED or not dst.exists():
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
        has_python = any(f.endswith(".py") for f in fitting.source_files(target))
        for name, exe, argv in checks:
            if not exe and not has_python:
                print(f"{name}: not-applicable (no Python in this project; it only lints Wright's own scripts)")
                continue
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
