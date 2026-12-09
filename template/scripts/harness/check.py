#!/usr/bin/env python3
"""Harness self-check. Standard library only.

Checks that the agent harness stays loadable and honest:
  links     relative Markdown links and #anchors resolve
  imports   @imports in CLAUDE.md / GEMINI.md resolve
  shims     host entry files route to AGENTS.md and carry no policy
  skills    every .agents/skills/<dir>/SKILL.md has valid name/description
  index     the generated skills index matches skill frontmatter
  budget    the always-loaded set stays under the line budget
  guard     .agents/protected-paths parses
  config    .agents/features manifests, swarm.json, mutation.json and ratchets parse
  packs     files of installed packs exist (edits are noted: updates skip them)
  holes     no unfilled {{PLACEHOLDER}} tokens remain (skipped with --template).
            Unfilled setup alone exits 77 (blocked, "setup incomplete"), reported
            once per file; --setup lists every placeholder as a checklist.
  debug     (--diff only) no temporary [DEBUG-<hex>] probes in changed lines

Usage:
  python3 scripts/harness/check.py               # run all static checks
  python3 scripts/harness/check.py --write-index # regenerate the skills index
  python3 scripts/harness/check.py --diff [--base REF]
  python3 scripts/harness/check.py --template    # allow placeholders (Wright itself)
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

# Tune per project. Keep the always-loaded set small: it is paid every session.
ALWAYS_LOADED = ["AGENTS.md", ".agents/core/working-rules.md"]
ADAPTERS_GLOB = ".agents/adapters/*.md"
MAX_ALWAYS_LOADED_LINES = 200
MAX_SHIM_LINES = 12
SHIMS = ["CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md", ".kiro/steering/*.md"]
REQUIRED = ["AGENTS.md", "CLAUDE.md", ".agents/core/working-rules.md", ".agents/skills/README.md"]

SKILLS_DIR = ".agents/skills"
INDEX_BEGIN = "<!-- BEGIN:skills-index (generated: python3 scripts/harness/check.py --write-index) -->"
INDEX_END = "<!-- END:skills-index -->"
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PLACEHOLDER_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")
DEBUG_RE = re.compile(r"\[DEBUG-[0-9a-f]{4}\]")
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
FENCE_RE = re.compile(r"^(```|~~~).*?^\1", re.M | re.S)
CODE_RE = re.compile(r"`[^`\n]*`")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.notes: list[str] = []

    def error(self, check: str, msg: str) -> None:
        self.errors.append(f"[{check}] {msg}")

    def note(self, msg: str) -> None:
        self.notes.append(msg)


SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", "target", "vendor"}


def find_named(root: Path, names: tuple[str, ...]) -> set[Path]:
    """Files with these basenames anywhere in the repo (git-aware, skips vendored trees)."""
    try:
        out = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard", *[f"*{n}" for n in names]],
            cwd=root, capture_output=True, text=True, check=True,
        ).stdout
        return {root / p for p in out.splitlines() if Path(p).name in names}
    except (subprocess.CalledProcessError, FileNotFoundError):
        found: set[Path] = set()
        for n in names:
            found |= {p for p in root.rglob(n) if not SKIP_DIRS & set(p.relative_to(root).parts)}
        return found


def harness_markdown(root: Path) -> list[Path]:
    files = {root / p for p in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md")}
    files |= set((root / ".kiro/steering").glob("*.md"))
    files |= set((root / ".agents").rglob("*.md"))
    files |= find_named(root, ("AGENTS.md", "CLAUDE.md", "GEMINI.md"))
    return sorted(f for f in files if f.is_file())


def strip_code(text: str) -> str:
    return CODE_RE.sub("", FENCE_RE.sub("", COMMENT_RE.sub("", text)))


def slug(heading: str) -> str:
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    seen: dict[str, int] = {}
    out: set[str] = set()
    for line in FENCE_RE.sub("", path.read_text(encoding="utf-8")).splitlines():
        m = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", line)
        if not m:
            continue
        base = slug(re.sub(r"[`*_]", "", m.group(1)))
        n = seen.get(base, 0)
        seen[base] = n + 1
        out.add(base if n == 0 else f"{base}-{n}")
    return out


def check_links(root: Path, rep: Report) -> None:
    for md in harness_markdown(root):
        rel = md.relative_to(root)
        for target in LINK_RE.findall(strip_code(md.read_text(encoding="utf-8"))):
            if re.match(r"^(?:[a-z]+:|//)", target):
                continue
            path_part, _, anchor = target.partition("#")
            dest = md if not path_part else (md.parent / path_part)
            if not dest.exists():
                rep.error("links", f"{rel}: broken link -> {target}")
                continue
            if anchor and dest.is_file() and dest.suffix == ".md" and anchor not in anchors(dest):
                rep.error("links", f"{rel}: missing anchor -> {target}")


def check_imports(root: Path, rep: Report) -> None:
    for md in sorted(find_named(root, ("CLAUDE.md", "GEMINI.md"))):
        if not md.is_file():
            continue
        for line in md.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^@(\S+)\s*$", line.strip())
            if m and not (md.parent / m.group(1)).exists():
                rep.error("imports", f"{md.relative_to(root)}: unresolved import @{m.group(1)}")


def body_lines(text: str) -> list[str]:
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        text = text[end + 4:] if end != -1 else text
    return [entry for entry in text.splitlines() if entry.strip() and not entry.lstrip().startswith("#")]


def check_shims(root: Path, rep: Report) -> None:
    for pattern in SHIMS:
        for shim in root.glob(pattern):
            text = shim.read_text(encoding="utf-8")
            rel = shim.relative_to(root)
            if "AGENTS.md" not in text:
                rep.error("shims", f"{rel}: must route to AGENTS.md")
            n = len(body_lines(text))
            if n > MAX_SHIM_LINES:
                rep.error("shims", f"{rel}: {n} lines; shims carry routing only (max {MAX_SHIM_LINES})")


def parse_frontmatter(path: Path) -> dict[str, str] | None:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end == -1:
        return None
    data: dict[str, str] = {}
    key = None
    for line in text[4:end].splitlines():
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m:
            key, value = m.group(1), m.group(2).strip()
            if key in data:
                raise ValueError(f"duplicate key '{key}'")
            data[key] = "" if value in (">", "|", ">-", "|-") else value.strip("\"'")
        elif key and line.startswith((" ", "\t")):
            data[key] = (data[key] + " " + line.strip()).strip()
    return data


def load_skills(root: Path, rep: Report) -> list[tuple[str, str]]:
    skills: list[tuple[str, str]] = []
    base = root / SKILLS_DIR
    if not base.is_dir():
        return skills
    for d in sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
        rel = d.relative_to(root)
        skill_md = d / "SKILL.md"
        if not skill_md.is_file():
            rep.error("skills", f"{rel}: folder has no SKILL.md")
            continue
        try:
            fm = parse_frontmatter(skill_md)
        except ValueError as exc:
            rep.error("skills", f"{rel}/SKILL.md: {exc}")
            continue
        if fm is None:
            rep.error("skills", f"{rel}/SKILL.md: missing --- frontmatter")
            continue
        name, desc = fm.get("name", ""), fm.get("description", "")
        if name != d.name:
            rep.error("skills", f"{rel}/SKILL.md: name '{name}' must equal folder '{d.name}'")
        if not NAME_RE.match(name) or len(name) > 64:
            rep.error("skills", f"{rel}/SKILL.md: name must be kebab-case, <= 64 chars")
        if not desc:
            rep.error("skills", f"{rel}/SKILL.md: description is required (it is the trigger)")
        elif len(desc) > 1024:
            rep.error("skills", f"{rel}/SKILL.md: description is {len(desc)} chars (max 1024)")
        skills.append((d.name, desc))
    return skills


def render_index(skills: list[tuple[str, str]]) -> str:
    rows = ["| Skill | Use when (from frontmatter `description`) |", "| --- | --- |"]
    rows += [f"| [`{n}`]({n}/SKILL.md) | {d.replace('|', '/')} |" for n, d in skills]
    return "\n".join([INDEX_BEGIN, *rows, INDEX_END])


def check_index(root: Path, skills: list[tuple[str, str]], rep: Report, write: bool) -> None:
    readme = root / SKILLS_DIR / "README.md"
    if not readme.is_file():
        return
    text = readme.read_text(encoding="utf-8")
    start, end = text.find(INDEX_BEGIN), text.find(INDEX_END)
    if start == -1 or end == -1:
        rep.error("index", f"{readme.relative_to(root)}: missing generated index markers")
        return
    current = text[start:end + len(INDEX_END)]
    wanted = render_index(skills)
    if current == wanted:
        return
    if write:
        readme.write_text(text.replace(current, wanted), encoding="utf-8")
        rep.note("skills index regenerated")
    else:
        rep.error("index", "skills index is stale; run: python3 scripts/harness/check.py --write-index")


def check_budget(root: Path, rep: Report) -> None:
    def lines(p: Path) -> int:
        return len(p.read_text(encoding="utf-8").splitlines()) if p.is_file() else 0

    adapters = [lines(p) for p in root.glob(ADAPTERS_GLOB)]
    total = sum(lines(root / p) for p in ALWAYS_LOADED) + max(adapters, default=0)
    rep.note(f"always-loaded: {total}/{MAX_ALWAYS_LOADED_LINES} lines (core + largest adapter)")
    if total > MAX_ALWAYS_LOADED_LINES:
        rep.error("budget", f"always-loaded set is {total} lines (max {MAX_ALWAYS_LOADED_LINES}); move detail behind a load row or skill")


def check_guard(root: Path, rep: Report) -> None:
    path = root / ".agents/protected-paths"
    if not path.is_file():
        return
    for i, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split(None, 2)
        if len(parts) < 3 or parts[0] not in ("ask", "deny"):
            rep.error("guard", f".agents/protected-paths:{i}: expected '<ask|deny> <glob> <reason>'")


def check_config(root: Path, rep: Report) -> None:
    import json  # noqa: PLC0415
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import verify  # noqa: PLC0415
        verify.load_config(root)
    except ImportError:
        pass
    except Exception as exc:  # ConfigError or malformed JSON
        rep.error("config", f".agents/features: {exc}")
    for f in [root / ".agents/swarm.json", root / ".agents/mutation.json",
              *sorted((root / ".agents/mutation.d").glob("*.json")), *sorted((root / ".agents/ratchets").glob("*.json"))]:
        if f.is_file():
            try:
                json.loads(f.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                rep.error("config", f"{f.relative_to(root)}: {exc}")


def check_packs(root: Path, rep: Report) -> None:
    """Installed packs (.agents/packs.lock.json): owned files exist; local edits are noted."""
    import hashlib  # noqa: PLC0415
    import json  # noqa: PLC0415
    lock = root / ".agents/packs.lock.json"
    if not lock.is_file():
        return
    try:
        packs = json.loads(lock.read_text(encoding="utf-8")).get("packs", {})
    except json.JSONDecodeError as exc:
        rep.error("packs", f".agents/packs.lock.json: {exc}")
        return
    edited = []
    for name, info in packs.items():
        for rel, digest in info.get("owned", {}).items():
            f = root / rel
            if not f.is_file():
                rep.error("packs", f"{rel} (pack {name}) is missing; restore it with the Wright installer's --update-packs")
            elif hashlib.sha256(f.read_bytes()).hexdigest() != digest:
                edited.append(rel)
    if packs:
        versions = ", ".join(n + " " + str(i.get("version", "?")) for n, i in packs.items())
        rep.note(f"packs: {versions}"
                 + (f"; locally edited (updates skip them): {', '.join(edited)}" if edited else ""))


def check_placeholders(root: Path, rep: Report) -> None:
    files = harness_markdown(root) + [root / ".agents/protected-paths"]
    files += sorted((root / ".agents/features").glob("*.json"))
    for f in files:
        if not f.is_file():
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            for hole in PLACEHOLDER_RE.findall(line):
                rep.error("holes", f"{f.relative_to(root)}:{i}: fill or delete {hole}")


def check_debug(root: Path, base: str, rep: Report) -> None:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout

    try:
        diff = git("diff", "--no-color", "-U0", base, "--")
        untracked = git("ls-files", "--others", "--exclude-standard").splitlines()
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        rep.error("debug", f"git unavailable or bad base '{base}': {exc}")
        return
    current = "?"
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else line[4:]
        elif line.startswith("+") and DEBUG_RE.search(line):
            rep.error("debug", f"{current}: temporary probe left in: {line[1:].strip()[:80]}")
    for rel in untracked:
        p = root / rel
        try:
            if p.is_file() and DEBUG_RE.search(p.read_text(encoding="utf-8")):
                rep.error("debug", f"{rel}: temporary probe left in (untracked file)")
        except UnicodeDecodeError:
            continue


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument("--template", action="store_true", help="allow {{PLACEHOLDER}} tokens")
    ap.add_argument("--write-index", action="store_true", help="regenerate the skills index")
    ap.add_argument("--diff", action="store_true", help="also scan changed lines for [DEBUG-xxxx] probes")
    ap.add_argument("--base", default="HEAD", help="diff base for --diff (default HEAD)")
    ap.add_argument("--only", help="comma-separated checks to run, e.g. debug or holes")
    ap.add_argument("--setup", action="store_true", help="list every unfilled placeholder: the setup checklist")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    rep = Report()
    only = set(args.only.split(",")) if args.only else None
    if args.setup:
        only, args.template = {"holes"}, False

    def want(name: str) -> bool:
        return only is None or name in only

    if want("required"):
        for p in REQUIRED:
            if not (root / p).is_file():
                rep.error("required", f"missing {p}")
    for name, fn in (("links", check_links), ("imports", check_imports), ("shims", check_shims),
                     ("budget", check_budget), ("guard", check_guard), ("config", check_config),
                     ("packs", check_packs)):
        if want(name):
            fn(root, rep)
    if want("skills") or want("index"):
        check_index(root, load_skills(root, rep), rep, args.write_index)
    if want("holes") and not args.template:
        check_placeholders(root, rep)
    if args.diff and want("debug"):
        check_debug(root, args.base, rep)

    holes = [e for e in rep.errors if e.startswith("[holes]")]
    others = [e for e in rep.errors if not e.startswith("[holes]")]
    for n in rep.notes:
        print(f"note: {n}")
    for e in others + (holes if args.setup else []):
        print(f"error: {e}", file=sys.stderr)
    if holes and not args.setup:
        files = sorted({e.split("] ", 1)[1].split(":", 1)[0] for e in holes})
        print(f"setup incomplete: {len(holes)} placeholders in {', '.join(files)}. "
              "See them all: python3 scripts/harness/check.py --setup", file=sys.stderr)
    if others:
        print(f"harness check: failed ({len(others)} errors)")
        return 1
    if holes:
        print("harness check: blocked (setup incomplete)")
        return 77
    print("harness check: passed (0 errors)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
