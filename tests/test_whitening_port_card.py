#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""P125 + P176 whitening-port controls card — stdlib only. The drill itself needs numpy."""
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

import whitening_port_card as C  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "whitening_port_card_p176.json")
DRILL = os.path.join(HERE, "fixtures", "tool12_p176_label_paired_drill_20261215.json")
OLD_FIXTURE = os.path.join(HERE, "fixtures", "whitening_port_card_p125.json")
OLD_DRILL = os.path.join(HERE, "fixtures", "tool12_p125_floor_vs_question_drill_20261130.json")
SCRIPT = os.path.join(ROOT, "whitening_port_card.py")


def load_card():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def run_cli(args, **kwargs):
    return subprocess.run(
        [sys.executable, "-B", SCRIPT, *args],
        capture_output=True,
        text=True,
        cwd=ROOT,
        **kwargs,
    )


class TestFixture(unittest.TestCase):
    def test_fixture_is_complete_and_reports_the_pilot_figures(self):
        card = load_card()
        report = C.evaluate_card(card)
        self.assertTrue(report["complete"], report["issues"])
        self.assertEqual(card["schema"], C.SCHEMA)
        self.assertEqual(card["proposal"], "P125+P176")
        self.assertEqual(card["tool"], "tool-12")
        self.assertEqual(card["margin"]["minimum"], 0.05)
        self.assertTrue(card["margin"]["declared_before_outcomes"])
        worlds = card["drill"]["worlds"]
        self.assertEqual(worlds["rotation"]["mean_auroc_gain_whitened_minus_plain"], 0.0076)
        self.assertEqual(worlds["covariance"]["mean_auroc_gain_whitened_minus_plain"], 0.1392)
        self.assertEqual(worlds["general"]["mean_auroc_gain_whitened_minus_plain"], 0.0103)
        self.assertEqual(worlds["rotation"]["verdict_whitened_vs_plain"], "no different")
        self.assertEqual(worlds["covariance"]["verdict_whitened_vs_plain"], "better")
        self.assertEqual(worlds["general"]["verdict_whitened_vs_plain"], "no different")
        self.assertFalse(worlds["rotation"]["verdict_more_than_a_rotation"])
        self.assertTrue(worlds["covariance"]["verdict_more_than_a_rotation"])
        self.assertEqual(
            worlds["rotation"]["tally_significance_only"]["whitened_vs_floor"],
            {"better": 60, "no_different": 0, "worse": 0},
        )
        self.assertEqual(
            worlds["rotation"]["tally_with_margin"]["whitened_vs_plain"],
            {"better": 0, "no_different": 60, "worse": 0},
        )
        self.assertEqual(
            worlds["covariance"]["tally_with_margin"]["whitened_vs_plain"],
            {"better": 58, "no_different": 2, "worse": 0},
        )
        labels = [c["label"] for c in card["controls"]]
        self.assertIn("pairing check", labels)
        self.assertTrue(any("whitened vs plain" in lab for lab in labels))
        self.assertTrue(any("same-spectrum" in lab for lab in labels))
        self.assertIn("label-paired map", labels)
        self.assertEqual(card["transport_margin"]["minimum"], 0.05)
        self.assertTrue(card["transport_margin"]["declared_before_outcomes"])
        self.assertIn(C.LABEL_PAIRED_SENTENCE, card["report"])
        for w in ("rotation", "covariance", "general"):
            for lp in C.LABEL_ARMS:
                self.assertIn("auroc", worlds[w][lp])
                self.assertIn("r2", worlds[w][lp])

    def test_cli_exits_0_on_the_fixture(self):
        result = run_cli([FIXTURE])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["complete"])


