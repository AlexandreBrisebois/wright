"""Fit a fresh install to the project: derive commands, try each check once, keep what works.

Only manifests the installer has just written are touched; a project's edits are never rewritten.
A lint or format check that fails on today's code is loosened or left out. A type check, build,
vet or test is always kept, and reported if it fails: dropping it would hide a real problem.
"""
from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import packs as packlib

FEATURES = ".agents/features"
BLOCKED = {77, 127}
PROBE_TIMEOUT = 600
LANGUAGE_PACKS = {".py": "python", ".ts": "typescript", ".tsx": "typescript", ".svelte": "typescript",
                  ".vue": "typescript", ".cs": "dotnet", ".go": "go"}
OTHER_SOURCE = {".rs", ".java", ".kt", ".swift", ".rb", ".php", ".js", ".jsx", ".c", ".cpp"}
HARNESS_DIRS = (".agents/", "scripts/harness/", "scripts/design/")
TOOL = "python3 scripts/harness/tool.py"
GO_COVERAGE_FLOOR = 70
PYTEST = "python3 -m pytest -x -q {tests}"
UNITTEST = "python3 -B -m unittest {tests}"
OPENSPEC = {
    "kind": "shared",
    "title": "Specifications",
    "summary": "Strict validation of canonical specs and active changes.",
    "paths": ["openspec/**"],
    "checks": {"openspec": {"run": f"{TOOL} openspec validate --all --strict --no-interactive", "timeout": 300}},
}


def source_files(target: Path) -> list[str]:
    return [f for f in packlib.project_files(target) if not f.startswith(HARNESS_DIRS)]


def uncovered(target: Path, packs: list[str]) -> list[str]:
    """Source extensions that no installed or requested pack brings checks for."""
    suffixes = {Path(f).suffix for f in source_files(target)}
    missing = {s for s in suffixes if s in LANGUAGE_PACKS and LANGUAGE_PACKS[s] not in packs}
    scripts_covered = "typescript" in packs
    missing |= {s for s in suffixes & OTHER_SOURCE if not (scripts_covered and s in (".js", ".jsx"))}
    return sorted(missing)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def runner(target: Path, folder: str) -> str:
    for base in (target / folder, target):
        if (base / "pnpm-lock.yaml").is_file():
            return "pnpm run" if folder == "." else f"pnpm --dir {shlex.quote(folder)} run"
        if (base / "yarn.lock").is_file():
            return "yarn run" if folder == "." else f"yarn --cwd {shlex.quote(folder)} run"
    return "npm run" if folder == "." else f"npm --prefix {shlex.quote(folder)} run"


def node_packages(target: Path, files: list[str]) -> list[tuple[str, dict]]:
    out = []
    for f in files:
        if f.rsplit("/", 1)[-1] != "package.json":
            continue
        folder = f.rsplit("/", 1)[0] if "/" in f else "."
        try:
            data = load(target / f)
        except (OSError, ValueError):
            continue
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        prefix = "" if folder == "." else folder + "/"
        if "typescript" in deps or prefix + "tsconfig.json" in files:
            out.append((folder, data))
    return out


def derive_typescript(target: Path, manifest: dict, files: list[str]) -> None:
    packages = node_packages(target, files)
    if not packages:
        return
    checks, paths = {}, []
    for folder, data in packages:
        scripts = data.get("scripts", {})
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        suffix = "" if len(packages) == 1 else "-" + (folder.replace("/", "-") if folder != "." else "root")
        within = "" if folder == "." else f"--in {shlex.quote(folder)} "
        run = runner(target, folder)
        typecheck = next((s for s in ("typecheck", "type-check", "check-types", "check") if s in scripts), None)
        checks["ts-typecheck" + suffix] = {
            "run": f"{run} {typecheck}" if typecheck else f"{TOOL} {within}tsc --noEmit", "timeout": 900}
        if "lint" in scripts:
            checks["ts-lint" + suffix] = {"run": f"{run} lint", "timeout": 600}
        elif "eslint" in deps:
            checks["ts-lint" + suffix] = {"run": f"{TOOL} {within}eslint {{paths}}", "timeout": 600}
        if "test" in scripts:
            checks["ts-unit" + suffix] = {"run": f"{run} test", "timeout": 1200}
        elif "vitest" in deps:
            checks["ts-unit" + suffix] = {"run": f"{TOOL} {within}vitest related --run {{paths}}", "timeout": 1200}
        prefix = "" if folder == "." else folder + "/"
        kinds = ["ts", "tsx", "mts", "cts"] + [k for k in ("svelte", "vue") if k in deps]
        paths += [f"{prefix}**/*.{k}" for k in kinds] + [f"{prefix}package.json"]
    manifest["checks"], manifest["paths"] = checks, paths
    manifest.pop("run", None)


