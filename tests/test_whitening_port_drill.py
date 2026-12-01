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

    def test_declared_constants(self):
        import whitening_port_drill as D
        self.assertEqual(D.MARGIN, 0.05)
        self.assertEqual(D.BASE, 1251)
        self.assertEqual(D.SEEDS, 60)


if __name__ == "__main__":
    unittest.main()
