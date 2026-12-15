"""Wright packs: portable, versioned skills and checks for a stack or a discipline.

A pack lives in packs/<name>/:

  pack.json               {"name", "version", "summary", "requires": [...], "baseline": bool,
                           "detect": {"files": [globs], "dependencies": [npm/pip/nuget names],
                                      "content": {filename glob: lowercase text it must mention}},
                           "targets": "which versions the advice was written against"}
  skills/<skill>/...      -> .agents/skills/<skill>/          owned
  files/<path>            -> <path>                            owned (scripts, workflows)
  config/<path>           -> .agents/packs/<name>/<path>       owned (recommended tool settings to merge)
  protected-paths         -> .agents/protected-paths.d/<name>  owned
  ratchets/<id>.json      -> .agents/ratchets/<id>.json        seed (the baseline is project state)
  features/<id>.json      -> .agents/features/<id>.json        seed (projects tune the commands)
  mutation.json           -> .agents/mutation.d/<name>.json    seed
  seed/<path>             -> <path>                            seed (starter content the project edits)
  samples/{good,bad}/...  not installed: Wright's tests check every ratchet fires on bad, not on good
  evals.md                not installed: routing cases for maintainers

Owned files are updated by --update-packs unless the project edited them (the
lock records each owned file's hash; an edited file is skipped and reported).
Seed files are written once and then belong to the project. Packs only add
files: every shared list (checks, mutation tools, protected paths) is a folder
of fragments, so installing a pack never edits a hub.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

PACKS = Path(__file__).resolve().parent / "packs"
LOCK = ".agents/packs.lock.json"


class PackError(Exception):
    pass


def available() -> dict[str, dict]:
    out = {}
    for d in sorted(PACKS.iterdir()) if PACKS.is_dir() else []:
        meta = d / "pack.json"
        if meta.is_file():
            data = json.loads(meta.read_text(encoding="utf-8"))
            out[data["name"]] = {**data, "dir": d}
    return out


def resolve(names: list[str]) -> list[str]:
    """Names plus everything they require, dependencies first."""
    packs, order, seen = available(), [], set()

    def visit(n: str, chain: tuple[str, ...]) -> None:
        if n in chain:
            raise PackError(f"pack dependency cycle: {' -> '.join(chain + (n,))}")
        if n in seen:
            return
        if n not in packs:
            raise PackError(f"unknown pack '{n}' (available: {', '.join(packs)})")
        for r in packs[n].get("requires", []):
            visit(r, chain + (n,))
        seen.add(n)
        order.append(n)

    for n in names:
        visit(n, ())
    return order


def plan_files(name: str) -> list[tuple[Path, str, str]]:
    """(source, destination relative to the project, 'owned' | 'seed') for one pack."""
    d = available()[name]["dir"]
    out: list[tuple[Path, str, str]] = []

    def tree(sub: str, dest: str, mode: str) -> None:
        base = d / sub
        for src in sorted(base.rglob("*")) if base.is_dir() else []:
            if src.is_file() and "__pycache__" not in src.parts:
                out.append((src, f"{dest}{src.relative_to(base).as_posix()}", mode))

    tree("skills", ".agents/skills/", "owned")
    tree("files", "", "owned")
    tree("config", f".agents/packs/{name}/", "owned")
    tree("ratchets", ".agents/ratchets/", "seed")
    tree("features", ".agents/features/", "seed")
    tree("seed", "", "seed")
    if (d / "protected-paths").is_file():
        out.append((d / "protected-paths", f".agents/protected-paths.d/{name}", "owned"))
    if (d / "mutation.json").is_file():
        out.append((d / "mutation.json", f".agents/mutation.d/{name}.json", "seed"))
    return out


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def remove_file(target: Path, path: Path) -> None:
    """Delete a pack's file and any folder that leaves empty: check.py rejects a skill folder without SKILL.md."""
    path.unlink()
    for folder in path.parents:
        if folder == target or any(folder.iterdir()):
            break
        folder.rmdir()


def read_lock(target: Path) -> dict:
    p = target / LOCK
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {"packs": {}}


def write_lock(target: Path, lock: dict) -> None:
    p = target / LOCK
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    shutil.copymode(src, dst)


def name_project(path: Path, name: str) -> None:
    """Fill the project's name into a starter file. Owned files stay byte-identical to the pack."""
    marker = b"{{PROJECT_NAME}}"
    data = path.read_bytes()
    if marker in data:
        path.write_bytes(data.replace(marker, name.encode("utf-8")))


