#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""P94/P120 RKC0 interval, rerun and margin-rule controls card — plant a defect, require the checker to fire.

Each defect test has a matching complete card, so a checker that rejects
everything fails too. The fixture is the 2026-11-26 interval-floor box
pilot plus the 2026-11-30 absence-power box pilot.

    python3 -B -m unittest -v tests.test_rkc0_interval_card
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import rkc0_interval_card as C  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "rkc0_interval_card_p94.json")
SCRIPT = os.path.join(ROOT, "rkc0_interval_card.py")
PILOT = os.path.join(HERE, "fixtures", "tool17_p94_interval_floor_pilot_20261126.json")
P120_PILOT = os.path.join(HERE, "fixtures", "tool17_p120_absence_power_pilot_20261130.json")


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
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])
        self.assertEqual(report["interval"]["method"], "gaffke")
        self.assertTrue(report["interval"]["exact"])
        self.assertEqual(report["interval"]["n_worlds"], 12)
        self.assertEqual(report["change_floor"]["n_replicas"], 3)
        self.assertAlmostEqual(report["change_floor"]["unchanged"]["single_pair"], 0.486)
        self.assertAlmostEqual(report["change_floor"]["unchanged"]["floor3_p95_binomial"], 0.004)
        self.assertAlmostEqual(report["selection"]["in_sample_gain_pp"], 9.46)
        self.assertIsNone(report["noise_split"])
        self.assertIsNotNone(report["margin_rule"])
        self.assertEqual(report["margin_rule"]["margin"], 0.02)
        self.assertTrue(report["margin_rule"]["three_way"])
        self.assertTrue(report["margin_rule"]["paired"])
        self.assertEqual(report["margin_rule"]["n_worlds"], 6)
        card = load_card()
        headline = card["interval"]["headline_binary_p0.98"]
        self.assertEqual(headline["10"]["wald"], 0.18)
        self.assertEqual(headline["20"]["student_t"], 0.333)
        self.assertEqual(headline["30"]["gaffke"], 0.977)
        self.assertEqual(card["proposal"], "P94+P120")
        mh = card["margin_rule"]["headline"]
        self.assertEqual(mh["n"], 144)
        self.assertEqual(mh["true_change_points"], -3)
        self.assertEqual(mh["rule_A_range"], [0.881, 0.9155])
        self.assertEqual(mh["rule_B_max"], 0.0195)
        self.assertEqual(mh["mde80_range_points"], [8.5, 11.0])
        self.assertTrue(all(w["no_change_refused"] for w in card["margin_rule"]["worlds"]))

    def test_cli_exits_0_on_the_fixture(self):
        result = run_cli([FIXTURE])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        doc = json.loads(result.stdout)
        self.assertTrue(doc["complete"])


