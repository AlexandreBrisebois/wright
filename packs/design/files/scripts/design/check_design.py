#!/usr/bin/env python3
"""Design checks: computed contrast, board lint, copy rules. Standard library only.

  check_design.py                 check tokens, every board, and the north star
  check_design.py --boards a.svg  check only these boards
  check_design.py --contrast      print the contrast table for every declared pair

tokens   every pair in docs/design/tokens.json meets its mode's target ratio
boards   docs/design/boards/*.svg use only token colors, keep font sizes at or
         above the floor, have panel ids, and pass the copy rules
copy     banned phrases from docs/design/copy-rules.json (boards and --copy files)
holes    docs/design/north-star.md has no unfilled {{PLACEHOLDER}}
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESIGN = "docs/design"
NEUTRAL = {"none", "transparent", "currentcolor", "inherit"}
COLOR_ATTRS = ("fill", "stroke", "stop-color", "flood-color", "color")
HOLE_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")


def hex_rgb(value: str) -> tuple[float, float, float]:
    h = value.strip().lstrip("#")
    if len(h) in (3, 4):
        h = "".join(c * 2 for c in h[:3])
    h = h[:6]
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def luminance(value: str) -> float:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in hex_rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def load_tokens(root: Path) -> dict:
    return json.loads((root / DESIGN / "tokens.json").read_text(encoding="utf-8"))


def check_tokens(tokens: dict, errors: list[str], show: bool) -> None:
    colors, modes, targets = tokens["colors"], tokens["modes"], tokens["targets"]
    for pair in tokens.get("pairs", []):
        fg, bg, kind = pair["fg"], pair["bg"], pair.get("kind", "text")
        for mode, level in modes.items():
            try:
                a, b = colors[fg][mode], colors[bg][mode]
            except KeyError as exc:
                errors.append(f"[tokens] pair {fg} on {bg}: no value for {exc} in mode '{mode}'")
                continue
            ratio, need = contrast(a, b), targets[level][kind]
            if show:
                print(f"{mode:<14} {fg:>16} on {bg:<14} {ratio:5.2f}:1  need {need}:1  ({kind})")
            if ratio + 1e-9 < need:
                errors.append(f"[tokens] {mode}: {fg} {a} on {bg} {b} is {ratio:.2f}:1; {kind} needs {need}:1")


def style_props(el: ET.Element) -> dict[str, str]:
    props = {k: v for k, v in el.attrib.items()}
    for decl in el.attrib.get("style", "").split(";"):
        if ":" in decl:
            k, v = decl.split(":", 1)
            props[k.strip()] = v.strip()
    return props


def check_board(path: Path, tokens: dict, rules: list[dict], errors: list[str]) -> None:
    rel = path.as_posix()
    allowed = {v.lower() for c in tokens["colors"].values() for v in c.values()}
    allowed |= {v.lower() for v in tokens.get("board_extras", [])}
    floor = tokens["type"]["min_px"]
    try:
        tree = ET.parse(path)
    except ET.ParseError as exc:
        errors.append(f"[boards] {rel}: not valid SVG: {exc}")
        return
    ids, texts = 0, []
    for el in tree.iter():
        tag = el.tag.split("}")[-1]
        props = style_props(el)
        if tag == "g" and el.get("id"):
            ids += 1
        for attr in COLOR_ATTRS:
            v = props.get(attr, "").strip().lower()
            if v and v not in NEUTRAL and not v.startswith("url(") and v not in allowed:
                errors.append(f"[boards] {rel}: {attr}={v} is not a token color")
        size = props.get("font-size")
        if size:
            m = re.match(r"([\d.]+)\s*(px)?$", size)
            if m and float(m.group(1)) < floor:
                errors.append(f"[boards] {rel}: font-size {size} is below the {floor}px floor")
        if tag in ("text", "tspan") and el.text and el.text.strip():
            texts.append(el.text.strip())
    if ids == 0:
        errors.append(f"[boards] {rel}: label each panel with <g id=\"...\"> so specs can cite it")
    check_copy(rel, "\n".join(texts), rules, errors)
    if path.name.endswith("-journeys.svg"):
        suite = path.with_name(path.name.replace("-journeys.svg", "-suite.svg"))
        if not suite.exists():
            errors.append(f"[boards] {rel}: journeys board has no matching {suite.name}")


def check_copy(rel: str, text: str, rules: list[dict], errors: list[str]) -> None:
    for rule in rules:
        for m in re.finditer(rule["pattern"], text, flags=re.I | re.M):
            errors.append(f"[copy] {rel}: \"{m.group(0)}\": {rule['reason']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--boards", nargs="*", type=Path)
    ap.add_argument("--copy", nargs="*", type=Path, default=[], help="other files to check against copy rules (locales)")
    ap.add_argument("--contrast", action="store_true", help="print the contrast table")
    ap.add_argument("--template", action="store_true", help="allow placeholders (Wright itself)")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    errors: list[str] = []

    tokens = load_tokens(root)
    rules_path = root / DESIGN / "copy-rules.json"
    rules = json.loads(rules_path.read_text(encoding="utf-8")).get("banned", []) if rules_path.is_file() else []
    check_tokens(tokens, errors, args.contrast)
    boards = args.boards if args.boards else sorted((root / DESIGN / "boards").glob("*.svg"))
    for b in boards:
        check_board(b if b.is_absolute() else root / b, tokens, rules, errors)
    for f in args.copy:
        p = f if f.is_absolute() else root / f
        check_copy(f.as_posix(), p.read_text(encoding="utf-8"), rules, errors)
    star = root / DESIGN / "north-star.md"
    if star.is_file() and not args.template:
        for i, line in enumerate(star.read_text(encoding="utf-8").splitlines(), 1):
            for hole in HOLE_RE.findall(line):
                errors.append(f"[holes] {DESIGN}/north-star.md:{i}: fill or delete {hole}")

    holes = [e for e in errors if e.startswith("[holes]")]
    others = [e for e in errors if not e.startswith("[holes]")]
    for e in others:
        print(f"error: {e}", file=sys.stderr)
    if holes:
        print(f"setup incomplete: {len(holes)} placeholders in {DESIGN}/north-star.md "
              "(the designer skill's step 1 fills them with you)", file=sys.stderr)
    if others:
        print(f"design check: failed ({len(boards)} boards, {len(others)} errors)")
        return 1
    if holes:
        print("design check: blocked (setup incomplete)")
        return 77
    print(f"design check: passed ({len(boards)} boards, 0 errors)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
