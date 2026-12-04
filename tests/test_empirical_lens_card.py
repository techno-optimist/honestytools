#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""P91 empirical-lens controls card and P169 declared frame transforms — plant a defect, require the checker to fire.

Each defect test has a matching complete card, so a checker that rejects
everything fails too. The P91 fixture is the 2026-11-26 FOF-Bench box pilot; the
P169 fixture is the same card rebuilt from the 2026-12-04 landing rerun, in which
every frame names its transform, the centred frame is fitted on a split held out
of its baseline, and a frame outside alpha +- 3 binomial SE is not shipped.

    python3 -B -m unittest -v tests.test_empirical_lens_card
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

import empirical_lens_card as C  # noqa: E402

P91_FIXTURE = os.path.join(HERE, "fixtures", "empirical_lens_card_fofbench_p91.json")
FIXTURE = os.path.join(HERE, "fixtures", "empirical_lens_card_fofbench_p169.json")
LANDING = os.path.join(HERE, "fixtures", "tool07_p169_landing_data_20261204.json")
TRANSFORM_DATA = os.path.join(HERE, "fixtures", "tool07_p169_transform_frames_20261204.json")
SCRIPT = os.path.join(ROOT, "empirical_lens_card.py")
PILOT = os.path.join(HERE, "fixtures", "tool07_p91_fact_vs_surface_pilot_20261126.json")


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_card():
    """The P169 card: what every empirical-lens result must now carry."""
    return _load(FIXTURE)


def load_p91_card():
    """The P91 card as published before P169; its frames declare no transform."""
    return _load(P91_FIXTURE)


def load_landing():
    return _load(LANDING)


def load_transform_data():
    return _load(TRANSFORM_DATA)


def load_p91_pilot():
    return _load(PILOT)


