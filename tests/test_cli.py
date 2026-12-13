"""The packaged `wright` command and the post-install smoke test."""
from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TEMPLATE, WRIGHT, run

sys.path.insert(0, str(WRIGHT))
import install  # noqa: E402
import packs as packlib  # noqa: E402

PYPROJECT = (WRIGHT / "pyproject.toml").read_text(encoding="utf-8")


class Package(unittest.TestCase):
    def test_wright_list_packs_prints_the_pack_list(self):
        module, func = re.search(r'^wright = "(\w+):(\w+)"$', PYPROJECT, re.M).groups()
        # What the generated console script does, without needing a network install.
        res = run(sys.executable, "-c", f"import sys; from {module} import {func}; sys.exit({func}())",
                  "--list-packs", cwd=WRIGHT)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual([line.split()[0] for line in res.stdout.splitlines()], list(packlib.available()))

    def test_declared_links_match_the_template(self):
        found = {p.relative_to(TEMPLATE).as_posix(): str(p.readlink()) for p in TEMPLATE.rglob("*") if p.is_symlink()}
        self.assertEqual(found, install.LINKS)

    def test_repo_and_smoke_test_lint_the_same_rules(self):
        selected = re.search(r"^select = \[(.*)\]$", PYPROJECT, re.M).group(1)
        self.assertEqual(",".join(re.findall(r'"(\w+)"', selected)), install.RUFF_RULES)


class Verify(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def wright(self, *args: str):
        return run(sys.executable, str(WRIGHT / "install.py"), str(self.root), *args, cwd=WRIGHT)

    def test_verify_needs_an_installed_harness(self):
        res = self.wright("--verify")
        self.assertEqual(res.returncode, 2)
        self.assertIn("install the harness first", res.stderr)

    def test_verify_reports_each_check_separately(self):
        self.assertEqual(self.wright().returncode, 0)
        # Stand-ins in .venv/bin, so the test does not depend on ruff or pyright being installed.
        for tool, code in (("ruff", 0), ("pyright", 1)):
            exe = self.root / ".venv/bin" / tool
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_text(f"#!/bin/sh\necho {tool}-output\nexit {code}\n")
            exe.chmod(0o755)
        res = self.wright("--verify")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        for line in ("harness check: passed", "ruff: passed", "pyright: failed", "pyright-output"):
            self.assertIn(line, res.stdout)


class UpdateCore(unittest.TestCase):
    """A newer Wright is simulated by editing a copy of the template the installer reads from."""

    LEASE = "scripts/harness/lease.py"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.template = base / "template"
        shutil.copytree(TEMPLATE, self.template, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
        self.orig, install.TEMPLATE = install.TEMPLATE, self.template
        self.root = base / "proj"
        self.root.mkdir()
        run("git", "init", "-q", cwd=self.root)
        self.wright()

    def tearDown(self):
        install.TEMPLATE = self.orig
        self.tmp.cleanup()

    def wright(self, *args: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(install.main([str(self.root), *args]), 0)
        return out.getvalue()

    def upgrade_wright(self) -> None:
        (self.template / self.LEASE).write_text((self.template / self.LEASE).read_text() + "# newer\n")

    def test_core_files_carry_no_placeholders(self):
        for rel in install.core_files():
            self.assertNotIn("{{PROJECT_NAME}}", (TEMPLATE / rel).read_text(), rel)

    def test_install_records_core_files(self):
        recorded = json.loads((self.root / install.CORE_LOCK).read_text())["files"]
        self.assertEqual(sorted(recorded), sorted([*install.core_files(), *install.ADDED]))

    def test_untouched_file_is_updated_and_project_content_is_not(self):
        agents = (self.root / "AGENTS.md").read_text()
        self.upgrade_wright()
        out = self.wright("--update-core")
        self.assertIn(f"updated {self.LEASE}", out)
        self.assertTrue((self.root / self.LEASE).read_text().endswith("# newer\n"))
        self.assertEqual((self.root / "AGENTS.md").read_text(), agents)
        self.assertNotIn(self.LEASE, self.wright("--update-core"))  # now up to date

    def test_local_edit_is_kept_unless_forced(self):
        (self.root / self.LEASE).write_text("# my fix\n")
        self.upgrade_wright()
        self.assertIn(f"kept {self.LEASE} (edited locally)", self.wright("--update-core"))
        self.assertEqual((self.root / self.LEASE).read_text(), "# my fix\n")
        self.wright("--update-core", "--force")
        self.assertTrue((self.root / self.LEASE).read_text().endswith("# newer\n"))

    def test_dry_run_changes_nothing(self):
        self.upgrade_wright()
        before = (self.root / self.LEASE).read_text()
        self.assertIn(f"updated {self.LEASE}", self.wright("--update-core", "--dry-run"))
        self.assertEqual((self.root / self.LEASE).read_text(), before)

    def test_install_without_a_record_keeps_differing_files_and_adopts_identical_ones(self):
        (self.root / install.CORE_LOCK).unlink()
        (self.root / self.LEASE).write_text("# unknown origin\n")
        out = self.wright("--update-core")
        self.assertIn(f"kept {self.LEASE} (no record of what was installed)", out)
        self.assertEqual((self.root / self.LEASE).read_text(), "# unknown origin\n")
        self.assertIn("scripts/harness/check.py", json.loads((self.root / install.CORE_LOCK).read_text())["files"])


if __name__ == "__main__":
    unittest.main()
