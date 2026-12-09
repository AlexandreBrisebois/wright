"""CRAP change risk: direct-test detection, the gate, the ratchet, and placement."""
from __future__ import annotations

import json
import unittest

from helpers import Project

CRAP = "scripts/harness/crap.py"
BRANCHY = "".join(f"def f{i}(x):\n    if x > {i} and x < {i + 9}:\n        return {i}\n" for i in range(40))


class DirectTests(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.write("src/billing/orders.py", BRANCHY)
        self.p.commit("orders")

    def tearDown(self):
        self.p.close()

    def gate(self, *paths):
        return self.p.script(CRAP, "--gate", *paths)

    def test_untested_branchy_module_fails_with_guidance(self):
        res = self.gate("src/billing/orders.py")
        self.assertEqual(res.returncode, 1)
        self.assertIn("no direct test", res.stderr)
        self.assertIn("Pin its current behavior", res.stderr)

    def test_test_named_after_module_counts(self):
        for name in ("tests/test_orders.py", "src/billing/orders.voting.test.py", "tests/orders_spec.py"):
            with self.subTest(name=name):
                p = self.p.write(name, "def test_x():\n    assert True\n")
                self.assertEqual(self.gate("src/billing/orders.py").returncode, 0)
                p.unlink()

    def test_import_by_path_counts_but_a_mere_mention_does_not(self):
        self.p.write("tests/test_checkout.py", "# talks about orders a lot\nORDERS = 'orders'\n")
        self.assertEqual(self.gate("src/billing/orders.py").returncode, 1)
        self.p.write("tests/test_checkout.py", "from src.billing.orders import f1\n")
        self.assertEqual(self.gate("src/billing/orders.py").returncode, 0)

    def test_generic_names_need_a_nearby_test(self):
        self.p.write("src/billing/utils.py", BRANCHY)
        self.p.write("src/other/utils.test.py", "x\n")
        self.assertEqual(self.gate("src/billing/utils.py").returncode, 1)
        self.p.write("src/billing/tests/test_utils.py", "x\n")
        self.assertEqual(self.gate("src/billing/utils.py").returncode, 0)

    def test_typed_languages_accept_a_type_reference(self):
        cs = "".join(f"if (x == {i} && y) {{ return {i}; }}\n" for i in range(40))
        self.p.write("src/Billing/InvoiceCalculator.cs", f"public class InvoiceCalculator {{\n{cs}}}\n")
        self.assertEqual(self.gate("src/Billing/InvoiceCalculator.cs").returncode, 1)
        self.p.write("tests/Billing/BillingFlowTests.cs", "var calc = new InvoiceCalculator();\n")
        self.assertEqual(self.gate("src/Billing/InvoiceCalculator.cs").returncode, 0)

    def test_test_support_code_is_exempt(self):
        self.p.write("tests/e2e/mock-api/routes.py", BRANCHY)
        self.assertEqual(self.gate("tests/e2e/mock-api/routes.py").returncode, 0)

    def test_verify_runs_the_gate_on_changed_files(self):
        self.p.write("src/billing/orders.py", BRANCHY + "# edit\n")
        sel = self.p.json("scripts/harness/verify.py", "--plan")
        gate = next(c for c in sel["checks"] if c["name"] == "crap-gate")
        self.assertIn("src/billing/orders.py", gate["command"])


class CrapRatchet(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.write("src/legacy.py", BRANCHY)
        rule = self.p.root / ".agents/ratchets/crap-risk.json"
        rule.write_text(json.dumps({**json.loads(rule.read_text()), "baseline": None}))
        self.assertEqual(self.p.script("scripts/harness/ratchet.py", "--init").returncode, 0)

    def tearDown(self):
        self.p.close()

    def test_legacy_frozen_new_risk_fails_pinning_retires(self):
        self.assertEqual(self.p.script("scripts/harness/ratchet.py").returncode, 0)
        self.p.write("src/fresh.py", BRANCHY)
        self.assertIn("crap-risk: src/fresh.py", self.p.script("scripts/harness/ratchet.py").stderr)
        (self.p.root / "src/fresh.py").unlink()
        self.p.write("tests/test_legacy.py", "from src.legacy import f1\n")
        self.assertIn("--tighten", self.p.script("scripts/harness/ratchet.py").stdout)
        self.p.script("scripts/harness/ratchet.py", "--tighten")
        rule = json.loads((self.p.root / ".agents/ratchets/crap-risk.json").read_text())
        self.assertEqual(rule["baseline"], {})


class Placement(unittest.TestCase):
    def test_placement_lists_modules_to_pin_first(self):
        p = Project()
        try:
            p.write("src/legacy.py", BRANCHY)
            p.commit("legacy")
            res = p.script("scripts/harness/swarm_audit.py", "--workers", "a:src/legacy.py")
            self.assertIn("pin with direct tests before fan-out: src/legacy.py", res.stdout)
        finally:
            p.close()


if __name__ == "__main__":
    unittest.main()
