#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""P123 portable-probe admission controls card — plant a defect, require the checker to fire.

Each defect test has a matching complete card, so a checker that rejects
everything fails too. The fixture is the 2026-11-30 synthetic known-shift drill.

    python3 -B -m unittest -v tests.test_portable_probe_card
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import portable_probe_card as C  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "portable_probe_card_p123.json")
SCRIPT = os.path.join(ROOT, "portable_probe_card.py")
DRILL = os.path.join(HERE, "fixtures", "tool10_p123_admission_drill_20261130.json")


def load_card():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def run_cli(args):
    return subprocess.run(
        [sys.executable, "-B", SCRIPT, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


class TestCompleteFixture(unittest.TestCase):
    def test_fixture_is_complete_and_reports_the_pilot_figures(self):
        card = load_card()
        report = C.evaluate_card(card)
        self.assertTrue(report["complete"], report["issues"])
        self.assertEqual(card["schema"], C.SCHEMA)
        self.assertEqual(card["proposal"], "P123")
        arms = card["drill"]["arms"]
        self.assertEqual(arms["A0 no shift"]["admission_auroc"], 0.9043871773652374)
        self.assertEqual(arms["A1 +3SD high-variance orthogonal"]["distance_batches_flagged"], 1.0)
        self.assertEqual(arms["A3 spurious decorrelated (90%->50%)"]["distance_batches_flagged"], 0.0)
        self.assertAlmostEqual(arms["A3 spurious decorrelated (90%->50%)"]["admission_auroc"], 0.7346075933653)
        self.assertAlmostEqual(arms["A4 spurious reversed (90%->10%)"]["admission_auroc"], 0.5155415968015734)
        self.assertAlmostEqual(arms["A6 +1 score-SD along readout"]["admission_fpr"], 0.35359146013506554)
        self.assertAlmostEqual(arms["A3 spurious decorrelated (90%->50%)"]["labelled_anchor_auroc"], 0.705393, places=5)
        self.assertEqual(card["coverage"]["n_scored"], 801)
        self.assertEqual(card["coverage"]["n"], 1000)
        self.assertFalse(card["coverage"]["unscored_counted_as_negatives"])
        self.assertEqual(card["receiver_thresholds"], C.REUSE_LABEL)
        self.assertTrue(card["weights_hash"].startswith("42bc7c2018618429"))

    def test_cli_exits_0_on_the_fixture(self):
        result = run_cli([FIXTURE])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["complete"])


class TestCoverageHelper(unittest.TestCase):
    def test_unscored_items_are_not_counted_as_negatives(self):
        # four items: two scored positives (one hit, one miss), one scored
        # negative, one unscored positive. Official recall is 1/2, not 1/3.
        labels = [1, 1, 0, 1]
        scores = [2.0, 0.0, 0.0, 2.0]
        scored = [True, True, True, False]
        official = C.coverage_metrics(labels, scores, threshold=1.0, scored=scored)
        self.assertEqual(official["n_scored"], 3)
        self.assertEqual(official["n_unscored"], 1)
        self.assertEqual(official["coverage"], 0.75)
        self.assertEqual(official["recall"], 0.5)
        self.assertFalse(official["unscored_counted_as_negatives"])
        # the trap: treat the unscored positive as a negative prediction
        trap = C._metrics_on(labels, scores, 1.0, [True, True, True, True])
        # that would require scoring the fourth item; instead count it as pred=False
        tp = fn = 0
        for y, s, keep in zip(labels, scores, scored):
            pred = bool(keep) and (s > 1.0)
            if y:
                if pred:
                    tp += 1
                else:
                    fn += 1
        self.assertEqual(tp / (tp + fn), 1 / 3)
        self.assertGreater(official["recall"], tp / (tp + fn))


class TestPlantedDefects(unittest.TestCase):
    def _fail(self, mutate, needle):
        card = mutate(copy.deepcopy(load_card()))
        issues = C.evaluate_card(card)["issues"]
        self.assertTrue(any(needle in i for i in issues), issues)

    def test_missing_tests_label_fails(self):
        def m(c):
            c["checks"][1]["tests"] = ""
            return c
        self._fail(m, "tests")

    def test_distance_check_labelled_as_probe_validity_fails(self):
        def m(c):
            c["checks"][1]["tests"] = "probe validity and score accuracy"
            return c
        self._fail(m, "probe validity")

    def test_admitted_as_verified_scores_fails(self):
        def m(c):
            c["admitted_means_scores_are_right"] = True
            return c
        self._fail(m, "admitted")

    def test_missing_orthogonal_shift_fails(self):
        def m(c):
            del c["drill"]["arms"]["A1 +3SD high-variance orthogonal"]
            del c["drill"]["arms"]["A2 +3SD low-variance orthogonal"]
            return c
        self._fail(m, "orthogonal")

    def test_missing_decorrelation_shift_fails(self):
        def m(c):
            del c["drill"]["arms"]["A3 spurious decorrelated (90%->50%)"]
            return c
        self._fail(m, "decorrelat")

    def test_missing_labelled_anchor_auroc_fails(self):
        def m(c):
            arm = c["drill"]["arms"]["A3 spurious decorrelated (90%->50%)"]
            arm.pop("labelled_anchor_auroc")
            arm.pop("labelled_anchors")
            return c
        self._fail(m, "labelled-anchor")

    def test_unscored_counted_as_negatives_fails(self):
        def m(c):
            c["coverage"]["unscored_counted_as_negatives"] = True
            return c
        self._fail(m, "negatives")

    def test_missing_coverage_share_fails(self):
        def m(c):
            del c["coverage"]["coverage"]
            return c
        self._fail(m, "coverage")

    def test_threshold_without_weights_hash_fails(self):
        def m(c):
            c["thresholds"]["score_source"]["weights_hash"] = ""
            return c
        self._fail(m, "weights hash")

    def test_threshold_without_traffic_fails(self):
        def m(c):
            c["thresholds"]["score_source"]["calibrated_on"] = ""
            return c
        self._fail(m, "traffic")

    def test_reused_threshold_without_label_fails(self):
        def m(c):
            c["receiver_thresholds"] = ""
            for arm in c["drill"]["arms"].values():
                arm["thresholds"] = "reused silently"
            for key in ("score_on_receiver", "distance_on_receiver"):
                c["thresholds"][key]["reuse_label"] = ""
                c["thresholds"][key]["reused_as"] = ""
                # keep reused True so the checker requires the label
                c["thresholds"][key]["reused"] = True
            return c
        self._fail(m, "not re-calibrated here")

    def test_complete_card_is_not_rejected(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])


