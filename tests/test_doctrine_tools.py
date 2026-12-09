"""Feature manifests + map, mutation testing, the suppression ratchet, worktree cleanup and the action log."""
from __future__ import annotations

import json
import unittest

from helpers import Project, run

FMAP = "scripts/harness/feature_map.py"
MUTATE = "scripts/harness/mutate.py"
VERIFY = "scripts/harness/verify.py"

CALC = '''def clamp(value, low, high):
    """Keep value within [low, high]."""
    if value < low:
        return low
    if value > high:
        return high
    return value
'''
GOOD_TEST = '''import unittest
from src.calc import clamp


class Clamp(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(clamp(-5, 0, 10), 0)
        self.assertEqual(clamp(15, 0, 10), 10)
        self.assertEqual(clamp(0, 0, 10), 0)
        self.assertEqual(clamp(10, 0, 10), 10)
        self.assertEqual(clamp(7, 0, 10), 7)
'''
TAUTOLOGICAL_TEST = '''import unittest
from src.calc import clamp


class Clamp(unittest.TestCase):
    def test_runs(self):
        clamp(5, 0, 10)
        self.assertTrue(True)
'''


def feature(p: Project, fid: str, **fields) -> None:
    p.write(f".agents/features/{fid}.json", json.dumps({"title": fid.title(), **fields}))