def derive_dotnet(target: Path, manifest: dict, files: list[str]) -> None:
    solutions = sorted((f for f in files if f.endswith((".sln", ".slnx"))), key=lambda f: (f.count("/"), f))
    if solutions and (len(solutions) == 1 or solutions[0].count("/") < solutions[1].count("/")):
        solution = shlex.quote(solutions[0])
        for name, spec in manifest["checks"].items():
            verb = name.removeprefix("dotnet-")
            spec["run"] = spec["run"].replace(f"dotnet {verb}", f"dotnet {verb} {solution}")
        manifest["paths"].append(solutions[0])


def derive_go(target: Path, manifest: dict, files: list[str]) -> None:
    modules = [f.rsplit("/", 1)[0] if "/" in f else "." for f in files if f.rsplit("/", 1)[-1] == "go.mod"]
    if not modules or modules == ["."]:
        return
    base = {n: s for n, s in manifest["checks"].items() if n != "go-format"}
    checks = {"go-format": manifest["checks"]["go-format"]}
    for folder in modules:
        suffix = "" if len(modules) == 1 else "-" + (folder.replace("/", "-") if folder != "." else "root")
        within = "" if folder == "." else f"--in {shlex.quote(folder)} "
        for name, spec in base.items():
            checks[name + suffix] = {**spec, "run": spec["run"].replace("tool.py ", f"tool.py {within}")}
    manifest["checks"] = checks
    manifest.pop("run", None)


DERIVE = {"typescript": derive_typescript, "dotnet": derive_dotnet, "go": derive_go}


def looser(name: str, command: str) -> str | None:
    """A weaker form of a strictness check, for code that never met the strict one."""
    if name.startswith("dotnet-build") and " -warnaserror" in command:
        return command.replace(" -warnaserror", "")
    if name.startswith("dotnet-format") and "dotnet format " in command:
        return command.replace("dotnet format ", "dotnet format style ")
    return None


