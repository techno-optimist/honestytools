#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""P93 census cache-storage controls card — plant a defect, require the checker to fire.

Each defect test has a matching complete card, so a checker that rejects
everything fails too. The fixture is the 2026-11-26 SmolLM2-135M box pilot.

    python3 -B -m unittest -v tests.test_census_cache_card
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

import census_cache_card as C  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "census_cache_card_smollm2_p93.json")
SCRIPT = os.path.join(ROOT, "census_cache_card.py")
PILOT = os.path.join(HERE, "fixtures", "tool14_p93_cache_codec_floor_pilot_20261126.json")
P171 = os.path.join(HERE, "fixtures", "tool14_p171_pc_removal_pilot_20261207.json")
P171B = os.path.join(HERE, "fixtures", "tool14_p171b_pc_variance_source_20261207.json")
P171C = os.path.join(HERE, "fixtures", "tool14_p171c_w1c_k_sweep_20261207.json")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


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
    def test_fixture_is_complete_and_reports_the_pilot_shifts(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])
        by_id = {c["id"]: c for c in report["codecs"]}
        self.assertEqual(by_id["fp16"]["unstable"], [])
        self.assertEqual(by_id["int8_tok"]["unstable"], ["nspk"])
        self.assertAlmostEqual(by_id["int8_tok"]["shifts"]["nspk"], 27)
        self.assertAlmostEqual(by_id["int4_tok"]["shifts"]["pr_c"], 6.044905339976552)
        self.assertAlmostEqual(by_id["int4_tok"]["shifts"]["nspk"], 1)
        self.assertIn("pr_c", by_id["int4_tok"]["unstable"])
        self.assertIn("pr_m", by_id["int4_tok"]["unstable"])
        self.assertNotIn("nspk", by_id["int4_tok"]["unstable"])
        diffs = {d["statistic"]: d for d in report["population_differences"]}
        self.assertTrue(diffs["pr_c"]["real"])
        self.assertFalse(diffs["nspk"]["real"])
        self.assertEqual(report["content_pc1_from"], "full_covariance")
        self.assertTrue(any("8-bit" in n for n in report["notes"]))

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

    def test_missing_bit_depth_fails(self):
        def mutate(card):
            card["caches"][0]["bit_depth"] = None
        self._fail(mutate, "bit depth")

    def test_missing_forward_dtype_fails(self):
        def mutate(card):
            card["caches"][0]["forward_dtype"] = None
        self._fail(mutate, "forward dtype")

    def test_retained_cache_without_hash_fails(self):
        def mutate(card):
            card["caches"][0]["retained"] = True
            card["caches"][0]["cache_hash"] = None
        self._fail(mutate, "cache hash")

    def test_reading_without_cache_id_fails(self):
        def mutate(card):
            card["readings"][0]["cache_id"] = None
        self._fail(mutate, "does not name the cache")

    def test_missing_half_split_floor_fails(self):
        def mutate(card):
            del card["floors"]["half_split"]
        self._fail(mutate, "half-split")

    def test_population_difference_without_permutation_floor_fails(self):
        def mutate(card):
            del card["floors"]["label_permutation"]
        self._fail(mutate, "permutation")

    def test_unjustified_real_difference_fails(self):
        def mutate(card):
            for item in card["population_differences"]:
                if item["statistic"] == "nspk":
                    item["real"] = True
        self._fail(mutate, "calls the population difference real")

    def test_missing_codec_shifts_fails(self):
        def mutate(card):
            del card["codecs"][1]["shift_vs_fp32"]
        self._fail(mutate, "shifts from an fp32")

    def test_unjustified_codec_stable_flag_fails(self):
        def mutate(card):
            for codec in card["codecs"]:
                if codec["id"] == "int8_tok":
                    codec["codec_stable"]["nspk"] = True
        self._fail(mutate, "codec-stable")

    def test_content_pc1_from_subsample_fails(self):
        def mutate(card):
            card["content_pc1_from"] = "subsample"
        self._fail(mutate, "subsample")

    def test_missing_unexplained_8bit_vs_4bit_note_fails(self):
        def mutate(card):
            card["spike_count_not_monotone_in_bit_depth"] = False
            card["notes"] = []
            card["unexplained"] = ""
        self._fail(mutate, "8-bit moved the spike count")

    def test_complete_card_is_not_rejected(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])


class TestFromPilot(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(PILOT), "re-run pilot JSON is not on this machine")
    def test_from_pilot_matches_the_fixture(self):
        with open(PILOT, encoding="utf-8") as f:
            emitted = C.cards_from_pilot(json.load(f), [load_json(P171), load_json(P171B), load_json(P171C)])
        fixture = load_card()
        self.assertEqual(emitted, fixture)

    def test_cli_from_pilot_roundtrip(self):
        if not os.path.exists(PILOT):
            self.skipTest("re-run pilot JSON is not on this machine")
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "card.json")
            result = run_cli(["--from-pilot", PILOT, "--projection", P171, P171B, P171C, "-o", out])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            with open(out, encoding="utf-8") as f:
                report = C.evaluate_card(json.load(f))
            self.assertTrue(report["complete"], report["issues"])


