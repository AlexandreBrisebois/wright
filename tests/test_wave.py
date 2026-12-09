"""Guard in worktrees, lease check, revision-bound results, setup mode, and a full wave."""
from __future__ import annotations

import json
import unittest

from helpers import Project, run

GUARD = ".agents/hooks/guard.py"
VERIFY = "scripts/harness/verify.py"
WAVE = "scripts/harness/wave.py"
LEASE = "scripts/harness/lease.py"


def feature(p: Project, fid: str, paths: list[str]) -> None:
    p.write(f".agents/features/{fid}.json", json.dumps(
        {"title": fid.upper(), "paths": paths, "checks": {f"{fid}-unit": {"run": "true {paths}"}}}))


def swarm_project() -> Project:
    p = Project()
    p.write("src/api/a.py", "A = 1\n")
    p.write("src/ui/u.py", "U = 1\n")
    feature(p, "api", ["src/api/**"])
    feature(p, "ui", ["src/ui/**"])
    cfg = p.root / ".agents/mutation.json"
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "tools": [{"paths": ["**/*.py"], "run": "true"}]}))
    p.script("scripts/harness/feature_map.py")
    p.commit("two features")
    return p


def guard(p: Project, file: str, cwd, env=None) -> str:
    event = json.dumps({"tool_name": "Edit", "cwd": str(cwd), "tool_input": {"file_path": str(file)}})
    out = p.script(GUARD, stdin=event, env={"CLAUDE_PROJECT_DIR": str(p.root), **(env or {})}).stdout
    return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out.strip() else "allow"


class GuardInWorktrees(unittest.TestCase):
    def setUp(self):
        self.p = swarm_project()
        self.p.script(LEASE, "claim", "--worker", "api", "src/api/")
        self.p.script(LEASE, "claim", "--worker", "ui", "src/ui/")
        self.sib = self.p.root.parent / "proj-api"
        run("git", "worktree", "add", "-q", str(self.sib), "-b", "swarm/api", cwd=self.p.root)
        self.nested = self.p.root / ".claude/worktrees/ui"
        run("git", "worktree", "add", "-q", str(self.nested), "-b", "swarm/ui", cwd=self.p.root)

    def tearDown(self):
        self.p.close()

    def test_branch_identity_needs_no_environment(self):
        self.assertEqual(guard(self.p, self.sib / "src/api/a.py", self.sib), "allow")
        self.assertEqual(guard(self.p, self.sib / "src/ui/u.py", self.sib), "deny")
        self.assertEqual(guard(self.p, self.sib / "README.md", self.sib), "ask")

    def test_nested_worktree_and_main_checkout(self):
        self.assertEqual(guard(self.p, self.nested / "src/api/a.py", self.nested), "deny")
        self.assertEqual(guard(self.p, self.nested / "src/ui/new.py", self.nested), "allow")
        self.assertEqual(guard(self.p, self.p.root / "src/api/a.py", self.p.root), "deny")

    def test_lease_check_backstops_hosts_without_the_guard(self):
        (self.sib / "src/ui/u.py").write_text("U = 2\n")
        (self.sib / "notes.txt").write_text("n\n")
        run("git", "add", "-A", cwd=self.sib)
        run("git", "commit", "-qm", "strayed", cwd=self.sib)
        res = self.p.script(LEASE, "check", "--worker", "api", "--base", "main")
        self.assertEqual(res.returncode, 1)
        self.assertIn("src/ui/u.py is leased by ui", res.stderr)
        self.assertIn("widened: notes.txt", res.stdout)


class RevisionBoundResults(unittest.TestCase):
    def test_any_edit_makes_a_recorded_result_stale(self):
        p = swarm_project()
        try:
            p.write("src/api/a.py", "A = 2\n")
            p.script(VERIFY, "--run", "src/api/a.py", "--record-worker", env={"WRIGHT_WORKER": "w"})
            res = p.script(VERIFY, "--status", "--worker", "w")
            self.assertTrue(res.stdout.startswith("current"), res.stdout)
            p.write("src/api/a.py", "A = 3\n")
            res = p.script(VERIFY, "--status", "--worker", "w")
            self.assertEqual(res.returncode, 1)
            self.assertTrue(res.stdout.startswith("stale"), res.stdout)
        finally:
            p.close()