class TestPlantedDefects(unittest.TestCase):
    def _fail(self, mutate, needle):
        card = mutate(copy.deepcopy(load_card()))
        issues = C.evaluate_card(card)["issues"]
        self.assertTrue(any(needle in i for i in issues), issues)

    def test_missing_pairing_check_label_fails(self):
        def m(c):
            for control in c["controls"]:
                if control["id"] == "pairing_check":
                    control["label"] = "orientation control"
                    control["id"] = "orientation"
                    control.pop("not_evidence_of", None)
            return c
        self._fail(m, "pairing check")

    def test_pairing_check_without_not_evidence_clause_fails(self):
        def m(c):
            for control in c["controls"]:
                if control["id"] == "pairing_check":
                    control["not_evidence_of"] = ""
            return c
        self._fail(m, "not evidence")

    def test_missing_plain_map_comparison_fails(self):
        def m(c):
            c["controls"] = [x for x in c["controls"] if x["id"] != "plain_map"]
            return c
        self._fail(m, "whitened vs plain")

    def test_missing_same_spectrum_control_fails(self):
        def m(c):
            c["controls"] = [x for x in c["controls"] if x["id"] != "same_spectrum"]
            return c
        self._fail(m, "same-spectrum")

    def test_missing_margin_fails(self):
        def m(c):
            del c["margin"]
            return c
        self._fail(m, "margin")

    def test_undeclared_margin_fails(self):
        def m(c):
            c["margin"]["declared_before_outcomes"] = False
            return c
        self._fail(m, "declared before outcomes")

    def test_missing_rotation_world_fails(self):
        def m(c):
            del c["drill"]["worlds"]["rotation"]
            return c
        self._fail(m, "rotation")

    def test_rotation_world_claimed_as_more_than_a_rotation_fails(self):
        def m(c):
            c["drill"]["worlds"]["rotation"]["verdict_more_than_a_rotation"] = True
            return c
        self._fail(m, "more than a rotation")

    def test_rotation_world_marked_better_against_the_gain_fails(self):
        def m(c):
            c["drill"]["worlds"]["rotation"]["verdict_whitened_vs_plain"] = "better"
            return c
        self._fail(m, "should be no different")

    def test_floor_used_as_the_tool_answer_fails(self):
        def m(c):
            c["floor_answers_the_tool_question"] = True
            return c
        self._fail(m, "floor is printed as evidence")

    def test_covariance_world_with_no_better_seeds_fails(self):
        def m(c):
            c["drill"]["worlds"]["covariance"]["tally_with_margin"]["whitened_vs_plain"] = {
                "better": 0,
                "no_different": 60,
                "worse": 0,
            }
            c["drill"]["worlds"]["covariance"]["mean_auroc_gain_whitened_minus_plain"] = 0.01
            c["drill"]["worlds"]["covariance"]["verdict_whitened_vs_plain"] = "no different"
            c["drill"]["worlds"]["covariance"]["verdict_more_than_a_rotation"] = False
            return c
        self._fail(m, "discriminating")

    # P176: label-paired map row
    def test_missing_label_paired_row_refuses_the_verdict(self):
        for world in ("rotation", "covariance", "general"):
            def m(c, world=world):
                c["drill"]["worlds"][world].pop("label_paired")
                return c
            self._fail(m, "without the label-paired map row")

    def test_missing_label_paired_plain_row_refuses_the_verdict(self):
        def m(c):
            c["drill"]["worlds"]["general"].pop("label_paired_plain")
            return c
        self._fail(m, "without the label-paired map row")

    def test_the_p125_card_without_the_row_is_refused(self):
        with open(OLD_FIXTURE, encoding="utf-8") as f:
            old = json.load(f)
        report = C.evaluate_card(old)
        self.assertFalse(report["complete"])
        self.assertTrue(
            any("without the label-paired map row" in i for i in report["issues"]),
            report["issues"],
        )
        result = run_cli([OLD_FIXTURE])
        self.assertEqual(result.returncode, 1)
        self.assertIn("label-paired", result.stderr)

    def test_missing_label_paired_control_fails(self):
        def m(c):
            c["controls"] = [x for x in c["controls"] if x["id"] != "label_paired_map"]
            return c
        self._fail(m, "label-paired map")

    def test_undeclared_transport_margin_fails(self):
        def m(c):
            c["transport_margin"]["declared_before_outcomes"] = False
            return c
        self._fail(m, "transport margin was not declared")

    def test_missing_transport_margin_fails(self):
        def m(c):
            c.pop("transport_margin")
            return c
        self._fail(m, "transport_margin")

    def test_transport_claimed_below_the_margin_fails(self):
        def m(c):
            c["drill"]["worlds"]["covariance"]["item_level_transport"]["whitened"]["read_as_transport"] = True
            return c
        self._fail(m, "item-level transport although")

    def test_transport_denied_above_the_margin_fails(self):
        def m(c):
            c["drill"]["worlds"]["rotation"]["item_level_transport"]["plain"]["read_as_transport"] = False
            return c
        self._fail(m, "item-level transport although")

    def test_wrong_reading_text_fails(self):
        def m(c):
            c["drill"]["worlds"]["general"]["item_level_transport"]["whitened"]["reading"] = "probe carries"
            return c
        self._fail(m, "reading must be")

    def test_gain_that_does_not_match_the_printed_aurocs_fails(self):
        def m(c):
            c["drill"]["worlds"]["rotation"]["item_level_transport"]["whitened"]["mean_auroc_gain_over_label_paired"] = 0.09
            return c
        self._fail(m, "does not match the printed carried AUROCs")

    def test_missing_transport_reading_fails(self):
        def m(c):
            c["drill"]["worlds"]["rotation"].pop("item_level_transport")
            return c
        self._fail(m, "no item-level transport reading")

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

    def test_p125_drill_without_the_label_paired_arm_is_rejected(self):
        result = run_cli(["--from-pilot", OLD_DRILL])
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("label_paired", result.stderr)

    def test_incomplete_pilot_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "partial.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"proposal": "P125"}, f)
            result = run_cli(["--from-pilot", path])
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("whitening_port_card:", result.stderr)