class TestProjectionCard(unittest.TestCase):
    """P171: projection rule, fit data, the k = 1, 2, 3, 5 rows and the unusual-token note."""

    def _fail(self, mutate, needle):
        card = load_card()
        mutate(card)
        report = C.evaluate_card(card)
        self.assertFalse(report["complete"], "planted defect was not reported: %s" % report["issues"])
        self.assertIn(needle, " ".join(report["issues"]))

    def _row(self, card, stat, k):
        return next(r for r in card["content_projection"]["stats"][stat]["k_rows"] if r["k"] == k)

    def test_shipped_values_are_the_pilot_values_as_found(self):
        report = C.evaluate_card(load_card())
        self.assertTrue(report["complete"], report["issues"])
        proj = report["content_projection"]
        self.assertEqual([r["k"] for r in proj["pr_c"]["k_rows"]], [1, 2, 3, 5])
        got = [round(r["diff"], 2) for r in proj["pr_c"]["k_rows"]]
        self.assertEqual(got, [3.08, 9.86, 9.42, 8.88])
        got = [round(r["diff"], 2) for r in proj["pr_m"]["k_rows"]]
        self.assertEqual(got, [8.69, 9.34, 8.99, 7.34])
        self.assertAlmostEqual(proj["pr_c"]["range"][0], 3.083493946753279)
        self.assertAlmostEqual(proj["pr_c"]["range"][1], 9.863541394145557)
        self.assertTrue(proj["pr_c"]["real_at_every_k"])
        self.assertTrue(proj["pr_m"]["real_at_every_k"])
        # w1c is not above its floor at k = 1, so it is not "real at every k"
        self.assertFalse(proj["w1c"]["real_at_every_k"])
        self.assertEqual([r["real"] for r in proj["w1c"]["k_rows"]], [False, True, True, True])

    def test_card_states_fit_data_basis_cosine_and_unusual_tokens(self):
        block = load_card()["content_projection"]
        self.assertIn("own rows", block["fit_data"])
        self.assertEqual(block["k_grid"], [1, 2, 3, 5])
        pr_c = block["stats"]["pr_c"]
        self.assertEqual(pr_c["basis"], "own_sample")
        self.assertEqual(pr_c["massive_rows"], {"sci": 9, "rec": 16})
        self.assertGreater(pr_c["pc1_variance_share_from_massive_rows"]["sci"], 0.99)
        self.assertGreater(pr_c["pc1_cosine_between_populations"], 0.99)
        pr_m = block["stats"]["pr_m"]
        self.assertLess(pr_m["pc1_cosine_between_populations"], 0.99)
        self.assertAlmostEqual(pr_m["pooled_k1"]["diff"], 8.726421539962672)
        self.assertFalse(pr_m["massive_rows_kept"])

    def test_missing_projection_block_fails(self):
        self._fail(lambda c: c.pop("content_projection"), "content_projection is missing")

    def test_full_covariance_alone_no_longer_passes(self):
        def mutate(card):
            card["content_projection"] = {}
        self._fail(mutate, "content_projection is missing")

    def test_missing_fit_data_fails(self):
        def mutate(card):
            card["content_projection"]["fit_data"] = ""
        self._fail(mutate, "which data the removed components were fit on")

    def test_missing_rule_fails(self):
        def mutate(card):
            del card["content_projection"]["rule"]
        self._fail(mutate, "projection rule")

    def test_k_grid_without_k5_fails(self):
        def mutate(card):
            card["content_projection"]["k_grid"] = [1, 2, 3]
        self._fail(mutate, "k = 1, 2, 3 and 5")

    def test_statistic_without_k_rows_fails(self):
        def mutate(card):
            del card["content_projection"]["stats"]["pr_c"]
        self._fail(mutate, "pr_c: population difference is shown without")

    def test_missing_k_row_fails(self):
        def mutate(card):
            rows = card["content_projection"]["stats"]["pr_c"]["k_rows"]
            card["content_projection"]["stats"]["pr_c"]["k_rows"] = [r for r in rows if r["k"] != 3]
        self._fail(mutate, "no row for k = 3")

    def test_invalid_basis_fails(self):
        def mutate(card):
            card["content_projection"]["stats"]["pr_c"]["basis"] = "whatever"
        self._fail(mutate, "basis must be one of")

    def test_missing_rows_rule_fails(self):
        def mutate(card):
            card["content_projection"]["stats"]["pr_m"]["rows_rule"] = ""
        self._fail(mutate, "which rows enter")

    def test_wrong_real_flag_on_a_k_row_fails(self):
        def mutate(card):
            self._row(card, "w1c", 1)["real"] = True
        self._fail(mutate, "w1c k = 1: card says real=True")

    def test_diff_that_is_not_sci_minus_rec_fails(self):
        def mutate(card):
            self._row(card, "pr_c", 2)["diff"] = 1.0
        self._fail(mutate, "diff is not sci minus rec")

    def test_real_claim_that_fails_at_one_k_fails(self):
        def mutate(card):
            st = card["content_projection"]["stats"]["pr_c"]
            row = self._row(card, "pr_c", 5)
            row["perm_p95"] = 20.0
            row["real"] = False
            st["real_at_every_k"] = True
        self._fail(mutate, "above its floor at every k")

    def test_population_difference_called_real_but_fails_a_k_fails(self):
        def mutate(card):
            row = self._row(card, "pr_m", 5)
            row["perm_p95"] = 20.0
            row["real"] = False
            card["content_projection"]["stats"]["pr_m"]["real_at_every_k"] = False
        self._fail(mutate, "pr_m: card calls the population difference real")

    def test_quoted_range_must_match_rows(self):
        def mutate(card):
            card["content_projection"]["stats"]["pr_c"]["range"]["max"] = 3.1
        self._fail(mutate, "quoted range does not match")

    def test_missing_range_fails(self):
        def mutate(card):
            del card["content_projection"]["stats"]["pr_c"]["range"]
        self._fail(mutate, "quoted as a range over k")

    def test_missing_cosine_fails(self):
        def mutate(card):
            del card["content_projection"]["stats"]["pr_c"]["pc1_cosine_between_populations"]
        self._fail(mutate, "cosine is missing")

    def test_low_cosine_without_pooled_row_fails(self):
        def mutate(card):
            del card["content_projection"]["stats"]["pr_m"]["pooled_k1"]
        self._fail(mutate, "pooled-basis row is required")

    def test_unusual_tokens_not_counted_fails(self):
        def mutate(card):
            del card["content_projection"]["stats"]["pr_c"]["massive_rows"]
        self._fail(mutate, "say how many")

    def test_unusual_token_variance_share_missing_fails(self):
        def mutate(card):
            del card["content_projection"]["stats"]["pr_c"]["pc1_variance_share_from_massive_rows"]
        self._fail(mutate, "how much of PC1")

    def _not_yet_run(self, card, stat, k, reason="needs a GPU run"):
        row = self._row(card, stat, k)
        for f in ("sci", "rec", "diff", "perm_p95", "real"):
            row.pop(f, None)
        row["status"] = "not_yet_run"
        if reason is not None:
            row["reason"] = reason
        stats = card["content_projection"]["stats"][stat]
        runs = [r["diff"] for r in stats["k_rows"] if r.get("status") == "run"]
        stats["range"] = {"min": min(runs), "max": max(runs)}
        stats["real_at_every_k"] = False
        for item in card["population_differences"]:
            if item["statistic"] == stat:
                item["real"] = False

    def test_not_yet_run_with_a_reason_is_accepted_and_is_not_real_at_every_k(self):
        card = load_card()
        self._not_yet_run(card, "pr_c", 5)
        report = C.evaluate_card(card)
        self.assertTrue(report["complete"], report["issues"])
        self.assertEqual(report["content_projection"]["pr_c"]["not_yet_run"], [5])
        self.assertFalse(report["content_projection"]["pr_c"]["real_at_every_k"])

    def test_not_yet_run_without_a_reason_fails(self):
        card = load_card()
        self._not_yet_run(card, "pr_c", 5, reason=None)
        report = C.evaluate_card(card)
        self.assertIn("must say why", " ".join(report["issues"]))

    def test_value_filled_in_for_a_not_yet_run_k_fails(self):
        card = load_card()
        self._not_yet_run(card, "pr_c", 5)
        self._row(card, "pr_c", 5)["diff"] = 8.9
        report = C.evaluate_card(card)
        self.assertIn("filled in for a k that is marked not yet run", " ".join(report["issues"]))

    def test_real_claimed_with_a_k_not_yet_run_fails(self):
        card = load_card()
        self._not_yet_run(card, "pr_c", 5)
        card["content_projection"]["stats"]["pr_c"]["real_at_every_k"] = True
        for item in card["population_differences"]:
            if item["statistic"] == "pr_c":
                item["real"] = True
        report = C.evaluate_card(card)
        self.assertFalse(report["complete"])
        self.assertIn("above its floor at every k", " ".join(report["issues"]))

    def test_projection_builder_rejects_the_wrong_pilot(self):
        with self.assertRaises(C.CardError):
            C.content_projection_from_pilots({}, {}, {})

    def test_cli_prints_the_k_rows(self):
        result = run_cli([FIXTURE])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        doc = json.loads(result.stdout)
        self.assertEqual(len(doc["content_projection"]["pr_c"]["k_rows"]), 4)

    def test_cli_exits_1_on_a_card_without_the_projection_block(self):
        card = load_card()
        del card["content_projection"]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "old.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(card, f)
            result = run_cli([path])
        self.assertEqual(result.returncode, 1)
        self.assertIn("content_projection is missing", result.stderr)


