"""P170: plant each defect the proposal names and require the checker to fire; a complete card passes."""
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
import translation_lens_card as tl  # noqa: E402

FX = os.path.join(HERE, "fixtures")
CARD = os.path.join(FX, "translation_lens_card_brown_p170.json")
RERUN = os.path.join(FX, "tool09_p170_landing_rerun_20261204.json")
COVERAGE = os.path.join(FX, "tool09_p170_landing_coverage_20261204.json")


def load_card():
    with open(CARD, encoding="utf-8") as f:
        return json.load(f)


def size(card, n):
    return next(r for r in card["size_curve"] if r["sentences"] == n)


def issues(card):
    return tl.evaluate_card(card)["issues"]


HTML = """<section id="aperture"><div class="rr-controls-card" id="translation-lens-controls">
<p>Re-seed floor, agreement, unassigned, corpus floor, shuffled tags; otherwise groups not named.
Margin 0.05. A word seen fewer than 5 times is left unassigned.</p>
<table>
<tr><td>500</td><td>0.37</td><td>0.56</td></tr>
<tr><td>1,000</td><td>0.35</td><td>0.61</td></tr>
<tr><td>3,000</td><td>0.35</td><td>0.68</td></tr>
<tr><td>10,000</td><td>0.51</td><td>0.71</td></tr>
<tr><td>30,000</td><td>0.69</td><td>0.71</td></tr>
<tr><td>57,340</td><td>one sample</td><td>0.72</td></tr>
</table></div></section>"""


class TestShippedCard(unittest.TestCase):
    def test_complete(self):
        r = tl.evaluate_card(load_card())
        self.assertTrue(r["complete"], r["issues"])

    def test_corpus_floor_is_30000(self):
        r = tl.evaluate_card(load_card())
        self.assertEqual(r["corpus_floor"], 30000)
        self.assertTrue(r["names_groups_licensed"])

    def test_beats_null_everywhere_but_reproduces_only_at_30000(self):
        r = tl.evaluate_card(load_card())
        self.assertTrue(all(d["beats_null"] for d in r["sizes"]))
        self.assertEqual([d["sentences"] for d in r["sizes"] if d["membership_reproduces"]], [30000])

    def test_setting_stable_at_every_size(self):
        self.assertTrue(all(d["setting_stable"] for d in tl.evaluate_card(load_card())["sizes"]))

    def test_rerun_figures(self):
        c = load_card()
        self.assertAlmostEqual(size(c, 1000)["between_sample_agreement"], 0.3546, places=3)
        self.assertAlmostEqual(size(c, 30000)["between_sample_agreement"], 0.6910, places=3)
        self.assertAlmostEqual(size(c, 30000)["reseed_floor"], 0.7058, places=3)
        self.assertAlmostEqual(size(c, 57340)["reseed_floor"], 0.7209, places=3)
        self.assertEqual([s["assigned"] for s in size(c, 1000)["samples"]], [392, 381, 414])

    def test_disjoint_where_possible(self):
        c = load_card()
        for n in (500, 1000, 3000, 10000):
            self.assertEqual(size(c, n)["design"], "disjoint")
            self.assertEqual(size(c, n)["mean_pair_overlap"], 0.0)
        self.assertEqual(size(c, 30000)["design"], "independent (overlapping)")

    def test_thresholds_declared(self):
        self.assertEqual(load_card()["thresholds"], {"floor_margin": 0.05, "min_samples": 3, "min_sizes": 4, "min_count": 5})

    def test_from_pilot_rebuilds_the_shipped_card(self):
        with open(RERUN) as a, open(COVERAGE) as b:
            card = tl.card_from_pilot(json.load(a), json.load(b))
        self.assertEqual(json.loads(json.dumps(card)), load_card())

    def test_cli(self):
        p = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "translation_lens_card.py"), CARD], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)