class TestPlantedDefects(unittest.TestCase):
    def _fail(self, mutate, needle):
        card = load_card()
        mutate(card)
        report = C.evaluate_card(card)
        self.assertFalse(report["complete"], "planted defect was not reported: %s" % report["issues"])
        blob = " ".join(report["issues"])
        self.assertIn(needle, blob)

    def test_missing_interval_method_fails(self):
        def mutate(card):
            del card["interval"]["certifying_method"]
        self._fail(mutate, "interval method")

    def test_wald_as_certifying_interval_for_pass_fail_fails(self):
        def mutate(card):
            card["interval"]["certifying_method"] = "wald"
        self._fail(mutate, "exact method")

    def test_missing_coverage_worlds_fails(self):
        def mutate(card):
            del card["interval"]["coverage_worlds"]
        self._fail(mutate, "coverage worlds")

    def test_too_few_replicas_fails(self):
        def mutate(card):
            card["change_floor"]["n_replicas"] = 2
        self._fail(mutate, "at least 3")

    def test_single_pair_as_floor_fails(self):
        def mutate(card):
            card["change_floor"]["certified_against"] = "single_pair"
        self._fail(mutate, "single replica pair")

    def test_missing_unchanged_world_fails(self):
        def mutate(card):
            del card["change_floor"]["worlds"]["unchanged"]
        self._fail(mutate, "unchanged world")

    def test_method_verdict_without_noise_split_fails(self):
        def mutate(card):
            card["method_level"] = True
        self._fail(mutate, "sigma^2")

    def test_method_verdict_without_independent_runs_fails(self):
        def mutate(card):
            card["method_level"] = True
            card["noise_split"] = {"sigma2": 0.1, "tau2": 0.2, "n_runs": 1}
        self._fail(mutate, "independent runs")

    def test_selection_without_shuffle_null_fails(self):
        def mutate(card):
            del card["selection"]["shuffle_null"]
        self._fail(mutate, "shuffled")

    def test_selection_without_held_out_fails(self):
        def mutate(card):
            del card["selection"]["held_out"]
            del card["selection"]["shuffle_null"]["held_out_gain_pp_mean"]
            del card["selection"]["shuffle_null"]["held_out_gain_pp_p5_p95"]
        self._fail(mutate, "held-out")

    def test_harm_count_without_arithmetic_floor_fails(self):
        def mutate(card):
            card["selection"]["harm_count"] = 12
            card["selection"]["arithmetic_floor_share"] = None
            del card["selection"]["shuffle_null"]["share_tasks_baseline_0_of_3_cannot_show_decrease"]
        self._fail(mutate, "cannot show a decrease")

    def test_no_change_verdict_without_margin_rule_fails(self):
        def mutate(card):
            del card["margin_rule"]
            card["verdict"] = "no regression"
        self._fail(mutate, "margin and MDE")

    def test_margin_rule_without_margin_fails(self):
        def mutate(card):
            del card["margin_rule"]["margin"]
            del card["margin_rule"]["margin_points"]
        self._fail(mutate, "margin")

    def test_margin_rule_without_mde_fails(self):
        def mutate(card):
            for world in card["margin_rule"]["worlds"]:
                del world["mde80"]
                del world["mde80_points"]
            card["margin_rule"].pop("mde", None)
        self._fail(mutate, "MDE")

    def test_two_way_rule_fails(self):
        def mutate(card):
            card["margin_rule"]["decision"] = "binary"
            card["margin_rule"]["decision_rule"] = "p >= 0.05 means no change"
        self._fail(mutate, "three-way")

    def test_paired_items_without_exact_test_fails(self):
        def mutate(card):
            card["margin_rule"]["paired_test"] = "wald"
        self._fail(mutate, "exact paired")

    def test_missing_true_regression_worlds_fails(self):
        def mutate(card):
            for world in card["margin_rule"]["worlds"]:
                world["certify_not_significant_as_harmless"].pop("-0.03", None)
                world["certify_margin_rule"].pop("-0.03", None)
        self._fail(mutate, "-1/-3/-5")

    def test_no_change_left_in_place_when_mde_exceeds_margin_fails(self):
        def mutate(card):
            for world in card["margin_rule"]["worlds"]:
                world["no_change_refused"] = False
        self._fail(mutate, "refused when MDE")

    def test_card_level_no_change_when_mde_exceeds_margin_fails(self):
        def mutate(card):
            card["verdict"] = "harmless"
        self._fail(mutate, "refused when MDE")

    def test_complete_card_is_not_rejected(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])


class TestFromPilot(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(PILOT) and os.path.exists(P120_PILOT), "re-run pilot JSON is not on this machine")
    def test_from_pilot_matches_the_fixture(self):
        with open(PILOT, encoding="utf-8") as f:
            p94 = C.cards_from_pilot(json.load(f))
        with open(P120_PILOT, encoding="utf-8") as f:
            emitted = C.attach_margin_rule(p94, json.load(f))
        self.assertEqual(emitted, load_card())

    @unittest.skipUnless(os.path.exists(PILOT), "re-run pilot JSON is not on this machine")
    def test_p94_only_from_pilot_is_complete_without_the_margin_block(self):
        with open(PILOT, encoding="utf-8") as f:
            emitted = C.cards_from_pilot(json.load(f))
        report = C.evaluate_card(emitted)
        self.assertTrue(report["complete"], report["issues"])
        self.assertIsNone(report["margin_rule"])
        self.assertNotEqual(emitted, load_card())

    def test_cli_from_pilot_roundtrip(self):
        if not os.path.exists(PILOT) or not os.path.exists(P120_PILOT):
            self.skipTest("re-run pilot JSON is not on this machine")
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "card.json")
            result = run_cli(["--from-pilot", PILOT, "--from-p120-pilot", P120_PILOT, "-o", out])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            with open(out, encoding="utf-8") as f:
                doc = json.load(f)
            self.assertEqual(doc, load_card())
            report = C.evaluate_card(doc)
            self.assertTrue(report["complete"], report["issues"])


