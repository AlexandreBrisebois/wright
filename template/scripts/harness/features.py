"""Feature manifests: one file per feature (or shared domain) in .agents/features/.

A manifest is the single place a domain declares what it owns and how it is
verified. verify.py, feature_map.py, swarm_audit.py --workers and
lease.py claim --feature all read it, so adding a feature never edits a hub.

  {
    "kind": "feature",                      # or "shared" (cross-cutting checks, infra)
    "title": "Saved list",
    "journey": "Collect and reuse recipes", # groups features in the map
    "summary": "Let people keep recipes they want to cook again.",
    "spec": ["specs/saved-list.md"],         # approved intent (review-spec reads it)
    "entry": ["src/ui/saved/SavedPage.tsx", "src/api/saved/routes.py"],
    "paths": ["src/ui/saved/**", "src/api/saved/**"],   # owned source (disjoint across features)
    "exclude": ["src/ui/saved/generated/**"],           # optional: carve paths out of "paths"
    "tests": ["tests/saved/**", "e2e/saved.spec.ts"],
    "checks": {"saved-unit": {"run": "pytest {paths}", "timeout": 600}},
    "run": ["saved-unit", "lint"],          # checks selected when paths/tests change (default: own checks)
    "always": []                            # checks selected on ANY change (shared manifests only)
  }
"""
from __future__ import annotations

import json
from pathlib import Path

FEATURES_DIR = ".agents/features"
KINDS = ("feature", "shared")


class ConfigError(ValueError):
    pass


def as_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return list(value)
    raise ConfigError(f"expected a string or a list of strings, got {type(value).__name__}")


def load(root: Path) -> list[dict]:
    """All manifests, validated for shape; ids are file stems."""
    manifests: list[dict] = []
    folder = root / FEATURES_DIR
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{path.name}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError(f"{path.name}: a manifest is a JSON object")
        kind = data.get("kind", "feature")
        if kind not in KINDS:
            raise ConfigError(f"{path.name}: kind must be one of {KINDS}")
        if kind == "feature" and not data.get("title"):
            raise ConfigError(f"{path.name}: a feature needs a 'title'")
        for key in ("spec", "entry", "paths", "tests", "run", "always", "exclude"):
            data[key] = as_list(data.get(key))
        data["checks"] = data.get("checks") or {}
        data["id"], data["kind"], data["_file"] = path.stem, kind, path.name
        manifests.append(data)
    return manifests


def checks_and_classes(manifests: list[dict]) -> tuple[dict, list[dict]]:
    """Flatten manifests into verify.py's check registry and selection classes."""
    checks: dict[str, dict] = {}
    for m in manifests:
        for name, spec in m["checks"].items():
            if name in checks:
                raise ConfigError(f"{m['_file']}: check '{name}' is already defined in {checks[name]['_from']}")
            if not isinstance(spec, dict) or not spec.get("run"):
                raise ConfigError(f"{m['_file']}: check '{name}' needs a 'run' command")
            checks[name] = {**spec, "_from": m["_file"]}
    classes: list[dict] = []
    for m in manifests:
        selected = m["run"] or list(m["checks"])
        if m["paths"] or m["tests"]:
            classes.append({"name": m["id"], "paths": m["paths"] + m["tests"], "exclude": m["exclude"], "checks": selected,
                            "kind": m["kind"], "_from": m["_file"]})
        if m["always"]:
            classes.append({"name": m["id"], "always": True, "checks": m["always"], "kind": m["kind"], "_from": m["_file"]})
    for cls in classes:
        for name in cls["checks"]:
            if name not in checks:
                raise ConfigError(f"{cls['_from']}: uses unknown check '{name}'")
    return checks, classes


def feature(manifests: list[dict], fid: str) -> dict:
    for m in manifests:
        if m["id"] == fid:
            return m
    raise ConfigError(f"no feature manifest .agents/features/{fid}.json")
