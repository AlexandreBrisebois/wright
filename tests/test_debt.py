"""Comment and skipped-test ratchets, failure output in records, and fitting a fresh install."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TEMPLATE, WRIGHT, Project, run

sys.path.insert(0, str(WRIGHT))
import install  # noqa: E402

RATCHET = "scripts/harness/ratchet.py"
VERIFY = "scripts/harness/verify.py"
APP = ".agents/features/app.json"
PYTHON = ".agents/features/python.json"


class DebtRatchets(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.close()

    def check(self, rel: str, text: str) -> str:
        self.p.write(rel, text)
        return self.p.script(RATCHET).stderr

    def test_new_comments_fail(self):
        for rel, text in (("src/a.py", "x = 1  # why\n"), ("src/b.ts", "// why\nexport const b = 1;\n"),
                          ("src/c.cs", "/// <summary>C</summary>\nclass C {}\n"),
                          ("src/d.tsx", "  {/* why */}\n"), ("src/e.go", "/* why */\n")):
            self.assertIn(f"code-comments: {rel}", self.check(rel, text), rel)

    def test_directives_and_hashes_in_strings_are_not_comments(self):
        for rel, text in (("src/a.py", '#!/usr/bin/env python3\nx = """\n# Title\n"""\ny = "#"\n'),
                          ("src/b.ts", '/// <reference types="vite/client" />\nconst u = "https://x";\n'),
                          ("src/c.go", "//go:build linux\npackage c\n"),
                          ("docs/d.md", "# Heading\n")):
            self.assertNotIn("code-comments", self.check(rel, text), rel)

    def test_new_skipped_or_focused_tests_fail(self):
        for rel, text in (("tests/test_a.py", "pytest.skip('no node')\n"),
                          ("tests/test_b.py", "@pytest.mark.skipif(True, reason='x')\n"),
                          ("tests/test_c.py", "@unittest.skipUnless(HAS, 'x')\n"),
                          ("src/d.test.ts", "it.only('x', () => {});\n"),
                          ("e2e/e.spec.ts", "test.describe.skip('x', () => {});\n"),
                          ("src/FTests.cs", '[Fact(Skip = "later")]\n'),
                          ("pkg/g_test.go", 't.Skip("later")\n'),
                          ("src/h.rs", "#[ignore]\n")):
            self.assertIn(f"skipped-tests: {rel}", self.check(rel, text), rel)

    def test_ordinary_code_is_not_a_skip(self):
        for rel, text in (("tests/test_a.py", "assert state == 'skipped'\nmodel.fit(data)\nrows.skip(2)\n"),
                          ("src/b.test.ts", "expect(exit(1)).toBe(skipCount);\n")):
            self.assertNotIn("skipped-tests", self.check(rel, text), rel)


