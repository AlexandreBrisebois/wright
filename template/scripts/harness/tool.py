#!/usr/bin/env python3
"""Run a project tool, or report it as blocked (exit 127) when it isn't installed.

  tool.py eslint {paths}                 node_modules/.bin/eslint (nearest), else PATH
  tool.py --in web vitest related --run  run inside a subfolder (monorepos)
  tool.py dotnet stryker --since:main    a dotnet tool: needs `dotnet` and the tool

Check commands in feature manifests go through this, so a missing tool is
reported as `blocked` ("not installed") instead of `failed`, and an agent never
mistakes a missing linter for broken code. Paths after `--in DIR` that start
with DIR/ are made relative to it.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def find(name: str, start: Path) -> str | None:
    for folder in [start, *start.parents]:
        cand = folder / "node_modules/.bin" / name
        if cand.exists():
            return str(cand)
        if folder == ROOT:
            break
    for folder in (start / ".venv/bin", ROOT / ".venv/bin"):
        if (folder / name).exists():
            return str(folder / name)
    return shutil.which(name)


def dotnet_tool_present(tool: str, cwd: Path) -> bool:
    for folder in [cwd, *cwd.parents]:
        manifest = folder / ".config/dotnet-tools.json"
        if manifest.is_file() and f'"dotnet-{tool}"' in manifest.read_text(encoding="utf-8"):
            return True
    out = subprocess.run(["dotnet", "tool", "list", "--global"], capture_output=True, text=True).stdout
    return f"dotnet-{tool}" in out


def main(argv: list[str]) -> int:
    cwd = ROOT
    if argv[:1] == ["--in"]:
        cwd, argv = ROOT / argv[1], argv[2:]
        rel = os.path.relpath(cwd, ROOT).replace(os.sep, "/") + "/"
        argv = [a[len(rel):] if a.startswith(rel) else a for a in argv]
    if not argv:
        print(__doc__)
        return 2
    exe = find(argv[0], cwd)
    if not exe:
        print(f"blocked: {argv[0]} is not installed (looked in node_modules/.bin, .venv/bin and PATH)", file=sys.stderr)
        return 127
    if argv[0] == "dotnet" and len(argv) > 1 and not argv[1].startswith("-") and argv[1] not in (
            "build", "test", "run", "restore", "format", "publish", "pack", "clean", "tool", "new", "add", "list"):
        if not dotnet_tool_present(argv[1], cwd):
            print(f"blocked: dotnet tool '{argv[1]}' is not installed (dotnet tool install dotnet-{argv[1]})",
                  file=sys.stderr)
            return 127
    return subprocess.run([exe, *argv[1:]], cwd=cwd).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
