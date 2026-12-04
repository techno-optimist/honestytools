#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""P90 rotated-lens controls card and P168 layer-choice firmness — plant a defect, require the checker to fire.

Each defect test has a matching complete card, so a checker that rejects
everything fails too. The P90 fixture is the 2026-11-26 SmolLM2-135M box pilot;
the P168 fixture adds the 2026-12-04 cross-model layer-choice firmness block
(three subject splits, a 5x5 grid) as a companion check.

    python3 -B -m unittest -v tests.test_rotated_lens_card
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

import rotated_lens_card as C  # noqa: E402

P90_FIXTURE = os.path.join(HERE, "fixtures", "rotated_lens_card_smollm2_p90.json")
FIXTURE = os.path.join(HERE, "fixtures", "rotated_lens_card_smollm2_p168.json")
P168_PILOT = os.path.join(HERE, "fixtures", "tool05_p168_layer_choice_firmness_pilot_20261204.json")
SCRIPT = os.path.join(ROOT, "rotated_lens_card.py")
PILOT = os.path.join(HERE, "fixtures", "tool05_p90_scale_controls_layer_pilot_20261126.json")


def load_card():
    """The P90 card with the P168 firmness block (what every rotated-lens result must now carry)."""
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def load_p90_card():
    """The P90 card as it was before P168; it has no firmness block."""
    with open(P90_FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def run_cli(args, stdin=None):
    return subprocess.run(
        [sys.executable, "-B", SCRIPT, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


class TestPercentiles(unittest.TestCase):
    def test_linear_p95_matches_pilot_scores(self):
        card = load_card()
        for setting in card["settings"]:
            scores = setting["random_rotations"]["scores"]
            p95 = C.percentile_linear(scores, 95)
            self.assertAlmostEqual(p95, setting["random_rotations"]["auroc_p95"], places=3)
            pct = C.percentile_rank(setting["fitted"]["auroc"], scores)
            self.assertAlmostEqual(pct, setting["random_rotations"]["fitted_percentile"], places=1)


class TestCompleteFixture(unittest.TestCase):
    def test_fixture_is_complete_and_does_not_credit_full_width_ranking(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])
        self.assertTrue(report["layer_method_ok"])
        self.assertTrue(report["validation_ceiling"])
        self.assertTrue(report["chain_ok"])
        self.assertFalse(report["cross_model"])
        by_k = {s["k"]: s for s in report["settings"]}
        self.assertTrue(by_k[64]["credit_ranking"])
        self.assertTrue(by_k[64]["above_controls"])
        self.assertEqual(by_k[64]["random_percentile"], 98.0)
        self.assertEqual(by_k[64]["shuffled_percentile"], 96.0)
        self.assertFalse(by_k[576]["credit_ranking"])
        self.assertTrue(by_k[576]["credit_accuracy"])
        self.assertEqual(by_k[576]["identity_used"], "ambient_identity")
        self.assertAlmostEqual(by_k[576]["ranking_gain"], 0.001, places=3)
        self.assertTrue(any("CEILING" in n for n in report["notes"]))
        self.assertTrue(any("no ranking gain" in n for n in report["notes"]))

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
        self.assertFalse(report["complete"], "planted defect was not reported")
        blob = " ".join(report["issues"])
        self.assertIn(needle, blob)

    def test_too_few_random_maps_fails(self):
        def mutate(card):
            rnd = card["settings"][0]["random_rotations"]
            rnd["n"] = 49
            rnd["scores"] = rnd["scores"][:49]
        self._fail(mutate, "at least 50")

    def test_missing_shuffled_block_fails(self):
        def mutate(card):
            del card["settings"][0]["shuffled_pair_rotations"]
        self._fail(mutate, "shuffled-pair")

    def test_missing_identity_fails(self):
        def mutate(card):
            for s in card["settings"]:
                s.pop("no_rotation_principal", None)
                s.pop("ambient_identity", None)
                s.pop("no_rotation", None)
        self._fail(mutate, "identity")

    def test_missing_intercept_fails(self):
        def mutate(card):
            del card["intercept"]
        self._fail(mutate, "intercept")

    def test_missing_scale_fails(self):
        def mutate(card):
            del card["settings"][0]["scale_s"]
        self._fail(mutate, "scale")

    def test_cka_layer_selection_fails(self):
        def mutate(card):
            card["layer_selection"]["method"] = "linear_cka"
        self._fail(mutate, "geometric similarity")

    def test_unjustified_ranking_credit_at_full_width_fails(self):
        def mutate(card):
            card["settings"][1]["credit"] = {"ranking": True}
        self._fail(mutate, "credits ranking")

    def test_scale_credit_with_near_zero_intercept_fails(self):
        def mutate(card):
            card["settings"][0]["credit"] = {"scale": True}
        self._fail(mutate, "near zero")

    def test_cross_model_without_chain_check_fails(self):
        def mutate(card):
            card["cross_model"] = True
            card["chain_check"] = None
        self._fail(mutate, "chain check")

    def test_stated_percentile_disagreeing_with_scores_fails(self):
        def mutate(card):
            card["settings"][0]["random_rotations"]["fitted_percentile"] = 10.0
        self._fail(mutate, "percentile")

    def test_complete_card_is_not_rejected(self):
        # Guard against a checker that fails everything.
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])