class TestHtmlCheck(unittest.TestCase):
    def test_missing_card_anchor_fails(self):
        issues = C.check_html("<html><p>no card here</p></html>", load_card())
        self.assertTrue(any("rkc0-interval-controls" in i for i in issues))

    def test_complete_snippet_passes(self):
        html = """
        <section id="rkc0-interval-controls">
          <h4>Controls card</h4>
          <p>Every RKC0 verdict names its interval method. Gaffke is the
          exact certifying interval. A change is judged against at least
          3 replicas. A per-task gate is tested in a shuffled zero-effect
          world and on held-out runs. Wald coverage 18% at n=10; one
          replica pair rejected an unchanged setup 48.6% of the time;
          in-sample gain 9.46 pp, held-out 0.02 pp. A no-change verdict
          names a margin before the runs and is three-way, including
          inconclusive. At 144 items, reading not significant as harmless
          certified a true 3-point drop 88.1% of the time; the 2-point
          margin rule certified that drop at most 2.0% of the time; the
          80%-power MDE was 8.5 points, so a no-change verdict is refused.</p>
        </section>
        """
        issues = C.check_html(html, load_card())
        self.assertEqual(issues, [], issues)

    def test_banned_word_fails(self):
        html = """
        <section id="rkc0-interval-controls">
          <p>Controls card, Gaffke interval, 3 replicas, shuffled labels,
          held-out runs, 18%, 48.6%, 9.46, 0.02. A +1.5% change was caught.</p>
        </section>
        """
        issues = C.check_html(html, load_card())
        self.assertTrue(any("caught" in i for i in issues))

    def test_cli_check_html_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "bad.html")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("<html></html>")
            result = run_cli(["--check-html", bad, "--card", FIXTURE])
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            good = os.path.join(tmp, "good.html")
            with open(good, "w", encoding="utf-8") as f:
                f.write(
                    '<section id="rkc0-interval-controls"><p>Controls card: '
                    "Gaffke interval, exact for pass/fail, 3 replicas, "
                    "shuffled labels, held-out check. Wald 18% at n=10, "
                    "single-pair 48.6%, in-sample 9.46 pp, held-out "
                    "0.02 pp. A stated margin, three-way including "
                    "inconclusive. At 144 items, not significant as "
                    "harmless 88.1%, margin rule at most 2.0%, MDE "
                    "8.5 points, no-change refused.</p></section>"
                )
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
            strfloor = w("strfloor.json", '{"change_floor": "x"}')
            partpilot = w("partpilot.json", '{"A_interval_coverage_nominal_0.95": {}}')
            cases = [
                [missing],
                [notjson],
                [notobj],
                [strfloor],
                ["--from-pilot", missing],
                ["--from-pilot", notobj],
                ["--from-pilot", partpilot],
                ["--check-html", missing, "--card", FIXTURE],
                ["--check-html", FIXTURE, "--card", missing],
                ["--check-html", FIXTURE, "--card", notobj],
                ["--from-pilot", PILOT, "--from-p120-pilot", missing],
                ["--from-p120-pilot", P120_PILOT],
            ]
            for args in cases:
                result = run_cli(args)
                self.assertEqual(result.returncode, 1, (args, result.stdout + result.stderr))
                self.assertNotIn("Traceback", result.stderr, args)
                self.assertIn("rkc0_interval_card:", result.stderr, args)



if __name__ == "__main__":
    unittest.main()