class FailureOutput(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.close()

    def checks(self, **commands: str) -> dict:
        self.p.write(".agents/features/demo.json", json.dumps({
            "title": "Demo", "paths": ["demo/**"],
            "checks": {n: {"run": c, "timeout": 2} for n, c in commands.items()}}))
        self.p.write("demo/x.txt", "x")
        self.run_result = self.p.script(VERIFY, "--run", "demo/x.txt", "--record", "rec.json")
        record = json.loads((self.p.root / "rec.json").read_text())
        return {r["name"]: r for r in record["results"]}

    def test_record_keeps_the_end_of_failed_output_only(self):
        noisy = f"{sys.executable} -c \"print('\\\\n'.join(map(str, range(500)))); raise SystemExit('boom')\""
        results = self.checks(bad=noisy, ok="echo fine")
        lines = results["bad"]["tail"].splitlines()
        self.assertEqual((lines[-1], len(lines)), ("boom", 40))
        self.assertNotIn("tail", results["ok"])
        self.assertIn("fine", self.run_result.stdout)
        status = self.p.script(VERIFY, "--status", "--record", "rec.json")
        self.assertIn("failed: bad", status.stdout)
        self.assertIn("boom", status.stdout)

    def test_a_timeout_stops_the_whole_command_and_keeps_its_output(self):
        results = self.checks(slow="echo started; sleep 30; echo finished")
        self.assertEqual(results["slow"]["result"], "not-run")
        self.assertEqual(results["slow"]["tail"], "started")
        self.assertLess(results["slow"]["seconds"], 15)


class MutationInterpreter(unittest.TestCase):
    def test_python_mutation_tests_run_in_the_project_venv(self):
        sys.path.insert(0, str(TEMPLATE / "scripts/harness"))
        import mutate
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / ".venv/bin/python"
            fake.parent.mkdir(parents=True)
            fake.write_text("#!/bin/sh\nexit 7\n")
            fake.chmod(0o755)
            code, _ = mutate.run_tests(Path(tmp), "python3 -m pytest {tests}", ["t.py"], 30, dict(os.environ))
            self.assertEqual(code, 7)


class FreshInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        run("git", "init", "-q", cwd=self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text)

    def wright(self, *args: str) -> str:
        res = run(sys.executable, str(WRIGHT / "install.py"), str(self.root), *args, cwd=WRIGHT)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout

    def checks(self) -> dict:
        return json.loads((self.root / PYTHON).read_text())["checks"]

    def test_a_language_pack_replaces_the_unfilled_app_baseline(self):
        out = self.wright("--pack", "python")
        self.assertFalse((self.root / APP).exists())
        self.assertIn(f"not written {APP}", out)
        self.wright()
        self.assertFalse((self.root / APP).exists())

    def test_a_pack_added_later_removes_only_an_unfilled_baseline(self):
        self.wright()
        self.wright("--add-pack", "python")
        self.assertFalse((self.root / APP).exists())

    def test_a_filled_baseline_is_kept_and_reported(self):
        self.wright()
        self.write(APP, (self.root / APP).read_text().replace("{{SOURCE_GLOB}}", "app/**"))
        out = self.wright("--add-pack", "python")
        self.assertTrue((self.root / APP).exists())
        self.assertIn("twice", out)

    def test_a_new_project_keeps_the_pack_defaults(self):
        self.wright("--pack", "python")
        self.assertIn("pyright", self.checks()["py-types"]["run"])
        self.assertIn("py-format", self.checks())

    def test_python_checks_follow_the_tools_in_use(self):
        self.write("pyproject.toml", '[tool.mypy]\nfiles = ["app/a.py"]\n')
        self.write("app/a.py", "x=1\n")
        self.wright("--pack", "python")
        self.assertTrue(self.checks()["py-types"]["run"].endswith("tool.py mypy"))
        self.assertNotIn("py-format", self.checks())

    def test_formatting_stays_when_a_gate_already_runs_it(self):
        self.write("app/a.py", "x = 1\n")
        self.write(".github/workflows/tests.yml", "run: ruff format --check .\n")
        self.wright("--pack", "python")
        self.assertIn("py-format", self.checks())

    def test_existing_comments_and_skips_are_frozen_at_install(self):
        self.write("app/a.py", "x = 1  # old\n")
        self.write("tests/test_a.py", "pytest.skip('old')\n")
        self.wright()
        res = run(sys.executable, str(self.root / RATCHET), cwd=self.root)
        self.assertEqual(res.returncode, 0, res.stderr)


class UpgradeFromAnEarlierRelease(unittest.TestCase):
    OLD = "# an earlier release\n"
    STALE = ("scripts/harness/ratchet.py", "scripts/harness/verify.py")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        run("git", "init", "-q", cwd=self.root)
        self.wright()
        (self.root / install.CORE_LOCK).unlink()
        for rel in install.ADDED:
            (self.root / rel).unlink()
        for rel in self.STALE:
            (self.root / rel).write_text(self.OLD)
        self.prior, digest = install.PRIOR_CORE, hashlib.sha256(self.OLD.encode()).hexdigest()
        install.PRIOR_CORE = {rel: (digest,) for rel in self.STALE}

    def tearDown(self):
        install.PRIOR_CORE = self.prior
        self.tmp.cleanup()

    def wright(self, *args: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(install.main([str(self.root), *args]), 0)
        return out.getvalue()

    def test_update_replaces_released_files_and_adds_the_new_ones_once(self):
        out = self.wright("--update")
        for rel in self.STALE:
            self.assertIn(f"updated {rel}", out)
        for rel in install.ADDED:
            self.assertTrue((self.root / rel).is_file(), rel)
        (self.root / ".agents/ratchets/code-comments.json").unlink()
        self.wright("--update")
        self.assertFalse((self.root / ".agents/ratchets/code-comments.json").exists())

    def test_an_edited_ratchet_script_holds_back_the_rule_that_needs_it(self):
        (self.root / self.STALE[0]).write_text("# mine\n")
        self.assertIn("held back .agents/ratchets/code-comments.json", self.wright("--update"))
        self.assertFalse((self.root / ".agents/ratchets/code-comments.json").exists())

    def test_every_added_file_is_in_the_template(self):
        for rel in install.ADDED:
            self.assertTrue((TEMPLATE / rel).is_file(), rel)


if __name__ == "__main__":
    unittest.main()