class SetupMode(unittest.TestCase):
    def test_unfilled_setup_is_blocked_once_not_failed(self):
        p = Project()
        try:
            p.write("AGENTS.md", (p.root / "AGENTS.md").read_text() + "\n{{STILL_TO_FILL}}\n")
            res = p.script("scripts/harness/check.py")
            self.assertEqual(res.returncode, 77, res.stderr)
            self.assertEqual(res.stderr.count("setup incomplete"), 1)
            self.assertIn("{{STILL_TO_FILL}}", p.script("scripts/harness/check.py", "--setup").stderr)
            p.write(".agents/features/app.json", json.dumps(
                {"kind": "shared", "title": "App", "paths": ["src/**"], "checks": {"lint": {"run": "{{LINT_COMMAND}}"}}}))
            p.write("src/x.py", "x = 1\n")
            p.script(VERIFY, "--run", "src/x.py", "--record", "rec.json")
            results = {r["name"]: r for r in json.loads((p.root / "rec.json").read_text())["results"]}
            self.assertEqual(results["lint"]["result"], "blocked")
            self.assertIn("setup incomplete", results["lint"]["detail"])
        finally:
            p.close()


class Wave(unittest.TestCase):
    def setUp(self):
        self.p = swarm_project()
        self.wt = {w: self.p.root.parent / f"proj-{w}" for w in ("api", "ui")}

    def tearDown(self):
        self.p.close()

    def work(self, worker: str, rel: str, text: str, record: bool = True) -> None:
        wt = self.wt[worker]
        (wt / rel).write_text(text)
        run("git", "add", "-A", cwd=wt)
        run("git", "commit", "-qm", f"{worker} work", cwd=wt)
        if record:
            res = run("python3", VERIFY, "--run", rel, "--record-worker", cwd=wt)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_full_wave(self):
        res = self.p.script(WAVE, "plan", "api", "ui", "--goal", "api=Faster A", "--tracer", "test -f src/api/a.py")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.p.write("dirty.txt", "x\n")
        self.assertIn("Commit the anchor", self.p.script(WAVE, "start").stderr)
        (self.p.root / "dirty.txt").unlink()
        res = self.p.script(WAVE, "start")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        brief = (self.p.root / ".git/wright/briefs/api.md").read_text()
        self.assertIn("Faster A", brief)
        self.assertIn("--record-worker", brief)
        self.assertIn("test -f src/api/a.py", brief)

        self.work("api", "src/api/a.py", "A = 2\n")
        self.work("ui", "src/ui/u.py", "U = 2\n", record=False)
        status = json.loads(self.p.script(WAVE, "status", "--format", "json").stdout)
        rows = {r["worker"]: r for r in status["workers"]}
        self.assertEqual(rows["api"]["result"], "passed")
        self.assertEqual(rows["ui"]["result"], "missing")

        self.assertIn("slice result is missing", self.p.script(WAVE, "integrate", "ui").stderr)
        res = self.p.script(WAVE, "integrate", "api")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((self.p.root / "src/api/a.py").read_text(), "A = 2\n")

        res = run("python3", VERIFY, "--run", "src/ui/u.py", "--record-worker", cwd=self.wt["ui"])
        self.work("ui", "src/ui/u.py", "U = 3\n", record=False)
        self.assertIn("stale", self.p.script(WAVE, "integrate", "ui").stderr)
        run("python3", VERIFY, "--run", "src/ui/u.py", "--record-worker", cwd=self.wt["ui"])
        self.assertEqual(self.p.script(WAVE, "integrate", "ui").returncode, 0)

        res = self.p.script(WAVE, "finish")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("integrated api", res.stdout)
        self.assertFalse(self.wt["api"].exists())
        self.assertEqual(self.p.script(LEASE, "list").stdout.strip(), "")
        self.assertEqual(self.p.script(WAVE, "status").stdout.strip(), "no wave")

    def test_no_go_and_cross_lease_edits_are_refused(self):
        self.assertEqual(self.p.script(WAVE, "plan", "a:src/", "b:src/ui/").returncode, 1)
        self.assertIn("NO-GO", self.p.script(WAVE, "start").stderr)
        self.p.script(WAVE, "plan", "api", "ui")
        self.p.script(WAVE, "start")
        self.work("ui", "src/api/a.py", "A = 9\n", record=False)
        run("python3", VERIFY, "--run", "src/api/a.py", "--record-worker", cwd=self.wt["ui"])
        res = self.p.script(WAVE, "integrate", "ui")
        self.assertEqual(res.returncode, 1)
        self.assertIn("leased by api", res.stderr)


if __name__ == "__main__":
    unittest.main()