def run_cli(args):
    return subprocess.run(
        [sys.executable, "-B", SCRIPT, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


class TestCompleteFixture(unittest.TestCase):
    def test_p91_card_keeps_its_published_numbers(self):
        # The 2026-11-26 figures are unchanged in the P91 fixture; only its P169 declarations are missing.
        report = C.evaluate_card(load_p91_card())
        by_name = {s["name"]: s for s in report["frames"]}
        mini = by_name["MiniLM-L6 mean raw"]
        self.assertEqual(mini["fact_altered_familiar"], 1.0)
        self.assertEqual(mini["faithful_uncharted"], 0.0)
        self.assertFalse(mini["length_matched_flips"])
        raw = by_name["SmolLM2-135M L20 mean raw"]
        self.assertAlmostEqual(raw["fact_altered_familiar"], 0.9991666666666666)
        self.assertAlmostEqual(raw["faithful_uncharted"], 0.8541666666666666)
        self.assertAlmostEqual(raw["faithful_retrieval"], 0.06333333333333334)
        self.assertTrue(raw["length_matched_flips"])
        self.assertAlmostEqual(raw["length_matched_uncharted"], 0.07666666666666666)
        centred = by_name["SmolLM2-135M L20 mean centred"]
        self.assertAlmostEqual(centred["fact_altered_familiar"], 0.9966666666666667)
        self.assertAlmostEqual(centred["faithful_uncharted"], 0.0033333333333333335)
        self.assertAlmostEqual(centred["faithful_retrieval"], 0.05416666666666667)
        self.assertTrue(centred["length_matched_flips"])
        self.assertEqual(len(report["verdicts"]), 1)
        self.assertEqual(report["verdicts"][0]["verdict"], "familiar")

    def test_fixture_is_complete_and_reports_the_rerun_rates(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])
        by_name = {s["name"]: s for s in report["frames"]}
        self.assertEqual(sorted(by_name), ["MiniLM-L6 mean raw", "SmolLM2-135M L20 mean centred (fitted on a held-out split)"])
        mini = by_name["MiniLM-L6 mean raw"]
        self.assertEqual(mini["fact_altered_familiar"], 1.0)
        self.assertEqual(mini["faithful_uncharted"], 0.0)
        self.assertFalse(mini["length_matched_flips"])
        centred = by_name["SmolLM2-135M L20 mean centred (fitted on a held-out split)"]
        self.assertEqual(centred["fact_altered_familiar"], 1.0)
        self.assertAlmostEqual(centred["faithful_uncharted"], 1 / 600)
        self.assertAlmostEqual(centred["faithful_retrieval"], 0.09)
        self.assertTrue(centred["length_matched_flips"])
        self.assertAlmostEqual(centred["length_matched_uncharted"], 55 / 600)
        self.assertAlmostEqual(centred["unseen_item_flag_rate"], 15 / 400)
        self.assertEqual(len(report["verdicts"]), 1)
        self.assertEqual(report["verdicts"][0]["verdict"], "familiar")

    def test_retired_rows_are_recorded_not_shipped(self):
        card = load_card()
        rows = {r["name"]: r for r in card["retired_rows"]}
        self.assertEqual(sorted(rows), ["SmolLM2-135M L20 mean centred (in-sample, P91)", "SmolLM2-135M L20 mean raw"])
        raw = rows["SmolLM2-135M L20 mean raw"]
        self.assertEqual(raw["status"], "not shipped")
        self.assertEqual(raw["held_out_uncharted_count"], 35)
        self.assertAlmostEqual(raw["earlier_p91_held_out_uncharted"], 0.0525)
        self.assertGreater(raw["held_out_uncharted"], raw["band"][1])
        self.assertEqual(rows["SmolLM2-135M L20 mean centred (in-sample, P91)"]["status"], "superseded")
        self.assertNotIn("SmolLM2-135M L20 mean raw", [f["name"] for f in card["frames"]])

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

    def test_missing_nearest_items_on_a_familiar_verdict_fails(self):
        def mutate(card):
            card["familiar_verdicts"][0]["nearest"] = []
        self._fail(mutate, "nearest reference items")

    def test_familiar_wording_seen_fails(self):
        def mutate(card):
            card["familiar_verdicts"][0]["wording"] = "this text was seen in the atlas"
        self._fail(mutate, "seen")

    def test_familiar_wording_known_fails(self):
        def mutate(card):
            card["familiar_verdicts"][0]["wording"] = "known document in the atlas"
        self._fail(mutate, "known")

    def test_familiar_wording_without_close_phrase_fails(self):
        def mutate(card):
            card["familiar_verdicts"][0]["wording"] = "matches atlas-000 (cosine 0.998)"
        self._fail(mutate, "close in this embedding")

    def test_missing_same_source_fails_when_atlas_has_source_ids(self):
        def mutate(card):
            del card["familiar_verdicts"][0]["nearest"][0]["same_source"]
        self._fail(mutate, "same_source")

    def test_missing_fact_altered_block_fails(self):
        def mutate(card):
            del card["frames"][0]["fact_altered_near_copies"]
        self._fail(mutate, "fact-altered")

    def test_missing_faithful_rewrites_fails(self):
        def mutate(card):
            del card["frames"][0]["faithful_rewrites"]
        self._fail(mutate, "faithful rewrites")

    def test_missing_own_item_retrieval_fails(self):
        def mutate(card):
            del card["frames"][0]["faithful_rewrites"]["own_item_retrieval"]
        self._fail(mutate, "own-item retrieval")

    def test_missing_in_set_false_alarm_fails(self):
        def mutate(card):
            del card["frames"][0]["in_set_false_alarm"]
            if "baseline" in card["frames"][0]:
                del card["frames"][0]["baseline"]
        self._fail(mutate, "false-alarm")

    def test_missing_length_matched_rescore_when_lengths_differ_fails(self):
        def mutate(card):
            del card["frames"][1]["faithful_rewrites_length_matched"]
            card["frames"][1].pop("length_matched_flips", None)
        self._fail(mutate, "length-matched")

    def test_flip_flag_disagreeing_with_shares_fails(self):
        def mutate(card):
            card["frames"][1]["length_matched_flips"] = False
        self._fail(mutate, "flips is false")

    def test_familiar_and_uncharted_not_adding_to_one_fails(self):
        def mutate(card):
            card["frames"][0]["fact_altered_near_copies"]["familiar"] = 0.5
            card["frames"][0]["fact_altered_near_copies"]["uncharted"] = 0.1
        self._fail(mutate, "do not add to 1")

    def test_complete_card_is_not_rejected(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])


