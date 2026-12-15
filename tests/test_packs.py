"""Packs: structure, install with requirements, ratchet samples, detection, safe update and removal."""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import WRIGHT, Project, run

sys.path.insert(0, str(WRIGHT))
import packs as packlib  # noqa: E402

ALL = sorted(packlib.available())
FRONTMATTER = re.compile(r"\A---\nname: ([a-z0-9-]+)\ndescription: (.+?)\n---\n", re.S)


class Structure(unittest.TestCase):
    def test_expected_packs_exist(self):
        for name in ("design", "typescript", "react", "nextjs", "vue", "dotnet", "python", "postgres", "writing", "go"):
            self.assertIn(name, ALL)

    def test_every_pack_is_well_formed(self):
        for name, meta in packlib.available().items():
            with self.subTest(pack=name):
                d = meta["dir"]
                for key in ("name", "version", "summary", "detect", "targets"):
                    self.assertIn(key, meta)
                self.assertEqual(name, d.name)
                self.assertTrue((d / "evals.md").is_file(), "routing cases for maintainers")
                for req in meta.get("requires", []):
                    self.assertIn(req, ALL)
                for skill in sorted((d / "skills").iterdir()):
                    m = FRONTMATTER.match((skill / "SKILL.md").read_text())
                    self.assertTrue(m, f"{skill}: SKILL.md needs name/description frontmatter")
                    self.assertEqual(m.group(1), skill.name)
                    self.assertIn("Use", m.group(2), "description says when to use it")
                ratchets = list((d / "ratchets").glob("*.json"))
                if ratchets:
                    self.assertTrue(any((d / "samples/bad").rglob("*")), "every ratchet needs a bad sample")

    def test_requirements_resolve_dependencies_first(self):
        self.assertEqual(packlib.resolve(["nextjs"]), ["typescript", "react", "nextjs"])
        with self.assertRaises(packlib.PackError):
            packlib.resolve(["nope"])


def copy_samples(p: Project, src: Path) -> None:
    for f in sorted(src.rglob("*")):
        if f.is_file():
            p.write(f"sample/{f.relative_to(src).as_posix()}", f.read_text())


class InstalledPacks(unittest.TestCase):
    """Each pack installs cleanly (with what it requires) and its ratchets catch its bad samples."""

    def test_each_pack_installs_and_its_ratchets_fire_only_on_bad_samples(self):
        for name in ALL:
            with self.subTest(pack=name):
                p = Project(packs=[name])
                try:
                    check = p.script("scripts/harness/check.py")
                    self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
                    self.assertIn(f"packs: ", check.stdout)
                    index = (p.root / ".agents/skills/README.md").read_text()
                    for skill in (packlib.available()[name]["dir"] / "skills").iterdir():
                        self.assertIn(f"`{skill.name}`", index)
                    lock = json.loads((p.root / ".agents/packs.lock.json").read_text())
                    self.assertEqual(sorted(lock["packs"]), sorted(packlib.resolve([name])))

                    d = packlib.available()[name]["dir"]
                    ids = [r.stem for r in (d / "ratchets").glob("*.json")]
                    if not ids:
                        continue
                    copy_samples(p, d / "samples/good")
                    good = p.script("scripts/harness/ratchet.py")
                    self.assertEqual(good.returncode, 0, f"good samples tripped a ratchet:\n{good.stderr}")
                    copy_samples(p, d / "samples/bad")
                    bad = p.script("scripts/harness/ratchet.py")
                    self.assertEqual(bad.returncode, 1)
                    for rid in ids:
                        self.assertIn(f"{rid}:", bad.stderr, f"no bad sample trips ratchet {rid}")
                finally:
                    p.close()


class Fragments(unittest.TestCase):
    def test_pack_mutation_tool_and_protected_paths_apply_without_editing_hubs(self):
        p = Project(packs=["typescript", "design"])
        try:
            self.assertTrue((p.root / ".agents/mutation.d/typescript.json").is_file())
            p.write("src/a.ts", "export const a = 1 > 0\n")
            res = p.script("scripts/harness/mutate.py", "src/a.ts")
            self.assertEqual(res.returncode, 77, "stryker isn't installed: blocked, not failed")
            self.assertIn("Stryker is not installed", res.stdout)
            event = json.dumps({"tool_name": "Edit", "cwd": str(p.root),
                                "tool_input": {"file_path": str(p.root / "docs/design/tokens.json")}})
            out = p.script(".agents/hooks/guard.py", stdin=event, env={"CLAUDE_PROJECT_DIR": str(p.root)}).stdout
            self.assertIn('"ask"', out)
            sel = p.json("scripts/harness/verify.py", "--plan", "src/a.ts")
            self.assertIn("ts-typecheck", {c["name"] for c in sel["checks"]})
        finally:
            p.close()