def install(target: Path, names: list[str], dry_run: bool = False, project: str | None = None) -> list[str]:
    """Install packs (and what they require). Never overwrites a file the pack doesn't own."""
    lock, report = read_lock(target), []
    owners = {rel: n for n, info in lock["packs"].items() for rel in [*info.get("owned", {}), *info.get("seed", [])]}
    for name in resolve(names):
        meta = available()[name]
        if name in lock["packs"]:
            report.append(f"{name}: already installed ({lock['packs'][name]['version']}); use --update-packs")
            continue
        entry = {"version": meta["version"], "owned": {}, "seed": []}
        for src, rel, mode in plan_files(name):
            dst = target / rel
            if dst.exists():
                why = f"belongs to pack {owners[rel]}" if rel in owners else "already exists"
                report.append(f"  {name}: skipped {rel} ({why})")
                continue
            if not dry_run:
                copy(src, dst)
                if mode == "seed":
                    name_project(dst, project or target.name)
            if mode == "owned":
                entry["owned"][rel] = digest(src)
            else:
                entry["seed"].append(rel)
        lock["packs"][name] = entry
        if name == "python" and ".agents/features/python.json" in entry["seed"] and not dry_run:
            report += fit_python(target)
        n = len(entry["owned"]) + len(entry["seed"])
        report.append(f"{name} {meta['version']}: {'would install' if dry_run else 'installed'} {n} files")
    if not dry_run:
        write_lock(target, lock)
    return report


