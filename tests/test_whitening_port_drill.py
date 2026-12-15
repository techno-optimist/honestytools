#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""P125 whitening-port drill helpers — skipped without numpy (the card tests are stdlib)."""
from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

try:
    import numpy  # noqa: F401
    HAVE_NP = True
except ImportError:
    HAVE_NP = False


@unittest.skipUnless(HAVE_NP, "numpy is a drill-only dependency")
class TestDrillHelpers(unittest.TestCase):
    def test_margin_tally_and_verdict(self):
        import whitening_port_drill as D
        # below / at / above a 0.05 bar
        tally = D.margin_tally([0.0076, 0.0103, 0.1392, -0.06, 0.05], margin=0.05)
        self.assertEqual(tally, {"better": 2, "no_different": 2, "worse": 1})
        self.assertEqual(D.verdict_from_gain(0.0076), "no different")
        self.assertEqual(D.verdict_from_gain(0.05), "better")
        self.assertEqual(D.verdict_from_gain(-0.05), "worse")

    def test_label_paired_perm_stays_inside_each_label(self):
        import numpy as np
        import whitening_port_drill as D
        y = np.array([0, 1, 1, 0, 1, 0, 0, 1, 1, 0])
        perm = D.label_paired_perm(np.random.default_rng(5), y)
        self.assertEqual(sorted(perm.tolist()), list(range(len(y))))
        self.assertTrue((y[perm] == y).all())
        self.assertFalse((perm == np.arange(len(y))).all())

    def test_transport_reading_uses_the_declared_margin(self):
        import whitening_port_drill as D
        self.assertTrue(D.transport_reading(0.05)["read_as_transport"])
        low = D.transport_reading(0.0499)
        self.assertFalse(low["read_as_transport"])
        self.assertEqual(
            low["reading"],
            "probe carries, but a map with no item pairing carries it as well here",
        )
        self.assertFalse(D.transport_reading(-0.2)["read_as_transport"])

    def test_p125_figures_reproduce_and_label_paired_rows_are_printed(self):
        import json
        import os
        import whitening_port_drill as D
        res, _ = D.run_drill()
        with open(os.path.join(HERE, "fixtures", "tool12_p125_floor_vs_question_drill_20261130.json"), encoding="utf-8") as f:
            old = json.load(f)
        for w, ow in old["worlds"].items():
            nw = res["worlds"][w]
            for arm in ("plain", "whitened", "samespec", "floor"):
                self.assertEqual(nw[arm], ow[arm])
            self.assertEqual(nw["tally_with_margin"]["whitened_vs_plain"], ow["tally_with_margin"]["whitened_vs_plain"])
            self.assertEqual(nw["mean_auroc_gain_whitened_minus_plain"], ow["mean_auroc_gain_whitened_minus_plain"])
            for arm in ("label_paired", "label_paired_plain"):
                self.assertIn("auroc", nw[arm])
                self.assertIn("r2", nw[arm])
            self.assertIn("whitened", nw["item_level_transport"])
        self.assertEqual(res["transport_margin"]["minimum"], 0.05)

    def test_declared_constants(self):
        import whitening_port_drill as D
        self.assertEqual(D.MARGIN, 0.05)
        self.assertEqual(D.BASE, 1251)
        self.assertEqual(D.SEEDS, 60)


if __name__ == "__main__":
    unittest.main()