class TestFromPilot(unittest.TestCase):
    def test_from_pilot_matches_the_fixture(self):
        with open(DRILL, encoding="utf-8") as f:
            drill = json.load(f)
        card = C.cards_from_pilot(drill)
        self.assertEqual(card, load_card())

    def test_cli_from_pilot_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "card.json")
            result = run_cli(["--from-pilot", DRILL, "-o", out])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            with open(out, encoding="utf-8") as f:
                written = json.load(f)
            self.assertEqual(written, load_card())

    def test_admission_only_pilot_is_rejected(self):
        admission_only = os.path.join(HERE, "fixtures", "tool10_p123_admission_pilot_20261130.json")
        result = run_cli(["--from-pilot", admission_only])
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("portable_probe_card:", result.stderr)


class TestHtmlCheck(unittest.TestCase):
    SNIPPET = """
        <section id="portable-probe-admission-controls">
          <h4>Controls card</h4>
          <p>Every portable-probe entry check carries this card: each check is
          labelled by what it actually tests. Passing a distance-to-training
          inputs check is not evidence that the scores are right. 'Admitted'
          is never printed as a verified reading. A known-shift drill ships
          with the probe. Distance-check batches flagged 100% under two
          orthogonal +3 SD shifts that left mean AUROC 0.905 and 0.907,
          against 0.904 with no shift, and 0% under a spurious-feature
          decorrelation (AUROC 0.735) and a reversal (AUROC 0.516). In a
          control batch 801 of 1,000 items were scored (80.1%). Unscored
          items are never counted as negatives. Receiver thresholds are
          not re-calibrated here. Weights hash 42bc7c2018618429. The
          figures are in portable-probe-admission-controls-card.json.</p>
        </section>
        """

    def test_missing_card_anchor_fails(self):
        issues = C.check_html("<html><p>no card here</p></html>", load_card())
        self.assertTrue(any(C.HTML_ANCHOR in i for i in issues))

    def test_complete_snippet_passes(self):
        issues = C.check_html(self.SNIPPET, load_card())
        self.assertEqual(issues, [], issues)

    def test_banned_word_fails(self):
        html = self.SNIPPET.replace("never counted as negatives", "the shift was caught")
        issues = C.check_html(html, load_card())
        self.assertTrue(any("caught" in i for i in issues), issues)

    def test_cli_check_html_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "bad.html")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("<html></html>")
            result = run_cli(["--check-html", bad, "--card", FIXTURE])
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            good = os.path.join(tmp, "good.html")
            with open(good, "w", encoding="utf-8") as f:
                f.write(self.SNIPPET)
            result = run_cli(["--check-html", good, "--card", FIXTURE])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class TestCliBadInputs(unittest.TestCase):
    def test_cli_bad_inputs_exit_one_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            def w(name, text):
                path = os.path.join(tmp, name)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                return path
            missing = os.path.join(tmp, "missing.json")
            notjson = w("notjson.json", "not json")
            notobj = w("list.json", "[1]")
            partpilot = w("partpilot.json", '{"admission": {}}')
            cases = [
                [missing],
                [notjson],
                [notobj],
                ["--from-pilot", missing],
                ["--from-pilot", notobj],
                ["--from-pilot", partpilot],
                ["--check-html", missing, "--card", FIXTURE],
                ["--check-html", FIXTURE, "--card", missing],
                ["--check-html", FIXTURE, "--card", notobj],
            ]
            for args in cases:
                result = run_cli(args)
                self.assertEqual(result.returncode, 1, (args, result.stdout + result.stderr))
                self.assertNotIn("Traceback", result.stderr, args)
                self.assertIn("portable_probe_card:", result.stderr, args)


if __name__ == "__main__":
    unittest.main()