class TestFromPilot(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(PILOT), "re-run pilot JSON is not on this machine")
    def test_from_pilot_matches_the_p91_fixture(self):
        with open(PILOT, encoding="utf-8") as f:
            emitted = C.cards_from_pilot(json.load(f))
        self.assertEqual(emitted, load_p91_card())

    def test_cli_from_pilot_roundtrip(self):
        if not os.path.exists(PILOT):
            self.skipTest("re-run pilot JSON is not on this machine")
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "card.json")
            result = run_cli(["--from-pilot", PILOT, "--with-p169", LANDING, "-o", out])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(os.path.exists(out))
            with open(out, encoding="utf-8") as f:
                report = C.evaluate_card(json.load(f))
            self.assertTrue(report["complete"], report["issues"])


class TestDeclaredFrameTransform(unittest.TestCase):
    """P169: every frame names its transform and fit items, fits it off the baseline, and shows its flag rate."""

    def _fail(self, mutate, needle):
        card = load_card()
        mutate(card)
        report = C.evaluate_card(card)
        self.assertFalse(report["complete"], "planted defect was not reported")
        self.assertIn(needle, " ".join(report["issues"]))

    @staticmethod
    def _fitted(card):
        return next(f for f in card["frames"] if f["frame_transform"]["name"] != "none")

    @staticmethod
    def _raw(card):
        return next(f for f in card["frames"] if f["frame_transform"]["name"] == "none")

    def test_fixture_reports_transforms_fit_items_anisotropy_and_flag_rates(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])
        by = {f["name"]: f for f in report["frames"]}
        raw = by["MiniLM-L6 mean raw"]
        self.assertEqual(raw["transform"], "none")
        self.assertAlmostEqual(raw["bank_anisotropy"], 0.03696076571941376)
        self.assertEqual(raw["baseline_items"], 1200)
        self.assertEqual(raw["nominal_alpha"], 0.05)
        self.assertEqual(raw["flag_rate_n"], 400)
        self.assertAlmostEqual(raw["unseen_item_flag_rate"], 0.065)
        fitted = [f for f in report["frames"] if f["transform"] != "none"]
        self.assertEqual(len(fitted), 1)
        self.assertEqual(fitted[0]["fit_items"], 600)
        self.assertEqual(fitted[0]["baseline_items"], 600)
        self.assertEqual(fitted[0]["fit_baseline_overlap"], 0)
        for f in report["frames"]:
            self.assertTrue(f["flag_rate_within_band"], f)
            self.assertAlmostEqual(f["flag_rate_band"][0], 0.05 - 3 * (0.05 * 0.95 / 400) ** 0.5)
            self.assertAlmostEqual(f["flag_rate_band"][1], 0.05 + 3 * (0.05 * 0.95 / 400) ** 0.5)

    def test_the_p91_card_without_declarations_is_now_incomplete(self):
        # Changed verdict on an existing result, by P169: complete under P91, incomplete now.
        report = C.evaluate_card(load_p91_card())
        self.assertFalse(report["complete"])
        joined = " ".join(report["issues"])
        self.assertIn("frame_transform is missing", joined)
        self.assertIn("raw-cosine row", joined)
        # nothing but P169 findings: the P91 numbers themselves still pass every P91 check
        self.assertTrue(all("P169" in i for i in report["issues"]), report["issues"])
        self.assertEqual(len(report["issues"]), 3 + 1)

    def test_a_missing_frame_transform_fails(self):
        self._fail(lambda c: self._fitted(c).pop("frame_transform"), "frame_transform is missing")

    def test_a_transform_with_no_fit_items_fails(self):
        self._fail(lambda c: self._fitted(c)["frame_transform"].pop("fit_items"), "fit_items is missing")

    def test_a_transform_fitted_on_the_baseline_items_fails(self):
        def mutate(card):
            ft = self._fitted(card)["frame_transform"]
            ft["fit_items"]["ids"] = list(ft["baseline_items"]["ids"])
            ft["fit_items"]["n"] = len(ft["fit_items"]["ids"])
        self._fail(mutate, "fit it on a split held out of the reference-to-reference baseline")

    def test_one_shared_item_is_enough_to_fail(self):
        def mutate(card):
            ft = self._fitted(card)["frame_transform"]
            ft["fit_items"]["ids"] = ft["fit_items"]["ids"][:-1] + [ft["baseline_items"]["ids"][0]]
        self._fail(mutate, "was fitted on 1 of the 600 baseline items")

    def test_fit_items_without_ids_cannot_show_the_split_is_held_out(self):
        def mutate(card):
            ft = self._fitted(card)["frame_transform"]
            ft["fit_items"] = {"n": 600}
        self._fail(mutate, "fit item ids are needed")

    def test_a_frame_that_looks_transformed_but_says_none_fails(self):
        def mutate(card):
            fitted = self._fitted(card)
            fitted["frame_transform"] = {"name": "none", "baseline_items": {"n": 600}, "bank_anisotropy": 0.0}
        self._fail(mutate, "frame name mentions a transform but frame_transform says 'none'")

    def test_a_missing_anisotropy_fails(self):
        self._fail(lambda c: self._raw(c)["frame_transform"].pop("bank_anisotropy"), "anisotropy")

    def test_a_missing_baseline_items_fails(self):
        self._fail(lambda c: self._raw(c)["frame_transform"].pop("baseline_items"), "baseline_items is missing")

    def test_a_missing_flag_rate_fails(self):
        self._fail(lambda c: self._raw(c).pop("held_out_anchors"), "unseen-item flag rate")

    def test_a_missing_nominal_alpha_fails(self):
        def mutate(card):
            frame = self._raw(card)
            frame.pop("baseline")
            frame["in_set_false_alarm"] = 0.05
        self._fail(mutate, "nominal alpha")

    def test_a_flag_rate_outside_alpha_plus_or_minus_three_se_is_not_shipped(self):
        def mutate(card):
            held = self._raw(card)["held_out_anchors"]
            held["uncharted"] = 0.0
            held["uncharted_count"] = 0
        self._fail(mutate, "this card is not shipped")

    def test_the_band_edge_is_inclusive_and_just_outside_fails(self):
        card = load_card()
        n = 400
        band = 3 * (0.05 * 0.95 / n) ** 0.5
        held = self._raw(card)["held_out_anchors"]
        held.pop("uncharted_count", None)
        held["uncharted"] = 0.05 + band - 1e-6  # 0.08267 : 33 of 400 is 0.0825, inside
        self.assertTrue(C.evaluate_card(card)["complete"])
        held["uncharted"] = 0.05 + band + 1e-4
        self.assertFalse(C.evaluate_card(card)["complete"])
        held["uncharted"] = 0.05 - band - 1e-4
        self.assertFalse(C.evaluate_card(card)["complete"])

    def test_a_flag_rate_that_disagrees_with_its_count_fails(self):
        def mutate(card):
            self._raw(card)["held_out_anchors"]["uncharted_count"] = 10
        self._fail(mutate, "does not match count")

    def test_a_card_with_no_raw_cosine_row_fails(self):
        def mutate(card):
            card["frames"] = [f for f in card["frames"] if f["frame_transform"]["name"] != "none"]
        self._fail(mutate, "raw-cosine row")

    def test_the_whitened_frame_fitted_on_its_own_baseline_is_the_planted_real_case(self):
        """From the P169 pilot: whitening fitted on all 1,200 atlas anchors, baseline on the same 1,200, flags 0 of 400."""
        data = load_transform_data()
        ins = data["insample"]["WHITE"]
        self.assertEqual(ins["hold_uncharted_count"], 0)
        card = load_card()
        frame = self._fitted(card)
        frame["name"] = "MiniLM-L6 whitened (fitted on its own baseline)"
        frame["frame_transform"] = {
            "name": "ZCA whitening, ridge 1e-3 of the mean eigenvalue, then re-normalise",
            "fit_items": {"n": 1200, "ids": list(range(1200))},
            "baseline_items": {"n": 1200, "ids": list(range(1200))},
            "bank_anisotropy": ins["bank_anisotropy"],
        }
        frame["held_out_anchors"] = {"n": 400, "uncharted": 0.0, "uncharted_count": 0}
        report = C.evaluate_card(card)
        joined = " ".join(report["issues"])
        self.assertFalse(report["complete"])
        self.assertIn("fitted on 1200 of the 1200 baseline items", joined)
        self.assertIn("outside the nominal 5.0% +- 3 binomial SE band", joined)

    def test_the_cross_fit_pilot_frames_all_sit_inside_the_band(self):
        """The same four frames fitted on 600 anchors and baselined on the other 600: 19, 24, 13 and 20 of 400."""
        data = load_transform_data()
        counts = [data["crossfit"][k]["hold_uncharted_count"] for k in ("EMB", "CENT", "CMS", "WHITE")]
        self.assertEqual(counts, [19, 24, 13, 20])
        card = load_card()
        template = self._fitted(card)
        fit_ids, base_ids = data["fit_ids"], data["baseline_ids"]
        frames = []
        for key, name in (("EMB", "none"), ("CENT", "centre"), ("CMS", "centre and damp the top 8 components by 0.5"), ("WHITE", "ZCA whitening")):
            d = data["crossfit"][key]
            frame = copy.deepcopy(template)
            frame["name"] = "MiniLM-L6 " + key
            ft = {"name": name, "baseline_items": {"n": 600, "ids": base_ids}, "bank_anisotropy": d["bank_anisotropy"]}
            if name != "none":
                ft["fit_items"] = {"n": 600, "ids": fit_ids}
            frame["frame_transform"] = ft
            frame["held_out_anchors"] = {"n": 400, "uncharted": d["hold_uncharted_count"] / 400.0, "uncharted_count": d["hold_uncharted_count"]}
            frames.append(frame)
        card["frames"] = frames
        report = C.evaluate_card(card)
        self.assertTrue(report["complete"], report["issues"])
        self.assertTrue(all(f["flag_rate_within_band"] for f in report["frames"]))

    def test_the_landing_data_reproduces_the_minilm_row_and_records_that_the_smollm2_row_moved(self):
        landing = load_landing()
        pilot = load_p91_pilot()
        got, want = landing["frames"]["MiniLM-L6 mean raw"], pilot["frames"]["MiniLM-L6 mean raw"]
        self.assertAlmostEqual(got["threshold_cos"], want["thr_cos"], places=9)
        for q in ("neg", "pos", "pos_trunc", "hold"):
            self.assertAlmostEqual(got[q]["uncharted"], want[q]["uncharted"], places=9, msg=q)
        # The SmolLM2 row did not reproduce on 2026-12-04 (library versions differ from 2026-11-26);
        # the landing file says so, and the shipped card relies only on the rerun.
        got, want = landing["frames"]["SmolLM2-135M L20 mean raw"], pilot["frames"]["SmolLM2-135M L20 mean raw"]
        self.assertGreater(abs(got["threshold_cos"] - want["thr_cos"]), 0.001)
        self.assertIn("does not reproduce", landing["reproduction"]["SmolLM2-135M L20 mean raw"])
        self.assertEqual(landing["environment"]["transformers"], "5.21.0")

    def test_card_is_rebuilt_from_the_pilot_and_the_landing_data(self):
        emitted = C.cards_from_pilot(load_p91_pilot(), load_landing())
        self.assertEqual(emitted, load_card())

    def test_cli_from_pilot_with_p169_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "card.json")
            result = run_cli(["--from-pilot", PILOT, "--with-p169", LANDING, "-o", out])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            with open(out, encoding="utf-8") as f:
                self.assertEqual(json.load(f), load_card())

    def test_cli_from_pilot_without_p169_writes_the_card_but_exits_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "card.json")
            result = run_cli(["--from-pilot", PILOT, "-o", out])
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("frame_transform is missing", result.stderr)
            self.assertTrue(os.path.exists(out))

    def test_html_without_the_declarations_fails(self):
        html = (
            '<section id="empirical-lens-controls"><p>Controls card: nearest items, close in this embedding to them, '
            "fact-altered near-copies 99.6%, faithful rewrites uncharted, own-item retrieval, false-alarm, length-matched.</p></section>"
        )
        issues = C.check_html(html, load_card())
        joined = " ".join(issues)
        self.assertIn("'fitted on'", joined)
        self.assertIn("'anisotropy'", joined)
        self.assertIn("'unseen'", joined)
        self.assertIn("'target'", joined)
        self.assertIn("unseen-item flag rate", joined)
        self.assertIn("bank anisotropy", joined)

    def test_html_with_a_card_that_has_no_declarations_fails(self):
        issues = C.check_html('<section id="empirical-lens-controls"><p>Controls card</p></section>', load_p91_card())
        self.assertTrue(any("has no frame_transform" in i for i in issues), issues)


