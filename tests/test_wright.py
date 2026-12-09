"""End-to-end tests: install the template, fill it, and exercise check.py and guard.py."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import GIT_ENV

WRIGHT = Path(__file__).resolve().parents[1]
TEMPLATE = WRIGHT / "template"
HOLE = re.compile(r"\{\{[A-Z0-9_]+\}\}")


def run(*cmd: str, cwd: Path, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, input=stdin, capture_output=True, text=True, env={**os.environ, **GIT_ENV})


class InstalledProject(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "demo"
        self.root.mkdir()
        run("git", "init", "-q", cwd=self.root)
        res = run(sys.executable, str(WRIGHT / "install.py"), str(self.root), "--name", "Demo", cwd=WRIGHT)
        self.assertEqual(res.returncode, 0, res.stderr)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def fill(self) -> None:
        for f in self.root.rglob("*"):
            if f.is_file() and not f.is_symlink() and not {".git", "__pycache__"} & set(f.parts):
                text = f.read_text(encoding="utf-8")
                if HOLE.search(text):
                    f.write_text(HOLE.sub("filled", text), encoding="utf-8")

    def check(self, *extra: str) -> subprocess.CompletedProcess:
        return run(sys.executable, "scripts/harness/check.py", *extra, cwd=self.root)

    def test_fresh_install_lists_placeholders_then_passes_when_filled(self):
        res = self.check()
        self.assertEqual(res.returncode, 77)  # blocked: setup incomplete, not failed
        self.assertIn("setup incomplete", res.stderr)
        self.assertIn("[holes]", self.check("--setup").stderr)
        self.assertNotIn("{{PROJECT_NAME}}", (self.root / "AGENTS.md").read_text())
        self.fill()
        res = self.check()
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_skills_symlink_points_at_shared_skills(self):
        link = self.root / ".claude/skills"
        self.assertTrue(link.is_symlink())
        self.assertTrue((link / "review-defects/SKILL.md").is_file())

    def test_broken_link_and_anchor_fail(self):
        self.fill()
        core = self.root / ".agents/core/engineering.md"
        core.write_text(core.read_text() + "\nSee [gone](nope.md) and [x](verification.md#no-such-heading).\n")
        res = self.check()
        self.assertEqual(res.returncode, 1)
        self.assertIn("broken link -> nope.md", res.stderr)
        self.assertIn("missing anchor -> verification.md#no-such-heading", res.stderr)

    def test_new_skill_requires_index_regeneration(self):
        self.fill()
        skill = self.root / ".agents/skills/new-thing"
        skill.mkdir()
        (skill / "SKILL.md").write_text("---\nname: new-thing\ndescription: Use when testing.\n---\n# x\n")
        self.assertIn("skills index is stale", self.check().stderr)
        self.assertEqual(self.check("--write-index").returncode, 0)
        self.assertEqual(self.check().returncode, 0)

    def test_skill_name_must_match_folder(self):
        self.fill()
        skill = self.root / ".agents/skills/odd"
        skill.mkdir()
        (skill / "SKILL.md").write_text("---\nname: other\ndescription: d\n---\n")
        self.assertIn("must equal folder", self.check("--write-index").stderr)

    def test_policy_in_a_shim_fails(self):
        self.fill()
        shim = self.root / "CLAUDE.md"
        shim.write_text(shim.read_text() + "".join(f"Rule {i}: do things.\n" for i in range(20)))
        self.assertIn("[shims]", self.check().stderr)

    def test_budget_overflow_fails(self):
        self.fill()
        rules = self.root / ".agents/core/working-rules.md"
        rules.write_text(rules.read_text() + "- filler\n" * 200)
        self.assertIn("[budget]", self.check().stderr)

    def test_debug_probe_in_diff_fails(self):
        self.fill()
        run("git", "add", "-A", cwd=self.root)
        run("git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init", cwd=self.root)
        self.assertEqual(self.check("--diff").returncode, 0)
        (self.root / "app.py").write_text("print('[DEBUG-a1b2] here')\n")
        res = self.check("--diff")
        self.assertEqual(res.returncode, 1)
        self.assertIn("app.py", res.stderr)

    def test_install_does_not_overwrite_existing_files(self):
        other = Path(self.tmp.name) / "existing"
        other.mkdir()
        (other / "CLAUDE.md").write_text("mine\n")
        res = run(sys.executable, str(WRIGHT / "install.py"), str(other), cwd=WRIGHT)
        self.assertIn("skipped CLAUDE.md", res.stdout)
        self.assertEqual((other / "CLAUDE.md").read_text(), "mine\n")


class Guard(unittest.TestCase):
    def decide(self, root: Path, file_path: str) -> dict | None:
        event = json.dumps({"tool_name": "Edit", "cwd": str(root), "tool_input": {"file_path": file_path}})
        res = subprocess.run([sys.executable, str(root / ".agents/hooks/guard.py")], input=event,
                             capture_output=True, text=True, env={"CLAUDE_PROJECT_DIR": str(root)})
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)["hookSpecificOutput"] if res.stdout.strip() else None

    def test_protected_paths_ask_or_deny_and_others_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(sys.executable, str(WRIGHT / "install.py"), str(root), cwd=WRIGHT)
            (root / ".agents/protected-paths").write_text(
                "ask .agents/hooks/** guard\n"
                "deny src/generated/** regenerate with make gen\n")
            self.assertEqual(self.decide(root, str(root / ".agents/hooks/guard.py"))["permissionDecision"], "ask")
            hit = self.decide(root, "src/generated/client.ts")
            self.assertEqual(hit["permissionDecision"], "deny")
            self.assertIn("make gen", hit["permissionDecisionReason"])
            self.assertIsNone(self.decide(root, "src/app.ts"))
            self.assertIsNone(self.decide(root, "/elsewhere/outside.txt"))

    def test_garbage_input_fails_open(self):
        res = subprocess.run([sys.executable, str(TEMPLATE / ".agents/hooks/guard.py")], input="not json",
                             capture_output=True, text=True)
        self.assertEqual((res.returncode, res.stdout), (0, ""))


class Template(unittest.TestCase):
    def test_template_passes_in_template_mode(self):
        res = run(sys.executable, "scripts/harness/check.py", "--template", cwd=TEMPLATE)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