def attempt(target: Path, command: str, paths: list[str], timeout: int) -> int | None:
    """Exit code of one check, 78 if it has no file to run on, None on timeout."""
    if "{paths}" in command:
        matching = [f for f in source_files(target) if any(packlib.glob_match(f, g) for g in paths)][:100]
        if not matching:
            return 78
        command = command.replace("{paths}", " ".join(shlex.quote(f) for f in matching))
    try:
        return subprocess.run(command, shell=True, cwd=target, timeout=min(timeout, PROBE_TIMEOUT),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    except subprocess.TimeoutExpired:
        return None


def probe(target: Path, pack: str, manifest: dict) -> list[str]:
    report = []
    for name, spec in list(manifest["checks"].items()):
        print(f"  trying {name}: {spec['run']}", flush=True)
        code = attempt(target, spec["run"], manifest["paths"], spec.get("timeout", PROBE_TIMEOUT))
        if name.startswith("go-race") and code not in (0, 78):
            del manifest["checks"][name]
            report.append(f"  {name}: left out, it does not pass here (it needs cgo and more time than plain tests)."
                          f" To adopt it, fix that and add: {spec['run']}")
            continue
        if code in (0, 78):
            report.append(f"  {name}: passes" if code == 0 else f"  {name}: kept, nothing to try it on yet")
            continue
        if code is None:
            report.append(f"  {name}: kept, not finished within {PROBE_TIMEOUT}s")
            continue
        if code in BLOCKED:
            report.append(f"  {name}: kept, BLOCKED (a tool is missing): {spec['run']}")
            continue
        weaker = looser(name, spec["run"])
        if weaker and attempt(target, weaker, manifest["paths"], spec.get("timeout", PROBE_TIMEOUT)) == 0:
            spec["run"] = weaker
            report.append(f"  {name}: loosened to `{weaker}`; the strict form fails on today's code")
        elif "lint" in name or "format" in name:
            del manifest["checks"][name]
            if "run" in manifest:
                manifest["run"] = [c for c in manifest["run"] if c != name]
            report.append(f"  {name}: left out, fails on today's code: {spec['run']}")
        else:
            report.append(f"  {name}: FAILS today (exit {code}), kept: {spec['run']}")
    return report


def prune_mutation(target: Path, name: str) -> list[str]:
    """Drop a pack's mutation tool that is not installed, so edits are not blocked on it."""
    fragment = target / f".agents/mutation.d/{name}.json"
    source = packlib.PACKS / name / "mutation.json"
    if not fragment.is_file() or not source.is_file() or load(fragment) != load(source):
        return []
    for tool in load(fragment).get("tools", []):
        command = tool.get("probe")
        if not command:
            words = tool["run"].split("{")[0].split()
            end = next((i for i, w in enumerate(words) if w.endswith("stryker")), None)
            if end is None:
                continue
            command = " ".join(words[:end + 1]) + " --version"
        try:
            code = subprocess.run(command, shell=True, cwd=target, timeout=60,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        except subprocess.TimeoutExpired:
            return []
        if code in BLOCKED:
            fragment.unlink()
            return [f"  mutation testing is off for {name}: its tool is not installed. To turn it on, install it"
                    f" and copy {source} to .agents/mutation.d/{name}.json"]
    return []


def fit(target: Path, seeded: dict[str, str], run_checks: bool) -> list[str]:
    """seeded: {pack: manifest path} for manifests written by this run."""
    report, files = [], packlib.project_files(target)
    for name, rel in seeded.items():
        path = target / rel
        manifest = load(path)
        if name in DERIVE:
            DERIVE[name](target, manifest, files)
        if name == "go":
            count_go_coverage(target)
            if not run_checks:
                manifest["checks"] = {k: v for k, v in manifest["checks"].items() if not k.startswith("go-race")}
        save(path, manifest)
        if run_checks:
            print(f"checking the {name} commands against this project", flush=True)
            report += probe(target, name, manifest)
            save(path, manifest)
    return report


def count_go_coverage(target: Path) -> None:
    """Go tests are named for behavior: let the CRAP gate count measured coverage too."""
    path = target / ".agents/swarm.json"
    if path.is_file():
        data = load(path)
        data.setdefault("thresholds", {}).setdefault("go_coverage", GO_COVERAGE_FLOOR)
        save(path, data)


def has_pytest(target: Path) -> bool:
    """pytest is declared, configured or importable by the project's Python."""
    files = packlib.project_files(target)
    if "pytest" in packlib.dependencies(target, files):
        return True
    if any(f.rsplit("/", 1)[-1] in ("conftest.py", "pytest.ini") for f in files):
        return True
    venv = target / ".venv/bin/python"
    python = shlex.quote(str(venv)) if venv.exists() else "python3"
    return attempt(target, f'{python} -c "import pytest"', [], 60) == 0


def fit_python_runner(target: Path) -> None:
    """The built-in mutator ships with pytest; without it, run the standard library's runner."""
    path = target / ".agents/mutation.json"
    if path.is_file() and load(path).get("python", {}).get("test") == PYTEST and not has_pytest(target):
        path.write_text(path.read_text(encoding="utf-8").replace(PYTEST, UNITTEST), encoding="utf-8")


def fit_openspec(target: Path) -> None:
    """Validate specifications with every change to them, in projects that use OpenSpec."""
    path = target / FEATURES / "openspec.json"
    if (target / "openspec").is_dir() and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        save(path, OPENSPEC)


def setup_command(target: Path, files: list[str]) -> str | None:
    for taskfile in ("Taskfile.yml", "Taskfile.yaml"):
        if (target / taskfile).is_file() and "\n  setup:" in (target / taskfile).read_text(encoding="utf-8"):
            return "task setup"
    steps = []
    if "requirements-dev.txt" in files or "requirements.txt" in files:
        req = "requirements-dev.txt" if "requirements-dev.txt" in files else "requirements.txt"
        steps.append(f"python3 -m venv .venv && .venv/bin/pip install -r {req}")
    elif "uv.lock" in files:
        steps.append("uv sync")
    if "go.mod" in files:
        steps.append("go mod download")
    steps += [f"{runner(target, folder).removesuffix(' run')} install" for folder, _ in node_packages(target, files)]
    solutions = [f for f in files if f.endswith((".sln", ".slnx")) and "/" not in f]
    if solutions:
        steps.append(f"dotnet restore {shlex.quote(solutions[0])}")
    return " && ".join(steps) or None


def focused_command(target: Path, files: list[str]) -> str | None:
    suffixes = {Path(f).suffix for f in source_files(target)}
    commands = []
    if ".go" in suffixes:
        commands.append("go test ./<package> -run '<TestName>' -count=1")
    if ".cs" in suffixes:
        commands.append("dotnet test --filter <ClassName>")
    if ".py" in suffixes:
        commands.append(".venv/bin/pytest -q <test file>")
    commands += [f"{runner(target, folder)} test" for folder, data in node_packages(target, files)
                 if "test" in data.get("scripts", {})]
    return " · ".join(commands) or None


def answers(target: Path, purpose: str | None, users: str | None, contracts: str | None) -> dict[str, str]:
    """Values for AGENTS.md: what the person said, else what the project shows. Unknowns stay blank."""
    files = packlib.project_files(target)
    if not contracts and any(f.startswith("openspec/specs/") for f in files):
        contracts = "`openspec/specs/` and the delta specs of the active change in `openspec/changes/`"
    found = {"ONE_LINE_PURPOSE": purpose, "WHO_USES_IT_AND_UNDER_WHAT_CONDITIONS": users, "CONTRACT_PATHS": contracts,
             "SETUP_COMMAND": setup_command(target, files), "FOCUSED_TEST_COMMAND": focused_command(target, files)}
    return {key: value for key, value in found.items() if value}


if __name__ == "__main__":
    sys.exit("run `wright` or install.py")