class ProjectName(unittest.TestCase):
    def test_pack_starter_files_name_the_project_however_the_pack_arrives(self):
        for first, later in ((["--pack", "design"], None), ([], ["--add-pack", "design"])):
            with self.subTest(later=later), tempfile.TemporaryDirectory() as tmp:
                run("git", "init", "-q", cwd=Path(tmp))
                for flags in (first, later):
                    if flags is not None:
                        res = run(sys.executable, str(WRIGHT / "install.py"), tmp, "--name", "Orders", *flags, cwd=WRIGHT)
                        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                text = (Path(tmp) / "docs/design/north-star.md").read_text()
                self.assertIn("finishes using Orders", text)


class Detect(unittest.TestCase):
    def test_detects_stacks_from_files_and_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "web").mkdir()
            (root / "web/package.json").write_text(json.dumps({"dependencies": {"next": "16", "react": "19"}}))
            (root / "web/tsconfig.json").write_text("{}")
            (root / "api").mkdir()
            (root / "api/Api.csproj").write_text('<Project><ItemGroup><PackageReference Include="Npgsql" /></ItemGroup></Project>')
            (root / "worker").mkdir()
            (root / "worker/pyproject.toml").write_text('[project]\nname = "w"\n')
            found = dict(packlib.detect(root))
            for name in ("nextjs", "react", "typescript", "dotnet", "python", "postgres"):
                self.assertIn(name, found)
            self.assertNotIn("vue", found)

    def test_a_compose_file_means_postgres_only_when_it_runs_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            compose = Path(tmp) / "docker-compose.yml"
            compose.write_text("services:\n  web:\n    image: nginx\n")
            self.assertNotIn("postgres", dict(packlib.detect(Path(tmp))))
            compose.write_text("services:\n  db:\n    image: postgres:17\n")
            self.assertIn("postgres", dict(packlib.detect(Path(tmp))))


class UpdateAndRemove(unittest.TestCase):
    def setUp(self):
        self.p = Project(packs=["react"])
        self.tmp = tempfile.TemporaryDirectory()
        self.packs = Path(self.tmp.name) / "packs"
        shutil.copytree(packlib.PACKS, self.packs)
        self.orig, packlib.PACKS = packlib.PACKS, self.packs

    def tearDown(self):
        packlib.PACKS = self.orig
        self.tmp.cleanup()
        self.p.close()

    def test_a_skill_dropped_from_a_pack_leaves_no_empty_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packlib.install(root, ["writing"])
            old = root / ".agents/skills/writing-old/SKILL.md"
            old.parent.mkdir(parents=True)
            old.write_text("x")
            lock = packlib.read_lock(root)
            lock["packs"]["writing"]["owned"][".agents/skills/writing-old/SKILL.md"] = packlib.digest(old)
            packlib.write_lock(root, lock)
            packlib.update(root)
            self.assertFalse(old.parent.exists())
            self.assertTrue((root / ".agents/skills/writing/SKILL.md").is_file())

    def test_update_keeps_local_edits_and_updates_the_rest(self):
        root = self.p.root
        edited = root / ".agents/skills/typescript/SKILL.md"
        edited.write_text(edited.read_text() + "\nLocal rule.\n")
        meta = json.loads((self.packs / "typescript/pack.json").read_text())
        (self.packs / "typescript/pack.json").write_text(json.dumps({**meta, "version": "1.1.0"}))
        (self.packs / "typescript/skills/typescript/SKILL.md").write_text(
            (self.packs / "typescript/skills/typescript/SKILL.md").read_text() + "\nNew upstream rule.\n")
        (self.packs / "react/skills/react/SKILL.md").write_text(
            (self.packs / "react/skills/react/SKILL.md").read_text() + "\nNew react rule.\n")
        (self.packs / "react/skills/react/extra.md").write_text("# Extra\n")
        report = "\n".join(packlib.update(root))
        self.assertIn("kept .agents/skills/typescript/SKILL.md (edited locally", report)
        self.assertIn("Local rule.", edited.read_text())
        self.assertNotIn("New upstream rule.", edited.read_text())
        self.assertIn("New react rule.", (root / ".agents/skills/react/SKILL.md").read_text())
        self.assertTrue((root / ".agents/skills/react/extra.md").is_file())
        lock = json.loads((root / ".agents/packs.lock.json").read_text())
        self.assertEqual(lock["packs"]["typescript"]["version"], "1.1.0")

    def test_remove_refuses_a_required_pack_and_keeps_seeds(self):
        with self.assertRaises(packlib.PackError):
            packlib.remove(self.p.root, "typescript")
        report = "\n".join(packlib.remove(self.p.root, "react"))
        self.assertFalse((self.p.root / ".agents/skills/react").exists() and
                         (self.p.root / ".agents/skills/react/SKILL.md").exists())
        self.assertIn("removed react", report)
        self.assertTrue((self.p.root / ".agents/ratchets/react-index-key.json").is_file(), "seeds stay")

    def test_installer_add_pack_on_an_existing_harness(self):
        res = run(sys.executable, str(WRIGHT / "install.py"), str(self.p.root), "--add-pack", "postgres", cwd=WRIGHT)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue((self.p.root / ".agents/skills/postgres/SKILL.md").is_file())
        self.assertIn("`postgres`", (self.p.root / ".agents/skills/README.md").read_text())


if __name__ == "__main__":
    unittest.main()
