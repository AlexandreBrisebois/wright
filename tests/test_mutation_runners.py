"""Go and TypeScript mutation runners, and the gates and fitting that go with them."""
from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import WRIGHT, Project, run

sys.path.insert(0, str(WRIGHT))
import fit  # noqa: E402

MUTATE = "scripts/harness/mutate.py"
GO = "scripts/harness/gomutate.py"
TS = "scripts/harness/tsmutate.py"
CRAP = "scripts/harness/crap.py"
VERIFY = "scripts/harness/verify.py"
NEEDS_GO = unittest.skipUnless(shutil.which("go"), "the go toolchain is not installed")

GO_SOURCE = """package pkg

import "strings"

var Checked = 2 * 3

func Strong(n int) bool {
	return n > 3
}

func Weak(s string) string {
	return strings.ToUpper(s + "!")
}

func Untested(a, b int) (sum int, ok bool) {
	return a + b, true
}
"""
GO_TEST = """package pkg

import "testing"

func TestStrong(t *testing.T) {
	if Strong(3) || !Strong(4) || Checked != 6 {
		t.Fatal("boundary")
	}
}

func TestWeak(t *testing.T) {
	Weak("a")
}
"""


def go_project(folder: str = "") -> Project:
    p = Project(packs=["go"])
    prefix = f"{folder}/" if folder else ""
    p.write(f"{prefix}go.mod", "module probe\n\ngo 1.22\n")
    p.write(f"{prefix}pkg/p.go", GO_SOURCE)
    p.write(f"{prefix}pkg/p_test.go", GO_TEST)
    p.commit("go module")
    return p


@NEEDS_GO
class GoMutation(unittest.TestCase):
    def setUp(self):
        self.p = go_project()
        self.addCleanup(self.p.close)

    def test_survivors_name_what_no_assertion_checks(self):
        before = (self.p.root / "pkg/p.go").read_bytes()
        res = self.p.script(GO, "--all", "pkg/p.go")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("Weak() returns zero values  -> the tests still pass", res.stdout)
        self.assertIn("Untested() returns zero values  -> no test executes it", res.stdout)
        self.assertNotIn("Strong() returns", res.stdout)
        self.assertNotIn("> -> <=", res.stdout)
        self.assertEqual((self.p.root / "pkg/p.go").read_bytes(), before)

    def test_package_level_expressions_are_run_although_coverage_omits_them(self):
        res = self.p.script(GO, "--all", "pkg/p.go")
        self.assertNotIn("pkg/p.go:5", res.stdout)

    def test_only_changed_lines_are_mutated(self):
        self.assertEqual(self.p.script(GO, "pkg/p.go").returncode, 78)
        self.p.write("pkg/p.go", GO_SOURCE.replace("n > 3", "n >= 4"))
        res = self.p.script(GO, "pkg/p.go")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("2/2 mutants killed", res.stdout)

    def test_the_pack_routes_go_files_through_mutate(self):
        unchanged = self.p.script(MUTATE, "pkg/p.go")
        self.assertEqual(unchanged.returncode, 78, "nothing to mutate must not be a failure")
        self.p.write("pkg/p.go", GO_SOURCE.replace("n > 3", "n >= 4"))
        self.assertEqual(self.p.script(MUTATE, "pkg/p.go").returncode, 0)

    def test_old_core_blocks_with_the_fix_instead_of_crashing(self):
        core = self.p.root / MUTATE
        core.write_text(core.read_text().replace("def changed_lines(", "def renamed_away("))
        res = self.p.script(GO, "pkg/p.go")
        self.assertEqual(res.returncode, 77, res.stderr)
        self.assertIn("--update", res.stdout)


@NEEDS_GO
class GoModuleInAFolder(unittest.TestCase):
    def test_the_nearest_go_mod_is_used(self):
        p = go_project("api")
        self.addCleanup(p.close)
        res = p.script(GO, "--all", "api/pkg/p.go")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("Weak() returns zero values  -> the tests still pass", res.stdout)