class TestFromPilot(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(PILOT), "re-run pilot JSON is not on this machine")
    def test_from_pilot_matches_the_fixture(self):
        with open(PILOT, encoding="utf-8") as f:
            emitted = C.cards_from_pilot(json.load(f))
        fixture = load_p90_card()
        # runtime_s can differ by a second across runs; everything else must match
        emitted.get("pilot", {}).pop("runtime_s", None)
        fixture.get("pilot", {}).pop("runtime_s", None)
        self.assertEqual(emitted, fixture)

    def test_cli_from_pilot_roundtrip(self):
        if not os.path.exists(PILOT):
            self.skipTest("re-run pilot JSON is not on this machine")
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "card.json")
            result = run_cli(["--from-pilot", PILOT, "--with-firmness", P168_PILOT, "-o", out])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(os.path.exists(out))
            with open(out, encoding="utf-8") as f:
                emitted = json.load(f)
            report = C.evaluate_card(emitted)
            self.assertTrue(report["complete"], report["issues"])
            emitted["pilot"].pop("runtime_s", None)
            fixture = load_card()
            fixture["pilot"].pop("runtime_s", None)
            self.assertEqual(emitted, fixture)

    def test_cli_from_pilot_without_firmness_writes_the_card_but_exits_1(self):
        # P168: a P90 pilot alone no longer makes a complete card.
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "card.json")
            result = run_cli(["--from-pilot", PILOT, "-o", out])
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("layer_choice_firmness block is missing", result.stderr)
            self.assertTrue(os.path.exists(out))


