"""Designer checks: computed contrast, board lint, copy rules."""
from __future__ import annotations

import json
import unittest

from helpers import Project

DESIGN = "scripts/design/check_design.py"


class Design(unittest.TestCase):
    def setUp(self):
        self.p = Project(packs=["design"])

    def tearDown(self):
        self.p.close()

    def test_installed_starter_passes(self):
        res = self.p.script(DESIGN)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_low_contrast_pair_fails_with_ratio(self):
        tokens_path = self.p.root / "docs/design/tokens.json"
        tokens = json.loads(tokens_path.read_text())
        tokens["colors"]["ink-muted"]["standard"] = "#A0A0A0"
        tokens_path.write_text(json.dumps(tokens))
        res = self.p.script(DESIGN)
        self.assertEqual(res.returncode, 1)
        self.assertIn("ink-muted #A0A0A0 on canvas", res.stderr)
        self.assertIn("needs 4.5:1", res.stderr)

    def test_board_lint_catches_off_token_color_tiny_text_and_copy(self):
        self.p.write("docs/design/boards/bad-suite.svg",
                     '<svg xmlns="http://www.w3.org/2000/svg"><g id="p">'
                     '<rect fill="#FF00FF"/><text font-size="9" fill="#1F2328">Oops! Click here</text>'
                     '</g></svg>')
        err = self.p.script(DESIGN).stderr
        self.assertIn("fill=#ff00ff is not a token color", err)
        self.assertIn("below the 12px floor", err)
        self.assertIn('"Oops"', err)
        self.assertIn('"Click here"', err)

    def test_journeys_board_needs_a_suite(self):
        self.p.write("docs/design/boards/lonely-journeys.svg",
                     '<svg xmlns="http://www.w3.org/2000/svg"><g id="a"/></svg>')
        self.assertIn("no matching lonely-suite.svg", self.p.script(DESIGN).stderr)

    def test_raw_colors_in_ui_source_are_ratcheted(self):
        self.p.write("src/ui/Button.tsx", "const c = 'var(--role-primary-fill)';\n")
        self.p.commit("ui")
        self.assertEqual(self.p.script("scripts/harness/ratchet.py").returncode, 0)
        self.p.write("src/ui/Button.tsx", "const c = '#ff0000';\n")
        self.assertIn("raw-colors", self.p.script("scripts/harness/ratchet.py").stderr)


if __name__ == "__main__":
    unittest.main()
