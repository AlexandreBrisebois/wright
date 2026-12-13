"""Test fixtures: a throwaway git repo with Wright installed."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

WRIGHT = Path(__file__).resolve().parents[1]
TEMPLATE = WRIGHT / "template"
HOLE = re.compile(r"\{\{[A-Z0-9_]+\}\}")
# GIT_CONFIG_GLOBAL: fixtures must not inherit the developer's git config. With commit.gpgsign on,
# every fixture commit is signed with their key, at about a second each.
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_CONFIG_GLOBAL": os.devnull, "WRIGHT_NO_PROBE": "1"}


def run(*cmd: str, cwd: Path, stdin: str | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    base = {k: v for k, v in os.environ.items() if k not in ("WRIGHT_WORKER", "CLAUDE_PROJECT_DIR")}
    full_env = {**base, **GIT_ENV, **(env or {})}
    return subprocess.run(cmd, cwd=cwd, input=stdin, capture_output=True, text=True, env=full_env)


class Project:
    """A git repo with Wright installed and placeholders filled."""

    def __init__(self, packs: tuple[str, ...] | list[str] = ()) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "proj"
        self.root.mkdir()
        run("git", "init", "-q", "-b", "main", cwd=self.root)
        res = run(sys.executable, str(WRIGHT / "install.py"), str(self.root), "--name", "Demo",
                  *[a for p in packs for a in ("--pack", p)], cwd=WRIGHT)
        assert res.returncode == 0, res.stdout + res.stderr
        for f in self.root.rglob("*"):
            if f.is_file() and not f.is_symlink() and not {".git", "__pycache__"} & set(f.parts):
                text = f.read_text(encoding="utf-8")
                if HOLE.search(text):
                    f.write_text(HOLE.sub("filled", text), encoding="utf-8")
        (self.root / ".agents/features/app.json").unlink(missing_ok=True)
        run(sys.executable, "scripts/harness/feature_map.py", cwd=self.root)
        self.commit("install wright")

    def close(self) -> None:
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def commit(self, msg: str) -> None:
        run("git", "add", "-A", cwd=self.root)
        run("git", "commit", "-qm", msg, cwd=self.root)

    def script(self, name: str, *args: str, env: dict | None = None, stdin: str | None = None) -> subprocess.CompletedProcess:
        return run(sys.executable, str(self.root / name), *args, cwd=self.root, env=env, stdin=stdin)

    def json(self, name: str, *args: str) -> dict:
        res = self.script(name, *args)
        assert res.returncode in (0, 1), res.stderr
        return json.loads(res.stdout)