BRANCHY_GO = "package pkg\n\n" + "".join(
    f"func F{i}(x int) int {{\n\tif x > {i} && x < {i + 9} {{\n\t\treturn {i}\n\t}}\n\treturn 0\n}}\n\n" for i in range(40))


def calls(count: int, want: str = "") -> str:
    body = "".join(f"\tF{i}({i + 1})\n\tF{i}(0)\n" for i in range(count))
    return f'package pkg\n\nimport "testing"\n\nfunc TestBehavior(t *testing.T) {{\n{body}{want}}}\n'


@NEEDS_GO
class CrapGateCountsGoCoverage(unittest.TestCase):
    def setUp(self):
        self.p = Project(packs=["go"])
        self.addCleanup(self.p.close)
        self.p.write("go.mod", "module probe\n\ngo 1.22\n")
        self.p.write("pkg/branchy.go", BRANCHY_GO)

    def gate(self):
        return self.p.script(CRAP, "--gate", "pkg/branchy.go")

    def test_behavior_named_tests_pass_above_the_floor(self):
        self.p.write("pkg/behavior_test.go", calls(40))
        res = self.gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("floor 70%", res.stdout)

    def test_below_the_floor_or_failing_tests_still_fail(self):
        self.p.write("pkg/behavior_test.go", calls(5))
        self.assertEqual(self.gate().returncode, 1)
        self.p.write("pkg/behavior_test.go", calls(40, '\tt.Fatal("red")\n'))
        self.assertEqual(self.gate().returncode, 1)

    def test_without_the_threshold_coverage_does_not_count(self):
        swarm = self.p.root / ".agents/swarm.json"
        data = json.loads(swarm.read_text())
        del data["thresholds"]["go_coverage"]
        swarm.write_text(json.dumps(data))
        self.p.write("pkg/behavior_test.go", calls(40))
        self.assertEqual(self.gate().returncode, 1)


FAKE_STRYKER = """#!/usr/bin/env python3
import json, os, pathlib, sys
pathlib.Path(os.environ["FAKE_ARGS"]).write_text(json.dumps(sys.argv[1:]))
if os.environ.get("FAKE_FAIL"):
    print("12:00:00 (1) ERROR DryRunExecutor One or more tests failed in the initial test run:")
    print("\\tsrc/a.test.ts")
    print("    at somewhere (file.js:1:1)")
    sys.exit(1)
target = sys.argv[sys.argv.index("--mutate") + 1].split(",")[0].split(":")[0]
out = pathlib.Path("reports/mutation/mutation.json")
out.parent.mkdir(parents=True, exist_ok=True)
mutant = {"status": os.environ.get("FAKE_STATUS", "Killed"), "mutatorName": "EqualityOperator",
          "replacement": "a >= b", "location": {"start": {"line": 2, "column": 1}}}
out.write_text(json.dumps({"files": {target: {"mutants": [mutant]}}}))
"""


