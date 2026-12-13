"""Verify selection, ratchets, leases + guard, and the swarm audit."""
from __future__ import annotations

import json
import time
import unittest

from helpers import Project

VERIFY = "scripts/harness/verify.py"
RATCHET = "scripts/harness/ratchet.py"
LEASE = "scripts/harness/lease.py"
AUDIT = "scripts/harness/swarm_audit.py"
GUARD = ".agents/hooks/guard.py"


class Verify(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.write(".agents/features/api.json", json.dumps({
            "title": "API",
            "paths": ["src/api/**"],
            "checks": {
                "api-unit": {"run": "echo testing {paths}"},
                "api-blocked": {"run": "exit 77"},
            },
            "run": ["api-unit"],
        }))

    def tearDown(self):
        self.p.close()

    def test_plan_selects_by_class_and_substitutes_paths(self):
        sel = self.p.json(VERIFY, "--plan", "src/api/orders.py")
        self.assertFalse(sel["union"])
        self.assertEqual(sel["features"], ["api"])
        names = {c["name"]: c for c in sel["checks"]}
        self.assertIn("api-unit", names)
        self.assertEqual(names["api-unit"]["command"], "echo testing src/api/orders.py")
        self.assertIn("ratchets", names)  # "always" class
        self.assertIn("api-blocked", sel["not_applicable"])

    def test_unclaimed_path_runs_every_check(self):
        sel = self.p.json(VERIFY, "--plan", "src/other/thing.py")
        self.assertTrue(sel["union"])
        self.assertEqual(sel["blast_radius"], 1.0)
        self.assertEqual(sel["unmatched"], ["src/other/thing.py"])

    def test_run_classifies_results(self):
        self.p.write(".agents/features/api.json", json.dumps({
            "title": "API", "paths": ["src/api/**"],
            "checks": {"ok": {"run": "true"}, "bad": {"run": "false"}, "skip": {"run": "exit 77"}},
        }))
        self.p.commit("cfg")
        res = self.p.script(VERIFY, "--run", "src/api/x.py", "--record", "rec.json")
        self.assertEqual(res.returncode, 1)
        results = {r["name"]: r["result"] for r in json.loads((self.p.root / "rec.json").read_text())["results"]}
        self.assertEqual((results["ok"], results["bad"], results["skip"]), ("passed", "failed", "blocked"))
        self.assertEqual(results["harness"], "not-applicable")

    def test_duplicate_check_names_across_fragments_fail(self):
        self.p.write(".agents/features/dup.json", json.dumps({"title": "Dup", "checks": {"api-unit": {"run": "true"}}}))
        res = self.p.script(VERIFY, "--plan", "x")
        self.assertEqual(res.returncode, 1)
        self.assertIn("already defined", res.stderr)
        self.assertIn("[config]", self.p.script("scripts/harness/check.py").stderr)


class Ratchet(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.write("src/big.py", "x = 1\n" * 600)
        self.p.write(".agents/ratchets/todo.json", json.dumps(
            {"metric": "pattern", "pattern": "TODO", "paths": ["src/**"], "baseline": None}))
        self.p.write("src/a.py", "# TODO one\n# TODO two\n")
        # Simulate debt that existed at install time: re-capture the size baseline.
        for name in ("source-file-size", "code-comments"):
            path = self.p.root / f".agents/ratchets/{name}.json"
            path.write_text(json.dumps({**json.loads(path.read_text()), "baseline": None}))
        res = self.p.script(RATCHET, "--init")
        self.assertEqual(res.returncode, 0, res.stderr)

    def tearDown(self):
        self.p.close()

    def test_existing_debt_is_frozen_not_failed(self):
        self.assertEqual(self.p.script(RATCHET).returncode, 0)

    def test_growth_fails(self):
        self.p.write("src/big.py", "x = 1\n" * 601)
        self.p.write("src/a.py", "# TODO one\n# TODO two\n# TODO three\n")
        self.p.write("src/new.py", "y = 2\n" * 501)
        res = self.p.script(RATCHET)
        self.assertEqual(res.returncode, 1)
        for needle in ("src/big.py grew to 601", "src/a.py grew to 3", "src/new.py grew to 501"):
            self.assertIn(needle, res.stderr)

    def test_shrink_is_locked_in_by_tighten(self):
        self.p.write("src/big.py", "x = 1\n" * 550)
        self.assertIn("--tighten", self.p.script(RATCHET).stdout)
        self.assertEqual(self.p.script(RATCHET, "--tighten").returncode, 0)
        self.p.write("src/big.py", "x = 1\n" * 560)
        self.assertIn("grew to 560 (allowed 550)", self.p.script(RATCHET).stderr)

    def test_uninitialized_rule_fails(self):
        self.p.write(".agents/ratchets/new.json", json.dumps({"metric": "loc", "over": 10, "baseline": None}))
        self.assertIn("no baseline yet", self.p.script(RATCHET).stderr)


class Leases(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.write("src/api/orders.py", "x = 1\n")
        self.p.write("src/ui/cart.tsx", "y\n")

    def tearDown(self):
        self.p.close()

    def lease(self, worker, *args):
        return self.p.script(LEASE, *args, env={"WRIGHT_WORKER": worker})

    def guard(self, worker, rel):
        event = json.dumps({"tool_name": "Edit", "cwd": str(self.p.root),
                            "tool_input": {"file_path": str(self.p.root / rel)}})
        res = self.p.script(GUARD, env={"WRIGHT_WORKER": worker, "CLAUDE_PROJECT_DIR": str(self.p.root)}, stdin=event)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)["hookSpecificOutput"]["permissionDecision"] if res.stdout.strip() else None

    def test_overlapping_claims_are_refused(self):
        self.assertEqual(self.lease("api", "claim", "src/api/").returncode, 0)
        res = self.lease("ui", "claim", "src/api/orders.py", "src/ui/")
        self.assertEqual(res.returncode, 1)
        self.assertIn("leased by api", res.stderr)
        self.assertEqual(self.lease("ui", "claim", "src/ui/").returncode, 0)

    def test_guard_enforces_ownership(self):
        self.lease("api", "claim", "src/api/")
        self.lease("ui", "claim", "src/ui/")
        self.assertIsNone(self.guard("api", "src/api/orders.py"))        # own file
        self.assertEqual(self.guard("api", "src/ui/cart.tsx"), "deny")  # someone else's
        self.assertEqual(self.guard("api", "README.md"), "ask")         # outside own slice
        self.assertEqual(self.guard("lead", "src/api/orders.py"), "deny")
        self.assertIsNone(self.guard("lead", "README.md"))              # lead holds nothing

    def test_release_and_expiry_free_files(self):
        self.lease("api", "claim", "--ttl", "1s", "src/api/")
        self.lease("ui", "claim", "src/ui/")
        self.lease("ui", "release")
        self.assertIn("free", self.lease("x", "who", "src/ui/cart.tsx").stdout)
        time.sleep(1.2)
        self.assertIsNone(self.guard("lead", "src/api/orders.py"))

    def test_leases_are_shared_across_worktrees(self):
        self.lease("api", "claim", "src/api/")
        wt = self.p.root.parent / "wt"
        self.p.commit("files")
        from helpers import run
        run("git", "worktree", "add", "-q", str(wt), "-b", "swarm/ui", cwd=self.p.root)
        import sys
        res = run(sys.executable, str(wt / LEASE), "who", "src/api/orders.py", cwd=wt)
        self.assertIn("api", res.stdout)


class SwarmAudit(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        body = "".join(f"def f{i}(x):\n    if x and {i}:\n        return {i}\n" for i in range(150))
        self.p.write("src/hub.py", body)
        self.p.write("src/leaf_a.py", "a = 1\n")
        self.p.write("src/leaf_b.py", "b = 1\n")
        self.p.commit("seed")
        for i in range(14):  # hub co-changes with both leaves, repeatedly
            self.p.write("src/hub.py", body + f"# rev {i}\n")
            self.p.write("src/leaf_a.py", f"a = {i}\n")
            self.p.write("src/leaf_b.py", f"b = {i}\n")
            self.p.commit(f"wave {i}")

    def tearDown(self):
        self.p.close()

    def test_repository_ranking_flags_untested_branchy_hub(self):
        report = self.p.json(AUDIT, "--format", "json")
        top = report["records"][0]
        self.assertEqual(top["path"], "src/hub.py")
        self.assertTrue(top["crap_risk"])
        self.assertTrue(top["hotspot"])

    def test_placement_rejects_coupled_workers_and_accepts_disjoint_ones(self):
        res = self.p.script(AUDIT, "--workers", "a:src/leaf_a.py", "b:src/leaf_b.py")
        self.assertEqual(res.returncode, 1)
        self.assertIn("co-changes", res.stdout)
        self.p.write(".agents/features/src.json", json.dumps(
            {"kind": "shared", "title": "Src", "paths": ["src/**"], "checks": {"t": {"run": "true {paths}"}}}))
        self.p.write("src/solo.py", "s = 1\n")
        self.p.commit("solo")
        res = self.p.script(AUDIT, "--workers", "a:src/leaf_a.py", "s:src/solo.py", "--format", "json")
        rows = {r["worker"]: r for r in json.loads(res.stdout)["workers"]}
        self.assertTrue(rows["s"]["parallel_safe"], rows["s"])
        self.assertEqual(self.p.script(AUDIT, "--workers", "a:src/", "b:src/leaf_b.py").returncode, 1)


if __name__ == "__main__":
    unittest.main()