PROJECTION_COPY = (
    "Principal components removed were fit on each population's own rows. "
    "Nine unusual tokens in sci and sixteen in rec carry PC1. "
    "k = 1: 3.08, 8.69, 0.0007. k = 2: 9.86, 9.34, 0.0043. k = 3: 9.42, 8.99, 0.0028. "
    "k = 5: 8.88, 7.34, 0.0029."
)


class TestProjectionHtml(unittest.TestCase):
    BASE = (
        '<section id="census-cache-controls"><p>Controls card: cache storage and a resampling floor. '
        "16-bit stayed below the floor. 4-bit content participation ratio +6.04. "
        "8-bit moved the spike count more than 4-bit did (+27 vs +1). "
        "Principal components removed were fit on each population's own rows. "
        "Nine unusual tokens in sci and sixteen in rec carry PC1. %s</p></section>"
    )
    TABLE = (
        "k = 1: 3.08, 8.69, 0.0007. k = 2: 9.86, 9.34, 0.0043. k = 3: 9.42, 8.99, 0.0028. "
        "k = 5: 8.88, 7.34, 0.0029."
    )

    def test_complete_projection_copy_passes(self):
        self.assertEqual(C.check_html(self.BASE % self.TABLE, load_card()), [])

    def test_missing_k_value_fails(self):
        issues = C.check_html(self.BASE % self.TABLE.replace("9.86", "9.9"), load_card())
        self.assertTrue(any("pr_c difference at k = 2" in i for i in issues), issues)

    def test_missing_k_label_fails(self):
        issues = C.check_html(self.BASE % self.TABLE.replace("k = 5", "five"), load_card())
        self.assertTrue(any("k = 5" in i for i in issues), issues)

    def test_missing_unusual_token_count_fails(self):
        html = (self.BASE % self.TABLE).replace("Nine unusual tokens in sci and sixteen in rec", "Some tokens")
        issues = C.check_html(html, load_card())
        self.assertTrue(any("unusual-token count" in i for i in issues), issues)

    def test_missing_fit_data_phrase_fails(self):
        html = (self.BASE % self.TABLE).replace("Principal components removed were fit on each population's own rows.", "")
        issues = C.check_html(html, load_card())
        self.assertTrue(any("principal component" in i for i in issues), issues)