class Features(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.write("src/saved/list.py", "x = 1\n")
        self.p.write("src/cart/cart.py", "y = 1\n")
        self.p.write("specs/saved.md", "# Saved\n")
        self.p.write("tests/saved/test_list.py", "x = 1\n")
        feature(self.p, "saved", journey="Collect recipes", spec="specs/saved.md", entry="src/saved/list.py",
                paths=["src/saved/**"], tests=["tests/saved/**"], checks={"saved-unit": {"run": "true {paths}"}})
        self.p.script(FMAP)
        self.p.commit("features")

    def tearDown(self):
        self.p.close()

    def test_map_lists_journey_feature_spec_entry_and_checks(self):
        text = (self.p.root / "docs/generated/feature-map.md").read_text()
        self.assertIn("## Collect recipes", text)
        self.assertIn("**Saved** (`saved`)", text)
        self.assertIn("`specs/saved.md`", text)
        self.assertIn("`saved-unit`", text)
        res = self.p.script(FMAP, "--check")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("1 of 3 source files belong to no manifest", res.stdout)

    def test_check_catches_stale_map_dead_globs_and_overlap(self):
        feature(self.p, "cart", paths=["src/cart/**", "src/saved/list.py"], tests=["tests/cart/**"])
        err = self.p.script(FMAP, "--check").stderr
        self.assertIn("is stale", err)
        self.assertIn("'tests/cart/**' matches no file", err)
        self.assertIn("src/saved/list.py is owned by cart, saved", err)

    def test_owner_and_unclaimed(self):
        self.assertEqual(self.p.script(FMAP, "--owner", "src/saved/list.py").stdout.strip(), "saved")
        self.assertIn("src/cart/cart.py", self.p.script(FMAP, "--unclaimed").stdout)

    def test_verify_selects_the_feature_and_its_checks(self):
        sel = self.p.json(VERIFY, "--plan", "src/saved/list.py")
        self.assertEqual(sel["features"], ["saved"])
        self.assertIn("saved-unit", {c["name"] for c in sel["checks"]})
        self.assertFalse(sel["union"])

    def test_lease_and_placement_accept_feature_ids(self):
        res = self.p.script("scripts/harness/lease.py", "claim", "--worker", "w1", "--feature", "saved")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("src/saved/", res.stdout)
        self.assertIn("tests/saved/", res.stdout)
        res = self.p.script("scripts/harness/swarm_audit.py", "--workers", "saved", "--format", "json")
        rows = {r["worker"]: r for r in json.loads(res.stdout)["workers"]}
        self.assertIn("src/saved/list.py", rows["saved"]["files"])

    def test_unknown_feature_is_an_error(self):
        res = self.p.script("scripts/harness/lease.py", "claim", "--feature", "nope")
        self.assertEqual(res.returncode, 1)
        self.assertIn("no feature manifest", res.stderr)


class Mutation(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        cfg = self.p.root / ".agents/mutation.json"
        data = json.loads(cfg.read_text())
        data["python"]["test"] = "python3 -m unittest {tests}"
        cfg.write_text(json.dumps(data))
        self.p.write("src/calc.py", CALC)

    def tearDown(self):
        self.p.close()

    def test_strong_tests_kill_every_mutant_and_the_file_is_restored(self):
        self.p.write("tests/test_calc.py", GOOD_TEST)
        res = self.p.script(MUTATE, "src/calc.py")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("mutants killed", res.stdout)
        self.assertEqual((self.p.root / "src/calc.py").read_text(), CALC)

    def test_tautological_test_survives_the_hollow_mutant(self):
        self.p.write("tests/test_calc.py", TAUTOLOGICAL_TEST)
        res = self.p.script(MUTATE, "src/calc.py")
        self.assertEqual(res.returncode, 1)
        self.assertIn("clamp() returns None", res.stderr)
        self.assertIn("tautological", res.stderr)
        self.assertEqual((self.p.root / "src/calc.py").read_text(), CALC)

    def test_uncovered_file_fails(self):
        res = self.p.script(MUTATE, "src/calc.py")
        self.assertEqual(res.returncode, 1)
        self.assertIn("Cover the uncovered", res.stderr)

    def test_other_languages_need_a_tool_and_nothing_to_mutate_is_78(self):
        self.p.write("src/app.ts", "export const a = 1 > 0\n")
        res = self.p.script(MUTATE, "src/app.ts")
        self.assertEqual(res.returncode, 77)
        self.assertIn("no mutation tool", res.stderr)
        self.assertEqual(self.p.script(MUTATE, "README.md").returncode, 78)

    def test_configured_tool_runs_with_paths(self):
        cfg = self.p.root / ".agents/mutation.json"
        data = json.loads(cfg.read_text())
        data["tools"] = [{"paths": ["**/*.ts"], "run": "echo mutating {paths}"}]
        cfg.write_text(json.dumps(data))
        self.p.write("src/app.ts", "export const a = 1 > 0\n")
        res = self.p.script(MUTATE, "src/app.ts")
        self.assertEqual(res.returncode, 0)
        self.assertIn("mutating src/app.ts", res.stdout)

    def test_verify_reports_nothing_to_mutate_as_not_applicable(self):
        self.p.write("notes.md", "hi\n")
        self.p.script(VERIFY, "--run", "notes.md", "--record", "rec.json")
        results = {r["name"]: r["result"] for r in json.loads((self.p.root / "rec.json").read_text())["results"]}
        self.assertEqual(results["mutation"], "not-applicable")


class Suppressions(unittest.TestCase):
    def test_new_suppression_fails_existing_one_is_frozen(self):
        p = Project()
        try:
            p.write("src/a.ts", "const x = y as any\n")
            rule = p.root / ".agents/ratchets/type-suppressions.json"
            rule.write_text(json.dumps({**json.loads(rule.read_text()), "baseline": None}))
            p.script("scripts/harness/ratchet.py", "--init")
            self.assertEqual(p.script("scripts/harness/ratchet.py").returncode, 0)
            p.write("src/b.py", "import os  # noqa: F401\nx: int = 'a'  # type: ignore\n")
            res = p.script("scripts/harness/ratchet.py")
            self.assertEqual(res.returncode, 1)
            self.assertIn("type-suppressions: src/b.py", res.stderr)
        finally:
            p.close()


class Worktrees(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.base = self.p.root.parent

    def tearDown(self):
        self.p.close()

    def add(self, name: str) -> str:
        path = str(self.base / name)
        run("git", "worktree", "add", "-q", path, "-b", f"swarm/{name}", cwd=self.p.root)
        return path

    def test_audit_keeps_dirty_unmerged_and_leased_and_cleans_the_rest(self):
        done = self.add("done")
        dirty = self.add("dirty")
        (self.base / "dirty/wip.txt").write_text("wip\n")
        ahead = self.add("ahead")
        (self.base / "ahead/new.txt").write_text("x\n")
        run("git", "add", "-A", cwd=self.base / "ahead")
        run("git", "commit", "-qm", "ahead", cwd=self.base / "ahead")
        self.add("busy")
        self.p.script("scripts/harness/lease.py", "claim", "--worker", "busy", "src/x.py")

        rows = {r["branch"]: r for r in json.loads(self.p.script("scripts/harness/worktree.py", "--format", "json").stdout)}
        self.assertEqual(rows["swarm/done"]["verdict"], "SAFE")
        self.assertIn("uncommitted", " ".join(rows["swarm/dirty"]["reasons"]))
        self.assertIn("not merged", " ".join(rows["swarm/ahead"]["reasons"]))
        self.assertIn("live lease", " ".join(rows["swarm/busy"]["reasons"]))

        out = self.p.script("scripts/harness/worktree.py", "--clean").stdout
        self.assertIn(f"removed {done}", out.replace("/private", ""))
        self.assertFalse((self.base / "done").exists())
        self.assertTrue((self.base / "dirty/wip.txt").exists())
        self.assertTrue((self.base / "ahead").exists())
        self.assertNotIn("swarm/done", run("git", "branch", cwd=self.p.root).stdout)
        del dirty, ahead


class ActionLog(unittest.TestCase):
    def test_workers_share_one_log_across_worktrees(self):
        p = Project()
        try:
            wt = p.root.parent / "w1"
            run("git", "worktree", "add", "-q", str(wt), "-b", "swarm/w1", cwd=p.root)
            res = run("python3", "scripts/harness/log.py", "add", "split orders because both lanes needed it",
                      cwd=wt, env={"WRIGHT_WORKER": "w1"})
            self.assertEqual(res.returncode, 0, res.stderr)
            p.script("scripts/harness/log.py", "add", "integrated w1 because its slice passed", "--worker", "lead")
            out = p.script("scripts/harness/log.py", "show").stdout
            self.assertIn("w1: split orders because both lanes needed it", out)
            self.assertIn("lead: integrated w1", out)
            self.assertNotIn("lead", p.script("scripts/harness/log.py", "show", "--worker", "w1").stdout)
        finally:
            p.close()


if __name__ == "__main__":
    unittest.main()