class TestPlantedDefects(unittest.TestCase):
    def assertFires(self, card, needle):
        got = issues(card)
        self.assertTrue(any(needle in i for i in got), (needle, got))

    def test_too_few_samples(self):
        c = load_card(); r = size(c, 1000); r["samples"] = r["samples"][:2]
        self.assertFires(c, "at least 3 independent")

    def test_overlapping_when_disjoint_fits(self):
        c = load_card(); size(c, 3000)["design"] = "independent (overlapping)"
        self.assertFires(c, "must be disjoint")

    def test_disjoint_claim_with_overlap(self):
        c = load_card(); size(c, 1000)["mean_pair_overlap"] = 0.1
        self.assertFires(c, "design says disjoint")

    def test_overlap_missing(self):
        c = load_card(); del size(c, 30000)["mean_pair_overlap"]
        self.assertFires(c, "mean_pair_overlap missing")

    def test_missing_reseed_floor(self):
        c = load_card(); del size(c, 10000)["reseed_floor_pairs"]
        self.assertFires(c, "re-seed floor")

    def test_floor_not_mean(self):
        c = load_card(); size(c, 10000)["reseed_floor"] += 0.01
        self.assertFires(c, "not the mean")

    def test_agreement_not_mean(self):
        c = load_card(); size(c, 1000)["between_sample_agreement"] = 0.7
        self.assertFires(c, "not the mean")

    def test_missing_agreement(self):
        c = load_card(); del size(c, 1000)["agreement_pairs"]
        self.assertFires(c, "agreement pairs are required")

    def test_agreement_with_one_sample(self):
        c = load_card(); size(c, 57340)["between_sample_agreement"] = 0.7
        self.assertFires(c, "fewer than 3 samples")

    def test_too_few_sizes(self):
        c = load_card(); c["size_curve"] = c["size_curve"][-3:]
        self.assertFires(c, "at least 4 corpus fractions")

    def test_sizes_out_of_order(self):
        c = load_card(); c["size_curve"].reverse()
        self.assertFires(c, "ascending")

    def test_missing_null(self):
        c = load_card(); del size(c, 500)["samples"][0]["null_p95"]
        self.assertFires(c, "null_p95")

    def test_beats_null_overstated(self):
        c = load_card(); size(c, 500)["samples"][1]["null_p95"] = 0.99
        self.assertFires(c, "beats_null says True")

    def test_setting_stability_overstated(self):
        c = load_card(); size(c, 1000)["samples"][2]["best_setting"] = "bag_w1"
        self.assertFires(c, "setting_stable says True")

    def test_membership_overstated(self):
        c = load_card(); size(c, 10000)["membership_reproduces"] = True
        self.assertFires(c, "membership_reproduces says True")

    def test_membership_recomputed_from_pairs(self):
        c = load_card(); r = size(c, 30000); r["agreement_pairs"] = [0.6, 0.6, 0.6]; r["between_sample_agreement"] = 0.6
        self.assertFires(c, "membership_reproduces says True")

    def test_missing_coverage(self):
        c = load_card(); del size(c, 1000)["samples"][0]["symbol_counts"]
        self.assertFires(c, "per-symbol coverage")

    def test_under_covered_symbols_assigned(self):
        c = load_card(); s = size(c, 1000)["samples"][0]; s["assigned"] = 1000; s["unassigned"] = 0
        self.assertFires(c, "do not match the coverage")

    def test_corpus_floor_too_low(self):
        c = load_card(); c["corpus_floor"] = {"sentences": 1000}
        self.assertFires(c, "corpus_floor says")

    def test_names_groups_below_floor(self):
        c = load_card(); c["claim"]["at_sentences"] = 10000
        self.assertFires(c, "below the corpus floor")

    def test_unnamed_reading_must_say_so(self):
        c = load_card(); c["claim"] = {"names_groups": False, "at_sentences": 10000, "text": "a reading"}
        self.assertFires(c, "groups not named")

    def test_unnamed_reading_saying_so_passes(self):
        c = load_card(); c["claim"] = {"names_groups": False, "at_sentences": 10000, "text": "groups not named at 10,000"}
        self.assertEqual(issues(c), [])

    def test_no_floor_means_no_names(self):
        c = load_card(); r = size(c, 30000); r["agreement_pairs"] = [0.6] * 3; r["between_sample_agreement"] = 0.6
        r["membership_reproduces"] = False; c["corpus_floor"] = None
        self.assertFires(c, "below the corpus floor")

    def test_threshold_changed(self):
        c = load_card(); c["thresholds"]["floor_margin"] = 0.1
        self.assertFires(c, "floor_margin")

    def test_metric_undeclared(self):
        c = load_card(); del c["agreement_metric"]
        self.assertFires(c, "agreement_metric")

    def test_banned_word(self):
        c = load_card(); c["claim"]["text"] += "; solved"
        self.assertFires(c, "banned")


class TestHtml(unittest.TestCase):
    def test_complete_html(self):
        self.assertEqual(tl.check_html(HTML, load_card()), [])

    def test_missing_block(self):
        self.assertIn("no element", tl.check_html("<p>x</p>")[0])

    def test_missing_floor_figure(self):
        self.assertTrue(any("30,000 lacks re-seed floor 0.71" in i for i in tl.check_html(HTML.replace("<td>0.69</td><td>0.71</td>", "<td>0.69</td><td>x</td>"), load_card())))

    def test_missing_agreement_figure(self):
        self.assertTrue(any("lacks agreement 0.69" in i for i in tl.check_html(HTML.replace("0.69", "0.6"), load_card())))

    def test_missing_row(self):
        self.assertTrue(any("no table row for 3,000" in i for i in tl.check_html(HTML.replace("<td>3,000</td>", "<td>3k</td>"), load_card())))

    def test_missing_phrase(self):
        self.assertTrue(any("groups not named" in i for i in tl.check_html(HTML.replace("groups not named", "x"), load_card())))

    def test_missing_threshold(self):
        self.assertTrue(any("fewer than 5 times" in i for i in tl.check_html(HTML.replace("fewer than 5 times", "rarely"), load_card())))

    def test_html_cli(self):
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
            f.write(HTML)
        try:
            p = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "translation_lens_card.py"), "--check-html", f.name, "--card", CARD], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
        finally:
            os.unlink(f.name)


if __name__ == "__main__":
    unittest.main()