class TestHtmlCheck(unittest.TestCase):
    def test_missing_card_anchor_fails(self):
        issues = C.check_html("<html><p>no card here</p></html>", load_card())
        self.assertTrue(any("census-cache-controls" in i for i in issues))

    def test_complete_snippet_passes(self):
        html = """
        <section id="census-cache-controls">
          <h4>Controls card</h4>
          <p>Every census reading records how its cache was stored and is
          checked against a resampling baseline (half-split and permutation
          floors). 16-bit storage stayed below the floor. 4-bit moved the
          content participation ratio +6.04. 8-bit moved the spike count more
          than 4-bit did (+27 vs +1). %s</p>
        </section>
        """
        issues = C.check_html(html % PROJECTION_COPY, load_card())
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
                    '<section id="census-cache-controls"><p>Controls card: '
                    "cache storage and a resampling floor. 16-bit stayed below "
                    "the floor. 4-bit content participation ratio +6.04. "
                    "8-bit moved the spike count more than 4-bit did "
                    "(+27 vs +1). " + PROJECTION_COPY + "</p></section>"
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
            strcache = w("strcache.json", '{"caches": ["x"]}')
            strreading = w("strreading.json", '{"caches": [{}], "readings": ["x"]}')
            strcodec = w("strcodec.json", '{"codecs": ["x"]}')
            cases = [
                [missing],
                [notjson],
                [notobj],
                [strcache],
                [strreading],
                [strcodec],
                ["--from-pilot", missing],
                ["--from-pilot", notobj],
                ["--check-html", missing, "--card", FIXTURE],
                ["--check-html", FIXTURE, "--card", missing],
                ["--check-html", FIXTURE, "--card", notobj],
            ]
            for args in cases:
                result = run_cli(args)
                self.assertEqual(result.returncode, 1, (args, result.stdout + result.stderr))
                self.assertNotIn("Traceback", result.stderr, args)
                self.assertIn("census_cache_card:", result.stderr, args)


if __name__ == "__main__":
    unittest.main()