class TypeScriptMutation(unittest.TestCase):
    def setUp(self):
        self.p = Project(packs=["typescript"])
        self.addCleanup(self.p.close)
        self.p.write(".gitignore", "node_modules/\nargs.json\n")
        self.p.write("web/stryker.config.mjs", "export default {}\n")
        self.p.write("web/src/a.ts", "export const one = 1\nexport const big = (a: number) => a > 1\n")
        self.p.commit("web")
        fake = self.p.write("web/node_modules/.bin/stryker", FAKE_STRYKER)
        fake.chmod(0o755)
        self.args = self.p.root / "args.json"
        self.env = {"FAKE_ARGS": str(self.args)}

    def change(self):
        self.p.write("web/src/a.ts", "export const one = 1\nexport const big = (a: number) => a > 2\n")

    def mutate(self, *args: str, **env: str):
        return self.p.script(TS, *args, env={**self.env, **env})

    def test_only_changed_lines_are_passed_to_stryker(self):
        self.change()
        res = self.mutate("web/src/a.ts")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        passed = json.loads(self.args.read_text())
        self.assertEqual(passed[passed.index("--mutate") + 1], "src/a.ts:2-2")
        self.assertEqual(passed[passed.index("--reporters") + 1], "json")
        self.assertEqual(passed[passed.index("--cleanTempDir") + 1], "always")

    def test_a_survivor_fails_and_names_its_line(self):
        self.change()
        res = self.mutate("web/src/a.ts", FAKE_STATUS="NoCoverage")
        self.assertEqual(res.returncode, 1)
        self.assertIn("web/src/a.ts:2", res.stdout)
        self.assertIn("no test executes it", res.stdout)

    def test_no_report_is_left_behind_to_be_verified_as_a_change(self):
        self.change()
        self.mutate("web/src/a.ts")
        self.assertFalse((self.p.root / "web/reports").exists())

    def test_an_unchanged_file_is_nothing_to_mutate(self):
        self.assertEqual(self.mutate("web/src/a.ts").returncode, 78)
        self.assertFalse(self.args.exists())

    def test_a_failing_suite_is_blocked_and_names_the_test(self):
        self.change()
        res = self.mutate("web/src/a.ts", FAKE_FAIL="1")
        self.assertEqual(res.returncode, 77)
        self.assertIn("src/a.test.ts", res.stdout)
        self.assertNotIn("at somewhere", res.stdout)

    def test_missing_stryker_is_blocked(self):
        (self.p.root / "web/node_modules/.bin/stryker").unlink()
        self.change()
        res = self.mutate("web/src/a.ts")
        self.assertEqual(res.returncode, 77)
        self.assertIn("not installed", res.stdout)
        self.assertEqual(self.p.script(TS, "--probe").returncode, 127)

    def test_probe_finds_a_config_with_an_installed_stryker(self):
        self.assertEqual(self.p.script(TS, "--probe").returncode, 0)

    def test_the_pack_routes_sources_and_skips_data_and_entry_files(self):
        self.p.write("web/src/locales/fr.ts", "export const fr = 'bonjour'\n")
        self.p.write("web/src/main.ts", "export const boot = 1\n")
        res = self.p.script(MUTATE, "web/src/locales/fr.ts", "web/src/main.ts", env=self.env)
        self.assertEqual(res.returncode, 78, res.stdout + res.stderr)
        self.change()
        self.assertEqual(self.p.script(MUTATE, "web/src/a.ts", env=self.env).returncode, 0)