class TestHtmlCheck(unittest.TestCase):
    def test_missing_card_anchor_fails(self):
        issues = C.check_html("<html><p>no card here</p></html>", load_card())
        self.assertTrue(any("rotated-lens-controls" in i for i in issues))

    def test_complete_snippet_passes(self):
        card = load_card()
        html = """
        <section id="rotated-lens-controls">
          <h4>Controls card</h4>
          <p>Fitted rotation vs random and shuffled-pair rotations (percentile and p95),
          no rotation, layers chosen by held-out transfer, not by CKA, scale 3.036 and
          2.888, intercept -0.0028. CEILING on validation. k=64 fitted AUROC 0.782 at
          the 98th percentile of random rotations; k=576 fitted AUROC 0.999 at the
          100th percentile. Layer-choice firmness: plausible set 4 of 25 cells, 10 of 25 and 7 of 25
          (picks 22-22, 14-6, 18-10), 70.9% of bootstrap resamples, 30.3%, 46.9%; mean-key
          control; layer not identified.</p>
        </section>
        """
        issues = C.check_html(html, card)
        self.assertEqual(issues, [], issues)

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
                    '<section id="rotated-lens-controls"><p>Controls card: random and '
                    "shuffled-pair rotations, percentile, no rotation, layers chosen by "
                    "held-out transfer, not by CKA, scale and intercept -0.0028. "
                    "CEILING. 0.782 98th, 0.999 100th. Plausible set 4 of 25 cells, 10 of 25, 7 of 25; picks "
                    "22-22, 14-6 and 18-10; 70.9%, 30.3% and 46.9% of resamples; mean-key control; "
                    "layer not identified.</p></section>"
                )
            result = run_cli(["--check-html", good, "--card", FIXTURE])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class TestLayerChoiceFirmness(unittest.TestCase):
    """P168: every rotated-lens result prints how firmly validation pins down the swap layers."""

    def _fail(self, mutate, needle):
        card = load_card()
        mutate(card)
        report = C.evaluate_card(card)
        self.assertFalse(report["complete"], "planted defect was not reported")
        self.assertIn(needle, " ".join(report["issues"]))

    @staticmethod
    def _firm_card():
        """A card whose firmness block is narrow and stable: the same grid with one cell far above the rest."""
        card = load_card()
        card["layer_selection"]["validation_ceiling"] = False
        block = card["layer_choice_firmness"]
        block["scope"] = "this_result"
        for split in block["splits"]:
            split["pick"] = "22-22"
            for cell in split["val"]:
                split["val"][cell] = 0.30
            split["val"]["22-22"] = 0.60
            split["val_se"] = 0.03
            split["plausible_set"] = ["22-22"]
            split["test_range_plausible"] = [split["test"]["22-22"], split["test"]["22-22"]]
            split["test_pick"] = split["test"]["22-22"]
            split["bootstrap"] = {"n_resamples": 1000, "pick_freq": {"22-22": 960, "22-18": 40}}
        block["layer_claim"] = {"claim": "identified", "layer": "22-22"}
        return card

    def test_fixture_reports_the_pilot_figures(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])
        lc = report["layer_choice"]
        self.assertEqual(lc["claim"], "layer not identified")
        self.assertEqual([s["n_tied"] for s in lc["splits"]], [4, 10, 7])
        self.assertEqual([s["pick"] for s in lc["splits"]], ["22-22", "14-6", "18-10"])
        self.assertEqual([round(100 * s["bootstrap_modal_share"], 1) for s in lc["splits"]], [70.9, 30.3, 46.9])
        self.assertEqual([round(100 * s["validation_optimism"], 1) for s in lc["splits"]], [9.4, 4.0, -1.5])
        self.assertEqual([round(100 * s["mean_key_at_pick"], 1) for s in lc["splits"]], [8.7, 7.1, 7.9])
        self.assertEqual([s["on_edge"] for s in lc["splits"]], [True, True, False])
        self.assertAlmostEqual(lc["split_agreement"], 1 / 3)
        self.assertFalse(lc["narrow"])
        self.assertFalse(lc["stable"])
        self.assertFalse(lc["firm"])
        self.assertTrue(any("layer not identified" in n for n in report["notes"]))

    def test_the_p90_card_without_a_firmness_block_is_now_incomplete(self):
        # Changed verdict on an existing result, by P168: complete under P90, incomplete now.
        report = C.evaluate_card(load_p90_card())
        self.assertFalse(report["complete"])
        self.assertTrue(any("layer_choice_firmness block is missing" in i for i in report["issues"]))
        self.assertEqual(len(report["issues"]), 1, report["issues"])

    def test_the_two_fixtures_differ_only_by_the_block(self):
        merged = load_card()
        merged.pop("layer_choice_firmness")
        merged["proposal"] = "P90"
        self.assertEqual(merged, load_p90_card())

    def test_firmness_block_is_rebuilt_from_the_pilot_json(self):
        with open(P168_PILOT, encoding="utf-8") as f:
            emitted = C.firmness_from_pilot(json.load(f))
        self.assertEqual(emitted, load_card()["layer_choice_firmness"])

    def test_cli_firmness_from_pilot_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "firmness.json")
            result = run_cli(["--firmness-from-pilot", P168_PILOT, "-o", out])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            with open(out, encoding="utf-8") as f:
                self.assertEqual(json.load(f), load_card()["layer_choice_firmness"])

    def test_cli_exits_1_on_the_p90_card_and_0_on_the_p168_card(self):
        self.assertEqual(run_cli([P90_FIXTURE]).returncode, 1)
        result = run_cli([FIXTURE])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["layer_choice"]["claim"], "layer not identified")

    def test_missing_block_fails(self):
        self._fail(lambda c: c.pop("layer_choice_firmness"), "layer_choice_firmness block is missing")

    def test_two_splits_fail(self):
        self._fail(lambda c: c["layer_choice_firmness"]["splits"].pop(), "need at least 3")

    def test_under_1000_resamples_fail(self):
        def mutate(card):
            boot = card["layer_choice_firmness"]["splits"][0]["bootstrap"]
            boot["n_resamples"] = 999
            boot["pick_freq"]["22-22"] -= 1
        self._fail(mutate, "need at least 1000")

    def test_bootstrap_counts_that_do_not_add_up_fail(self):
        def mutate(card):
            card["layer_choice_firmness"]["splits"][1]["bootstrap"]["pick_freq"]["14-6"] += 5
        self._fail(mutate, "bootstrap counts add to")

    def test_a_wrong_plausible_set_fails(self):
        def mutate(card):
            card["layer_choice_firmness"]["splits"][0]["plausible_set"].pop()
        self._fail(mutate, "plausible set has 3 cells but the grid gives 4")

    def test_a_pick_that_is_not_the_validation_best_fails(self):
        def mutate(card):
            card["layer_choice_firmness"]["splits"][0]["pick"] = "6-6"
        self._fail(mutate, "the best cell scores")

    def test_a_missing_validation_cell_score_fails(self):
        def mutate(card):
            card["layer_choice_firmness"]["splits"][0]["val"] = {"22-22": 0.5}
        self._fail(mutate, "every grid cell must be scored on validation")

    def test_a_missing_mean_key_control_fails(self):
        def mutate(card):
            card["layer_choice_firmness"]["splits"][2].pop("mean_key_at_pick")
        self._fail(mutate, "mean-key control is missing")

    def test_a_missing_test_range_fails(self):
        def mutate(card):
            card["layer_choice_firmness"]["splits"][0].pop("test_range_plausible")
        self._fail(mutate, "test range across the plausible set is missing")

    def test_a_wrong_validation_optimism_fails(self):
        def mutate(card):
            card["layer_choice_firmness"]["splits"][0]["validation_optimism"] = 0.0
        self._fail(mutate, "validation optimism")

    def test_a_missing_setup_or_scope_fails(self):
        self._fail(lambda c: c["layer_choice_firmness"].pop("setup"), "setup is missing")
        self._fail(lambda c: c["layer_choice_firmness"].pop("scope"), "scope must be")

    def test_naming_a_layer_when_the_plausible_set_is_wide_fails(self):
        def mutate(card):
            card["layer_choice_firmness"]["layer_claim"] = {"claim": "identified", "layer": "22-22"}
        self._fail(mutate, "must say 'layer not identified'")

    def test_the_wording_may_not_say_a_layer_carries_the_key_when_not_identified(self):
        def mutate(card):
            card["layer_choice_firmness"]["layer_claim"]["wording"] = "Layer 22-22 carries the key."
        self._fail(mutate, "wording says a layer carries the key")

    def test_a_missing_claim_fails(self):
        self._fail(lambda c: c["layer_choice_firmness"].pop("layer_claim"), "layer_claim.claim is missing")

    def test_a_firm_result_may_name_its_layer(self):
        # Guard against a checker that never lets a layer be named.
        report = C.evaluate_card(self._firm_card())
        self.assertTrue(report["complete"], report["issues"])
        self.assertTrue(report["layer_choice"]["firm"])
        self.assertEqual(report["layer_choice"]["claim"], "identified")

    def test_a_firm_looking_companion_check_may_not_name_the_layer_of_another_result(self):
        card = self._firm_card()
        card["layer_choice_firmness"]["scope"] = "companion_check"
        report = C.evaluate_card(card)
        self.assertFalse(report["complete"])
        self.assertIn("companion check", " ".join(report["issues"]))

    def test_a_validation_ceiling_blocks_naming_a_layer(self):
        card = self._firm_card()
        card["layer_selection"]["validation_ceiling"] = True
        report = C.evaluate_card(card)
        self.assertFalse(report["complete"])
        self.assertIn("ceiling", " ".join(report["issues"]))

    def test_a_split_that_picks_another_cell_blocks_naming_a_layer(self):
        card = self._firm_card()
        split = card["layer_choice_firmness"]["splits"][1]
        split["val"]["22-22"] = 0.30
        split["val"]["18-10"] = 0.60
        split["pick"] = "18-10"
        split["plausible_set"] = ["18-10"]
        split["bootstrap"]["pick_freq"] = {"18-10": 960, "22-18": 40}
        split["test_pick"] = split["test"]["18-10"]
        split["test_range_plausible"] = [split["test"]["18-10"]] * 2
        report = C.evaluate_card(card)
        self.assertFalse(report["complete"])
        self.assertIn("not stable", " ".join(report["issues"]))

    def test_an_unstable_bootstrap_blocks_naming_a_layer(self):
        card = self._firm_card()
        card["layer_choice_firmness"]["splits"][0]["bootstrap"]["pick_freq"] = {"22-22": 790, "22-18": 210}
        report = C.evaluate_card(card)
        self.assertFalse(report["complete"])
        self.assertIn("not stable", " ".join(report["issues"]))

    def test_html_that_hides_the_tied_set_fails(self):
        card = load_card()
        html = (
            '<section id="rotated-lens-controls"><p>Controls card: random and shuffled-pair rotations, '
            "percentile, no rotation, layers chosen by held-out transfer, not by CKA, scale and intercept "
            "-0.0028. CEILING. 0.782 98th, 0.999 100th. Plausible set, resamples, mean-key control.</p></section>"
        )
        issues = C.check_html(html, card)
        self.assertTrue(any("layer not identified" in i for i in issues), issues)
        self.assertTrue(any("plausible-set size" in i for i in issues), issues)
        self.assertTrue(any("modal share" in i for i in issues), issues)
        self.assertTrue(any("validation pick" in i for i in issues), issues)

    def test_html_with_a_card_that_has_no_block_fails(self):
        issues = C.check_html('<section id="rotated-lens-controls"><p>Controls card</p></section>', load_p90_card())
        self.assertTrue(any("no layer_choice_firmness block" in i for i in issues), issues)


if __name__ == "__main__":
    unittest.main()