class TestHtmlCheck(unittest.TestCase):
    def test_missing_card_anchor_fails(self):
        issues = C.check_html("<html><p>no card here</p></html>", load_card())
        self.assertTrue(any("empirical-lens-controls" in i for i in issues))

    def test_complete_snippet_passes(self):
        card = load_card()
        html = """
        <section id="empirical-lens-controls">
          <h4>Controls card</h4>
          <p>Every familiar result shows the nearest reference items, worded
          close in this embedding to those items, never those other words.
          Fact-altered near-copies still read familiar 99.6% or more.
          Faithful rewrites read uncharted 0.0% and 0.2%.
          Own-item retrieval on faithful rewrites was 99.3% and 9.0%.
          In-set false-alarm rate 5.0%. Length-matched re-score flips on
          SmolLM2 centred (9.2%) and not on MiniLM. The transform is fitted on
          600 anchors held out of the baseline; bank anisotropy 0.037 and 0.018;
          unseen items flagged at 6.5% and 3.8% against the 5% target.</p>
        </section>
        """
        issues = C.check_html(html, card)
        self.assertEqual(issues, [], issues)

    def test_banned_word_in_card_fails(self):
        html = """
        <section id="empirical-lens-controls">
          <h4>Controls card</h4>
          <p>close in this embedding, nearest items, fact-altered, faithful
          rewrites uncharted, own-item retrieval, false-alarm, length, 99.6%,
          this was seen in training.</p>
        </section>
        """
        issues = C.check_html(html, load_card())
        self.assertTrue(any("seen" in i for i in issues))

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
                    '<section id="empirical-lens-controls"><p>Controls card: '
                    "nearest items, close in this embedding to them, "
                    "fact-altered near-copies 99.6%, faithful rewrites "
                    "uncharted 0.2%, own-item retrieval 9.0%, "
                    "false-alarm 5.0%, length-matched 9.2%. Fitted on 600 anchors "
                    "held out of the baseline; anisotropy 0.037 and 0.018; unseen "
                    "items flagged 6.5% and 3.8% against the 5% target.</p>"
                    "</section>"
                )
            result = run_cli(["--check-html", good, "--card", FIXTURE])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


    def test_cli_bad_inputs_exit_one_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "missing.json")
            notjson = os.path.join(tmp, "notjson.json")
            with open(notjson, "w", encoding="utf-8") as f:
                f.write("not json")
            notobj = os.path.join(tmp, "list.json")
            with open(notobj, "w", encoding="utf-8") as f:
                f.write("[1]")
            strframe = os.path.join(tmp, "strframe.json")
            with open(strframe, "w", encoding="utf-8") as f:
                f.write('{"frames": ["x"]}')
            oldpilot = os.path.join(tmp, "oldpilot.json")
            with open(oldpilot, "w", encoding="utf-8") as f:
                f.write('{"n_atlas": 1, "frames": {"f": {"neg": {}}}}')
            cases = [
                [missing],
                [notjson],
                [notobj],
                [strframe],
                ["--from-pilot", missing],
                ["--from-pilot", notobj],
                ["--from-pilot", oldpilot],
                ["--check-html", missing, "--card", FIXTURE],
                ["--check-html", FIXTURE, "--card", missing],
            ]
            for args in cases:
                result = run_cli(args)
                self.assertEqual(result.returncode, 1, (args, result.stdout + result.stderr))
                self.assertNotIn("Traceback", result.stderr, args)
                self.assertIn("empirical_lens_card:", result.stderr, args)

if __name__ == "__main__":
    unittest.main()