class TestBadInputs(unittest.TestCase):
    def test_missing_path_prints_one_line(self):
        result = run_cli(["/no/such/p125-card.json"])
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("whitening_port_card:", result.stderr)

    def test_non_object_card_prints_one_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "list.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write("[1, 2]\n")
            result = run_cli([path])
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("whitening_port_card:", result.stderr)

    def test_missing_check_html_prints_one_line(self):
        result = run_cli(["--check-html", "/no/such/research.html", "--card", FIXTURE])
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("whitening_port_card:", result.stderr)


class TestHtmlCheck(unittest.TestCase):
    SNIPPET = """
        <section class="rr-controls-card" id="whitening-port-controls">
          <h4>Controls card</h4>
          <p>Every whitening-port comparison carries this card: the
          matched-rotation floor is a pairing check. Passing the pairing
          check is not evidence that covariance conditioning changed the
          comparison. The tool's answer is whitened vs plain, with a
          0.05 size bar declared before outcomes. A same-spectrum,
          random-direction control is printed with its own fit. The figures
          are in <a href="/whitening-port-controls-card.json">whitening-port-controls-card.json</a>.</p>
          <p>A label-paired map (fit items re-paired at random within each probe
          label) is printed beside every carried-probe result; a carried AUROC
          is read as transport only when it beats the label-paired map by the
          declared margin. Otherwise the card reads: probe carries, but a map
          with no item pairing carries it as well here.</p>
          <p>The old check passed 60/0/0 in every world. Against the size
          bar the rotation-only world was 0/60/0 (mean gain +0.0076) and
          the covariance world was 58/2/0 (mean gain +0.1392). The general
          world was 0/60/0 (mean gain +0.0103). We have not run this drill
          on public model pairs.</p>
        </section>
    """

    def test_snippet_passes(self):
        issues = C.check_html(self.SNIPPET, load_card())
        self.assertEqual(issues, [])

    def test_missing_anchor_fails(self):
        issues = C.check_html("<section><p>no card</p></section>", load_card())
        self.assertTrue(any("whitening-port-controls" in i for i in issues), issues)

    def test_missing_label_paired_sentence_fails(self):
        html = self.SNIPPET.replace("is read as transport only when", "is read as transport when")
        issues = C.check_html(html, load_card())
        self.assertTrue(any("approved label-paired map sentence" in i for i in issues), issues)

    def test_missing_not_transport_reading_fails(self):
        html = self.SNIPPET.replace("carries it as well here", "carries it here")
        issues = C.check_html(html, load_card())
        self.assertTrue(any("probe carries, but a map with no item pairing" in i for i in issues), issues)

    def test_missing_gain_fails(self):
        html = self.SNIPPET.replace("0.0076", "0.0000")
        issues = C.check_html(html, load_card())
        self.assertTrue(any("0.0076" in i or "gain" in i for i in issues), issues)

    def test_banned_word_fails(self):
        html = self.SNIPPET.replace("Our numbers", "This proved the method")
        # the snippet has no "Our numbers"; inject a banned word
        html = self.SNIPPET.replace("public model pairs.", "public model pairs. This was proved.")
        issues = C.check_html(html, load_card())
        self.assertTrue(any("banned" in i for i in issues), issues)

    def test_cli_check_html_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "research.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.SNIPPET)
            result = run_cli([FIXTURE, "--check-html", path])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("html card copy ok", result.stderr)


if __name__ == "__main__":
    unittest.main()