class Fitting(unittest.TestCase):
    def test_a_project_without_stryker_has_the_typescript_tool_left_off(self):
        p = Project()
        self.addCleanup(p.close)
        p.write("tsconfig.json", "{}\n")
        res = run(sys.executable, str(WRIGHT / "install.py"), str(p.root), "--add-pack", "typescript",
                  cwd=WRIGHT, env={"WRIGHT_NO_PROBE": ""})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("mutation testing is off for typescript", res.stdout)
        self.assertFalse((p.root / ".agents/mutation.d/typescript.json").exists())

    def test_python_tests_use_unittest_when_pytest_is_nowhere(self):
        for found, runner in ((False, "python3 -B -m unittest {tests}"), (True, "python3 -m pytest -x -q {tests}")):
            with self.subTest(pytest=found):
                p = Project()
                self.addCleanup(p.close)
                with mock.patch.object(fit, "has_pytest", return_value=found):
                    fit.fit_python_runner(p.root)
                cfg = json.loads((p.root / ".agents/mutation.json").read_text())
                self.assertEqual(cfg["python"]["test"], runner)

    def test_a_project_that_declares_pytest_keeps_it_even_before_installing(self):
        p = Project()
        self.addCleanup(p.close)
        p.write("requirements.txt", "pytest==8\n")
        self.assertTrue(fit.has_pytest(p.root))

    def test_a_missing_test_runner_is_named_not_blamed_on_the_tests(self):
        p = Project()
        self.addCleanup(p.close)
        p.write("orders.py", "def total(a):\n    return a + 1\n")
        p.write("test_orders.py", "import orders\n")
        cfg = p.root / ".agents/mutation.json"
        data = json.loads(cfg.read_text())
        data["python"]["test"] = "python3 -m no_such_runner {tests}"
        cfg.write_text(json.dumps(data))
        res = p.script(MUTATE, "orders.py")
        self.assertEqual(res.returncode, 77)
        self.assertIn("no_such_runner is not installed", res.stdout)

    def test_race_check_is_offered_only_when_it_passes_here(self):
        with mock.patch.object(fit, "attempt", side_effect=lambda t, command, *a: 1 if "false" in command else 0):
            for command, kept in (("true", True), ("false", False)):
                manifest = {"paths": [], "checks": {"go-race": {"run": command}, "go-test": {"run": "false"}}}
                fit.probe(Path("."), "go", manifest)
                self.assertEqual("go-race" in manifest["checks"], kept)
                self.assertIn("go-test", manifest["checks"], "a failing test check is always kept")

    def test_race_check_is_left_out_when_nothing_was_tried(self):
        p = Project(packs=["go"])
        self.addCleanup(p.close)
        checks = json.loads((p.root / ".agents/features/go.json").read_text())["checks"]
        self.assertNotIn("go-race", checks)
        self.assertIn("go-test", checks)

    def test_openspec_projects_get_a_strict_validation_check(self):
        for has_spec in (True, False):
            with self.subTest(openspec=has_spec), Installed(has_spec) as root:
                manifest = root / ".agents/features/openspec.json"
                self.assertEqual(manifest.is_file(), has_spec)
                if has_spec:
                    self.assertIn("validate --all --strict", manifest.read_text())
                    res = run(sys.executable, "scripts/harness/feature_map.py", "--check", cwd=root)
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class Installed:
    """A fresh install into a repository that may already use OpenSpec."""

    def __init__(self, openspec: bool) -> None:
        self.openspec = openspec

    def __enter__(self) -> Path:
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        run("git", "init", "-q", cwd=root)
        if self.openspec:
            (root / "openspec/specs/orders").mkdir(parents=True)
            (root / "openspec/specs/orders/spec.md").write_text("# Orders\n")
        res = run(sys.executable, str(WRIGHT / "install.py"), str(root), "--name", "Demo", cwd=WRIGHT)
        assert res.returncode == 0, res.stdout + res.stderr
        return root

    def __exit__(self, *exc: object) -> None:
        self.tmp.cleanup()


class VerifyOutput(unittest.TestCase):
    def test_long_commands_are_shortened_on_screen_and_kept_in_the_record(self):
        p = Project()
        self.addCleanup(p.close)
        names = [f"notes/a-rather-long-file-name-number-{i:03}.md" for i in range(60)]
        for name in names:
            p.write(name, "x\n")
        record = p.root.parent / "record.json"
        res = p.script(VERIFY, "--run", "--record", str(record))
        self.assertLess(max(len(line) for line in res.stdout.splitlines() if line.startswith("--> ")), 320)
        results = json.loads(record.read_text())["results"]
        self.assertTrue(any(names[-1] in r.get("command", "") for r in results))


class PackText(unittest.TestCase):
    def test_no_instruction_names_the_unclaimed_stryker_scope(self):
        texts = {f: f.read_text(encoding="utf-8", errors="replace")
                 for base in ("packs", "template") for f in (WRIGHT / base).rglob("*.md")}
        self.assertEqual([str(f) for f, t in texts.items() if "@stryker-mutation/" in t], [])
        self.assertIn("@stryker-mutator/core", (WRIGHT / "packs/typescript/skills/typescript/SKILL.md").read_text())


if __name__ == "__main__":
    unittest.main()
