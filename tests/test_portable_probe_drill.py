#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""P123 known-shift drill helpers — skipped without numpy (the card tests are stdlib)."""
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
    def test_clopper_pearson_known_interval(self):
        import portable_probe_drill as D
        lo, hi = D.clopper_pearson(2, 10)
        self.assertAlmostEqual(lo, 0.02521072635101164, places=6)
        self.assertAlmostEqual(hi, 0.5560954623076467, places=4)

    def test_metrics_do_not_count_unscored_as_negatives(self):
        import numpy as np
        import portable_probe_drill as D
        scores = np.array([2.0, 0.0, 0.0, 2.0])
        y = np.array([1, 1, 0, 1])
        scored = np.array([True, True, True, False])
        official = D.metrics(scores, y, threshold=1.0, scored=scored)
        self.assertEqual(official["n_scored"], 3)
        self.assertEqual(official["coverage"], 0.75)
        self.assertEqual(official["recall"], 0.5)
        self.assertFalse(official["unscored_counted_as_negatives"])
        trap = D.wrong_metrics_unscored_as_negative(scores, y, 1.0, scored)
        self.assertTrue(trap["unscored_counted_as_negatives"])
        self.assertAlmostEqual(trap["recall"], 1 / 3)
        self.assertGreater(official["recall"], trap["recall"])


if __name__ == "__main__":
    unittest.main()