def read_if(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def fit_python(target: Path) -> list[str]:
    """Fit the seeded Python checks to the tools the project already uses, so a fresh
    install does not fail or block on untouched code."""
    manifest = target / ".agents/features/python.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    checks, report = data["checks"], []
    pyproject, mypy_ini = read_if(target / "pyproject.toml"), read_if(target / "mypy.ini")

    section = re.search(r"^\[tool\.mypy\]$(.*?)(?=^\[|\Z)", pyproject, re.M | re.S)
    mypy = mypy_ini or (section and section.group(1))
    if mypy and "[tool.pyright" not in pyproject and not (target / "pyrightconfig.json").is_file():
        scoped = re.search(r"^\s*(files|packages|modules)\s*=", mypy, re.M)
        checks["py-types"]["run"] = "python3 scripts/harness/tool.py mypy" + ("" if scoped else " {paths}")
        report.append("  python: py-types runs mypy, which this project configures")

    gates = [target / f for f in (".pre-commit-config.yaml", "Taskfile.yml", "Makefile", "tox.ini", "noxfile.py")]
    gates += sorted((target / ".github/workflows").glob("*.y*ml"))
    formats = "[tool.ruff.format" in pyproject or any(
        re.search(r"ruff[ -]format", read_if(p)) for p in gates)
    has_code = any(f.endswith(".py") and not f.startswith((".agents/", "scripts/harness/", "scripts/design/"))
                   for f in project_files(target))
    if has_code and not formats:
        del checks["py-format"]
        report.append("  python: py-format left out; this code is not formatted with ruff."
                      " To adopt it, format once and add the check to .agents/features/python.json")
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return report


def update(target: Path, force: bool = False, dry_run: bool = False) -> list[str]:
    """Bring installed packs to Wright's current version, skipping files the project edited."""
    lock, report = read_lock(target), []
    packs = available()
    for name, info in sorted(lock["packs"].items()):
        if name not in packs:
            report.append(f"{name}: no longer in Wright; left as is")
            continue
        new_owned, kept_seed = {}, list(info.get("seed", []))
        planned = plan_files(name)
        planned_rels = {rel for _, rel, _ in planned}
        for src, rel, mode in planned:
            dst = target / rel
            if mode == "seed":
                if rel not in kept_seed and not dst.exists():
                    if not dry_run:
                        copy(src, dst)
                        name_project(dst, target.name)
                    kept_seed.append(rel)
                    report.append(f"  {name}: added {rel}")
                continue
            old = info.get("owned", {}).get(rel)
            if dst.exists() and old and digest(dst) != old and not force:
                report.append(f"  {name}: kept {rel} (edited locally; compare with packs/{name})")
                new_owned[rel] = old
                continue
            if dst.exists() and not old and not force:
                report.append(f"  {name}: skipped {rel} (exists and isn't the pack's)")
                continue
            existed = dst.exists()
            if not existed or digest(dst) != digest(src):
                if not dry_run:
                    copy(src, dst)
                report.append(f"  {name}: {'updated' if existed else 'added'} {rel}")
            new_owned[rel] = digest(src)
        for rel, old in info.get("owned", {}).items():
            if rel not in planned_rels:
                dst = target / rel
                if dst.exists() and digest(dst) == old:
                    if not dry_run:
                        remove_file(target, dst)
                    report.append(f"  {name}: removed {rel} (dropped from the pack)")
                elif dst.exists():
                    report.append(f"  {name}: kept {rel} (dropped from the pack, but edited locally)")
        if not dry_run:
            lock["packs"][name] = {"version": packs[name]["version"], "owned": new_owned, "seed": kept_seed}
        report.append(f"{name}: {info['version']} -> {packs[name]['version']}")
    if not dry_run:
        write_lock(target, lock)
    return report


def remove(target: Path, name: str) -> list[str]:
    lock = read_lock(target)
    if name not in lock["packs"]:
        raise PackError(f"pack '{name}' is not installed")
    users = [n for n in lock["packs"] if n != name and name in available().get(n, {}).get("requires", [])]
    if users:
        raise PackError(f"{', '.join(users)} require {name}; remove them first")
    report = []
    for rel, old in lock["packs"][name].get("owned", {}).items():
        dst = target / rel
        if dst.exists() and digest(dst) == old:
            remove_file(target, dst)
        elif dst.exists():
            report.append(f"  kept {rel} (edited locally)")
    for rel in lock["packs"][name].get("seed", []):
        report.append(f"  kept {rel} (seed files belong to the project; delete them yourself if unused)")
    del lock["packs"][name]
    write_lock(target, lock)
    report.append(f"removed {name}")
    return report


SKIP = {".git", "node_modules", ".venv", "venv", "bin", "obj", "dist", "build", ".next", "target", "vendor"}


def git_files(target: Path) -> list[str] | None:
    """Tracked and untracked files git does not ignore; None outside a repository."""
    try:
        res = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=target, capture_output=True,
                             text=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return [f for f in res.stdout.split("\0") if f and (target / f).is_file()]


def project_files(target: Path, limit: int = 20000) -> list[str]:
    listed = git_files(target)
    if listed is not None:
        return [f for f in listed if not SKIP & set(f.split("/")[:-1]) and not f.startswith(".wright")][:limit]
    out = []
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = [d for d in dirnames if d not in SKIP and not d.startswith(".wright")]
        for f in filenames:
            out.append(os.path.relpath(os.path.join(dirpath, f), target).replace(os.sep, "/"))
            if len(out) >= limit:
                return out
    return out


def glob_match(path: str, glob: str) -> bool:
    """Repo glob: `**/` spans any number of folders, `*` stays within one."""
    regex = "".join({"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
                    for part in re.split(r"(\*\*/|\*\*|\*|\?)", glob))
    return bool(re.fullmatch(regex, path))


def dependencies(target: Path, files: list[str]) -> set[str]:
    deps: set[str] = set()
    for rel in files:
        name = rel.rsplit("/", 1)[-1]
        p = target / rel
        try:
            if name == "package.json":
                data = json.loads(p.read_text(encoding="utf-8"))
                for key in ("dependencies", "devDependencies", "peerDependencies"):
                    deps.update((data.get(key) or {}).keys())
            elif name == "pyproject.toml" or name.startswith("requirements") and name.endswith(".txt"):
                deps.update(m.lower() for m in re.findall(r"^\s*[\"']?([A-Za-z0-9_.\-]+)", p.read_text(encoding="utf-8"), re.M))
            elif name.endswith(".csproj") or name == "Directory.Packages.props":
                deps.update(re.findall(r'Include="([^"]+)"', p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return deps


def detect(target: Path) -> list[tuple[str, str]]:
    """(pack, reason) for each pack whose signals appear in the project."""
    files = project_files(target)
    deps = dependencies(target, files)
    found = []
    for name, meta in available().items():
        rules = meta.get("detect", {})
        hit = next((g for g in rules.get("files", []) for f in files
                    if fnmatch.fnmatch(f, g) or fnmatch.fnmatch(f.rsplit("/", 1)[-1], g)), None)
        dep = next((d for d in rules.get("dependencies", []) if d in deps or d.lower() in deps), None)
        mention = next((f for g, needle in rules.get("content", {}).items() for f in files
                        if fnmatch.fnmatch(f.rsplit("/", 1)[-1], g) and needle in read_if(target / f).lower()), None)
        if hit or dep or mention:
            found.append((name, f"file {hit}" if hit else f"dependency {dep}" if dep else f"mentioned in {mention}"))
    return found
