"""Shared helpers for the harness scripts. Standard library only."""
from __future__ import annotations

import functools
import json
import re
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


@functools.lru_cache(maxsize=None)
def _glob_regex(glob: str) -> re.Pattern[str]:
    """Translate a repo glob: `**` spans folders, `*` and `?` stay within one."""
    out, i = [], 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def glob_match(path: str, glob: str) -> bool:
    return bool(_glob_regex(glob).match(path))


def any_match(path: str, globs: list[str] | tuple[str, ...]) -> bool:
    return any(glob_match(path, g) for g in globs)


def git(root: Path, *args: str, check: bool = True) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=check).stdout


def repo_files(root: Path) -> list[str]:
    """Tracked and untracked (not ignored) files, repo-relative."""
    try:
        out = git(root, "ls-files", "-co", "--exclude-standard", "-z")
        return sorted({p for p in out.split("\0") if p and (root / p).is_file()})
    except (subprocess.CalledProcessError, FileNotFoundError):
        skip = {".git", "node_modules", ".venv", "venv"}
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                      if p.is_file() and not skip & set(p.relative_to(root).parts))


def changed_paths(root: Path, base: str = "HEAD") -> list[str]:
    """Paths changed against base, including untracked and deleted files."""
    diff = git(root, "diff", "--name-only", base, "--").splitlines()
    untracked = git(root, "ls-files", "--others", "--exclude-standard").splitlines()
    return sorted({p for p in diff + untracked if p})


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def claims_for(globs: list[str], files: list[str]) -> list[str]:
    """Turn globs into lease claims: 'src/a/**' -> 'src/a/'; other globs -> matching files."""
    out: set[str] = set()
    for g in globs:
        head = g[:-3] if g.endswith("/**") else None
        if head and not any(c in head for c in "*?["):
            out.add(head.rstrip("/") + "/")
        else:
            out.update(f for f in files if glob_match(f, g))
    return sorted(out)


def revision(root: Path, ignore: tuple[str, ...] = ()) -> str:
    """A fingerprint of the checkout's exact state: HEAD, staged and unstaged
    changes, and untracked files. Any edit changes it, so a result recorded
    against one revision is visibly stale after the next edit."""
    import hashlib  # noqa: PLC0415
    h = hashlib.sha256()
    h.update(git(root, "rev-parse", "HEAD").encode())
    h.update(subprocess.run(["git", "diff", "HEAD", "--binary"], cwd=root, capture_output=True).stdout)
    for rel in sorted(git(root, "ls-files", "--others", "--exclude-standard").splitlines()):
        if not rel or rel in ignore:
            continue
        h.update(rel.encode())
        try:
            h.update((root / rel).read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:16]
