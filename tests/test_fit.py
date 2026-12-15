"""Fitting a fresh install to the project it lands in."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import WRIGHT, run

sys.path.insert(0, str(WRIGHT))
import fit  # noqa: E402
import packs as packlib  # noqa: E402

APP = ".agents/features/app.json"


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        run("git", "init", "-q", cwd=self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel: str, text: str = "") -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text)

    def manifest(self, name: str) -> dict:
        return json.loads((self.root / f".agents/features/{name}.json").read_text())

    def wright(self, *args: str) -> str:
        res = run(sys.executable, str(WRIGHT / "install.py"), str(self.root), *args, cwd=WRIGHT)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout


class Coverage(Repo):
    def test_a_language_without_a_pack_keeps_the_baseline_for_it(self):
        self.write("web/tsconfig.json", "{}")
        self.write("web/a.ts")
        self.write("main.go")
        out = self.wright("--pack", "typescript")
        self.assertIn(f"kept {APP} for .go", out)
        self.assertEqual(self.manifest("app")["paths"], ["**/*.go"])

    def test_the_go_pack_covers_go(self):
        self.write("go.mod", "module x\n")
        self.write("main.go")
        self.wright("--pack", "auto")
        self.assertFalse((self.root / APP).exists())
        self.assertIn("go-test", self.manifest("go")["checks"])

    def test_adding_a_pack_warns_about_a_language_nothing_checks(self):
        self.write("main.go")
        self.wright()
        (self.root / APP).unlink()
        self.assertIn("no check covers .go", self.wright("--add-pack", "python"))

    def test_ignored_files_do_not_pick_a_stack(self):
        self.write(".gitignore", ".task/\n")
        self.write(".task/scratch.csproj", "<Project/>")
        self.assertNotIn("dotnet", dict(packlib.detect(self.root)))


class Derived(Repo):
    def test_typescript_checks_use_the_projects_own_scripts_and_folder(self):
        self.write("web/package.json", json.dumps({"scripts": {"check": "c", "test": "t"},
                                                   "devDependencies": {"typescript": "5", "svelte": "5"}}))
        self.write("web/src/a.ts")
        self.wright("--pack", "typescript")
        manifest = self.manifest("typescript")
        self.assertEqual({n: c["run"] for n, c in manifest["checks"].items()},
                         {"ts-typecheck": "npm --prefix web run check", "ts-unit": "npm --prefix web run test"})
        self.assertIn("web/**/*.svelte", manifest["paths"])
        res = run(sys.executable, "scripts/harness/feature_map.py", "--check", cwd=self.root)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_dotnet_checks_name_the_solution(self):
        self.write("App.sln")
        self.write("App.csproj", "<Project/>")
        self.wright("--pack", "dotnet")
        self.assertIn("dotnet build App.sln -warnaserror", self.manifest("dotnet")["checks"]["dotnet-build"]["run"])
        res = run(sys.executable, "scripts/harness/feature_map.py", cwd=self.root)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_only_what_a_person_knows_is_left_blank(self):
        self.write("go.mod", "module x\n")
        self.write("main.go")
        self.write("openspec/specs/a/spec.md")
        self.wright("--pack", "auto")
        setup = run(sys.executable, "scripts/harness/check.py", "--setup", cwd=self.root).stderr
        self.assertEqual(sorted(line.rsplit(" ", 1)[-1] for line in setup.splitlines() if "fill or delete" in line),
                         ["{{ONE_LINE_PURPOSE}}", "{{WHO_USES_IT_AND_UNDER_WHAT_CONDITIONS}}"])

    def test_the_three_answers_leave_no_blank_and_a_passing_harness(self):
        self.write("go.mod", "module x\n")
        self.write("main.go")
        self.wright("--pack", "auto", "--purpose", "A tool.", "--users", "Me.", "--contracts", "`README.md`")
        for script in ("check.py", "feature_map.py"):
            res = run(sys.executable, f"scripts/harness/{script}", cwd=self.root)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class Probe(Repo):
    def probe(self, **commands: str) -> tuple[dict, str]:
        manifest = {"paths": ["**/*"], "checks": {n: {"run": c} for n, c in commands.items()}}
        report = fit.probe(self.root, "x", manifest)
        return {n: c["run"] for n, c in manifest["checks"].items()}, "\n".join(report)

    def test_failing_style_checks_are_dropped_and_failing_tests_are_kept(self):
        kept, report = self.probe(**{"a-lint": "false", "a-test": "false", "a-format": "true", "a-vet": "exit 127"})
        self.assertEqual(sorted(kept), ["a-format", "a-test", "a-vet"])
        self.assertIn("a-test: FAILS today", report)
        self.assertIn("a-lint: left out", report)
        self.assertIn("a-vet: kept, BLOCKED", report)

    def test_a_strict_build_is_loosened_only_when_the_weaker_one_passes(self):
        self.write("dotnet", "#!/bin/sh\ncase \"$*\" in *warnaserror*) exit 1;; esac\n")
        (self.root / "dotnet").chmod(0o755)
        kept, report = self.probe(**{"dotnet-build": "./dotnet build -warnaserror"})
        self.assertEqual(kept["dotnet-build"], "./dotnet build")
        self.assertIn("loosened", report)


class Mutation(Repo):
    def test_an_uninstalled_pack_tool_is_turned_off_but_an_edited_one_stays(self):
        self.write(".agents/mutation.d/typescript.json", (packlib.PACKS / "typescript/mutation.json").read_text())
        self.write("scripts/harness/tsmutate.py", "raise SystemExit(127)\n")
        self.assertIn("is off", "".join(fit.prune_mutation(self.root, "typescript")))
        self.assertFalse((self.root / ".agents/mutation.d/typescript.json").exists())
        self.write(".agents/mutation.d/typescript.json", '{"tools": []}')
        self.assertEqual(fit.prune_mutation(self.root, "typescript"), [])


if __name__ == "__main__":
    unittest.main()
