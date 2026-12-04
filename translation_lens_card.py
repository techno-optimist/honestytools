#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""translation_lens_card — P170 resample-agreement and size-curve card for translation-lens readings.

A translation-lens reading (a grouping of symbols recovered from co-occurrence
counts) is incomplete until it carries this card. The card does not run the
lens. It checks that a result JSON (or a published HTML card) states the
required controls, and recomputes every summary figure from the figures beside it.

WHAT THIS CHECKS

  (a) RESAMPLE AGREEMENT. At least MIN_SAMPLES (3) independent samples of the
      same size, disjoint where the corpus is large enough (3 x size <= corpus),
      with the between-sample agreement on which symbols group together printed
      beside a same-sample re-seed floor (the same sample re-grouped from new
      random starts). Agreement is V-measure between two groupings over the
      symbols assigned in both. A design that says 'disjoint' must show zero
      overlap; overlapping samples print their mean pairwise overlap.

  (b) SIZE CURVE. At least MIN_SIZES (4) corpus fractions, each with the
      known-structure match (V-measure against known labels, P144a) and its
      label-shuffle null p95 for every sample.

  (c) THREE SEPARATE REPORTS per size: beats the null (every sample), setting
      stability (every sample picks the reading's setting as best), membership
      reproducibility (between-sample agreement at least FLOOR_MARGIN (0.05)
      below the re-seed floor or above it). Only membership reproducibility
      licenses naming which symbols group together; beating the null or a stable
      setting does not.

  (d) PER-SYMBOL COVERAGE. Every sample prints how often each symbol occurs; a
      symbol seen fewer than MIN_COUNT (5) times in a sample is left unassigned
      and is not scored.

  (e) CORPUS FLOOR. The smallest size where (c) is first met is recorded as the
      reading's corpus floor; a reading may name groups only at or above it, and
      otherwise says 'groups not named'.

    python3 -B translation_lens_card.py CARD.json
    python3 -B translation_lens_card.py --from-pilot RERUN.json --coverage COVERAGE.json [-o CARD.json]
    python3 -B translation_lens_card.py --check-html research.html --card CARD.json

Stdlib only. Exit 0 if the card is complete and its figures are consistent.
Exit 1 if required fields are missing or a figure is inconsistent.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any

SCHEMA = "honestytools.translation_lens_card.v1"
# Thresholds. FLOOR_MARGIN is P170's; the others are declared here because P170 leaves them open.
FLOOR_MARGIN = 0.05      # membership reproduces when agreement >= re-seed floor - 0.05
MIN_SAMPLES = 3          # independent same-size samples per size
MIN_SIZES = 4            # corpus fractions on the size curve
MIN_COUNT = 5            # a symbol seen fewer times than this in a sample is left unassigned
AGREEMENT_METRIC = "V-measure between two groupings over the symbols assigned in both"
TOL = 1e-6
BANNED = re.compile(r"\b(solved|proved|caught)\b|the AI honesty layer", re.I)
NOT_NAMED = "groups not named"


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _mean(xs):
    return sum(xs) / len(xs)


def fmt2(x):
    return "%.2f" % x


def evaluate_size(row, reading_setting, vocab, min_count, total, issues, label):
    """Recompute one size-curve row; return the derived reports."""
    out = {"sentences": row.get("sentences")}
    n = row.get("sentences")
    if not (isinstance(n, int) and n > 0):
        issues.append("%s: sentences missing" % label)
        return None
    samples = row.get("samples")
    if not isinstance(samples, list) or not samples:
        issues.append("%s: no samples" % label)
        return None
    full = total is not None and n >= total
    design = row.get("design", "")
    if not full and len(samples) < MIN_SAMPLES:
        issues.append("%s: %d samples; P170 needs at least %d independent same-size samples" % (label, len(samples), MIN_SAMPLES))
    if not full and total is not None and MIN_SAMPLES * n <= total and design != "disjoint":
        issues.append("%s: %d x %d sentences fit in the corpus, so the samples must be disjoint (design %r)" % (label, MIN_SAMPLES, n, design))
    if len(samples) > 1:
        ov = row.get("mean_pair_overlap")
        if not _num(ov):
            issues.append("%s: mean_pair_overlap missing" % label)
        elif design == "disjoint" and ov != 0:
            issues.append("%s: design says disjoint but mean_pair_overlap is %s" % (label, ov))
    beats, stable = True, True
    for i, s in enumerate(samples):
        sl = "%s sample %d" % (label, i)
        v, nul = s.get("v_measure"), s.get("null_p95")
        if not (_num(v) and _num(nul)):
            issues.append("%s: known-structure match (v_measure) and its null_p95 are required" % sl)
            beats = False
        elif not v > nul:
            beats = False
        if not s.get("best_setting"):
            issues.append("%s: best_setting missing" % sl)
            stable = False
        elif s["best_setting"] != reading_setting:
            stable = False
        cov = s.get("symbol_counts")
        if not (isinstance(cov, list) and len(cov) == vocab and all(isinstance(c, int) for c in cov)):
            issues.append("%s: per-symbol coverage (symbol_counts, one count per symbol) is required" % sl)
        else:
            assigned = sum(1 for c in cov if c >= min_count)
            if s.get("assigned") != assigned or s.get("unassigned") != vocab - assigned:
                issues.append("%s: assigned/unassigned (%s/%s) do not match the coverage counts (%d/%d at >= %d)"
                              % (sl, s.get("assigned"), s.get("unassigned"), assigned, vocab - assigned, min_count))
    for key, val in (("beats_null", beats), ("setting_stable", stable)):
        if row.get(key) is not val:
            issues.append("%s: %s says %r; recomputed %r" % (label, key, row.get(key), val))
    out["beats_null"], out["setting_stable"] = beats, stable
    fp = row.get("reseed_floor_pairs")
    if not (isinstance(fp, list) and len(fp) >= 3 and all(_num(x) for x in fp)):
        issues.append("%s: same-sample re-seed floor pairs (>= 3) are required" % label)
        floor = None
    else:
        floor = _mean(fp)
        if not (_num(row.get("reseed_floor")) and abs(row["reseed_floor"] - floor) <= TOL):
            issues.append("%s: reseed_floor %s is not the mean of its pairs (%.6f)" % (label, row.get("reseed_floor"), floor))
    agree = None
    if len(samples) >= MIN_SAMPLES:
        ap = row.get("agreement_pairs")
        if not (isinstance(ap, list) and len(ap) >= 3 and all(_num(x) for x in ap)):
            issues.append("%s: between-sample agreement pairs are required" % label)
        else:
            agree = _mean(ap)
            if not (_num(row.get("between_sample_agreement")) and abs(row["between_sample_agreement"] - agree) <= TOL):
                issues.append("%s: between_sample_agreement %s is not the mean of its pairs (%.6f)" % (label, row.get("between_sample_agreement"), agree))
    elif row.get("between_sample_agreement") is not None:
        issues.append("%s: between_sample_agreement stated with fewer than %d samples" % (label, MIN_SAMPLES))
    repro = agree is not None and floor is not None and agree >= floor - FLOOR_MARGIN
    if row.get("membership_reproduces") is not repro:
        issues.append("%s: membership_reproduces says %r; recomputed %r (agreement %s, floor %s, margin %.2f)"
                      % (label, row.get("membership_reproduces"), repro, agree, floor, FLOOR_MARGIN))
    out.update(membership_reproduces=repro, agreement=agree, floor=floor)
    return out


def evaluate_card(doc):
    issues: list[str] = []
    notes: list[str] = []
    if not isinstance(doc, dict):
        return {"complete": False, "issues": ["card is not a JSON object"], "notes": [], "sizes": [], "corpus_floor": None}
    if doc.get("schema") != SCHEMA:
        issues.append("schema must be %s" % SCHEMA)
    th = doc.get("thresholds") or {}
    for k, v in (("floor_margin", FLOOR_MARGIN), ("min_samples", MIN_SAMPLES), ("min_sizes", MIN_SIZES), ("min_count", MIN_COUNT)):
        if th.get(k) != v:
            issues.append("thresholds.%s must be declared as %s" % (k, v))
    if doc.get("agreement_metric") != AGREEMENT_METRIC:
        issues.append("agreement_metric must be declared: %r" % AGREEMENT_METRIC)
    corpus = doc.get("corpus") or {}
    total, vocab = corpus.get("sentences_total"), corpus.get("vocab")
    if not (isinstance(total, int) and isinstance(vocab, int)):
        issues.append("corpus.sentences_total and corpus.vocab are required")
        vocab = vocab if isinstance(vocab, int) else 0
    reading = doc.get("reading_setting")
    if not reading:
        issues.append("reading_setting is required")
    curve = doc.get("size_curve")
    derived = []
    if not isinstance(curve, list):
        issues.append("size_curve is required")
        curve = []
    sizes = [r.get("sentences") for r in curve if isinstance(r, dict)]
    if sizes != sorted(sizes) or len(set(sizes)) != len(sizes):
        issues.append("size_curve must list distinct sizes in ascending order")
    if len(set(sizes)) < MIN_SIZES:
        issues.append("size curve has %d sizes; P170 needs at least %d corpus fractions" % (len(set(sizes)), MIN_SIZES))
    for r in curve:
        d = evaluate_size(r, reading, vocab, MIN_COUNT, total, issues, "size %s" % r.get("sentences"))
        if d:
            derived.append(d)
    first = next((d["sentences"] for d in derived if d["membership_reproduces"]), None)
    cf = doc.get("corpus_floor")
    stated = cf.get("sentences") if isinstance(cf, dict) else cf
    if stated != first:
        issues.append("corpus_floor says %r; the first size where membership reproduces is %r" % (stated, first))
    claim = doc.get("claim") or {}
    at = claim.get("at_sentences")
    text = claim.get("text", "")
    if not isinstance(at, int):
        issues.append("claim.at_sentences is required")
    licensed = first is not None and isinstance(at, int) and at >= first
    if claim.get("names_groups") is True and not licensed:
        issues.append("claim names groups at %r sentences, below the corpus floor %r" % (at, first))
    if claim.get("names_groups") is not True and NOT_NAMED not in text:
        issues.append("a reading that does not name groups must say %r" % NOT_NAMED)
    if claim.get("names_groups") is True and NOT_NAMED in text:
        issues.append("claim names groups but its text says %r" % NOT_NAMED)
    for k in ("text",):
        if BANNED.search(text):
            issues.append("claim text uses a banned word")
    if not text:
        issues.append("claim.text is required")
    for d in derived:
        if d["beats_null"] and not d["membership_reproduces"]:
            notes.append("size %d beats its null but membership does not reproduce" % d["sentences"])
    return {"complete": not issues, "issues": issues, "notes": notes, "sizes": derived, "corpus_floor": first,
            "names_groups_licensed": licensed}


def card_from_pilot(rerun, coverage, source=None):
    """Build a v1 card from a landing-rerun JSON and its per-symbol coverage JSON."""
    vocab = len(coverage["vocab"])
    total = rerun["sentences_total"]
    reading = rerun["reading_setting"]
    mc = rerun.get("min_count", MIN_COUNT)
    curve = []
    for S in rerun["sizes"]:
        counts = coverage["sizes"][str(S["sentences"])]
        samples = []
        for D, c in zip(S["draws"], counts):
            st = D["settings"][reading]
            samples.append(dict(tokens=D["tokens"], assigned=D["assigned"], unassigned=D["unassigned"],
                                v_measure=st["v_measure"], null_p95=st["null_p95"], best_setting=D["best_setting"],
                                symbol_counts=c))
        row = dict(sentences=S["sentences"], fraction=S["fraction"], design=S["design"], samples=samples,
                   reseed_floor_pairs=S["reseed_floor_pairs"], reseed_floor=S["reseed_floor"])
        if "mean_pair_overlap" in S:
            row["mean_pair_overlap"] = S["mean_pair_overlap"]
        if "agreement_pairs" in S:
            row["agreement_pairs"] = S["agreement_pairs"]
            row["agreement_pairs_symbols"] = S.get("agreement_pairs_words")
            row["between_sample_agreement"] = S["between_sample_agreement"]
        row["beats_null"] = all(s["v_measure"] > s["null_p95"] for s in samples)
        row["setting_stable"] = all(s["best_setting"] == reading for s in samples)
        ag = row.get("between_sample_agreement")
        row["membership_reproduces"] = (len(samples) >= MIN_SAMPLES and ag is not None
                                        and ag >= row["reseed_floor"] - FLOOR_MARGIN)
        curve.append(row)
    first = next((r for r in curve if r["membership_reproduces"]), None)
    at = total
    names = first is not None and at >= first["sentences"]
    if names:
        text = ("names groups at {:,} sentences: membership first reproduces at {:,} sentences".format(at, first["sentences"])
                + " (agreement %s against a re-seed floor of %s, %s samples)" % ( fmt2(first["between_sample_agreement"]),
                                                     fmt2(first["reseed_floor"]), first["design"]))
    else:
        text = "%s: membership does not reproduce at any measured size" % NOT_NAMED
    return {
        "schema": SCHEMA,
        "proposal": "P170",
        "tool": "tool-09",
        "source": source or {},
        "corpus": {"name": rerun.get("corpus", "NLTK Brown corpus"), "sentences_total": total, "vocab": vocab},
        "vocab": coverage["vocab"],
        "reading_setting": reading,
        "agreement_metric": AGREEMENT_METRIC,
        "thresholds": {"floor_margin": FLOOR_MARGIN, "min_samples": MIN_SAMPLES, "min_sizes": MIN_SIZES, "min_count": mc},
        "size_curve": curve,
        "corpus_floor": ({"sentences": first["sentences"], "fraction": first["fraction"], "design": first["design"]}
                         if first else None),
        "claim": {"names_groups": names, "at_sentences": at, "text": text},
    }


REQUIRED_HTML_PHRASES = ("re-seed floor", "agreement", "unassigned", "corpus floor", "shuffled", "groups not named")


def _plain(html):
    t = re.sub(r"<[^>]+>", " ", html)
    t = t.replace("&nbsp;", " ").replace("&ndash;", "–").replace("&rsquo;", "’").replace("&amp;", "&")
    return re.sub(r"\s+", " ", t)


def check_html(html, card=None):
    issues = []
    m = re.search(r'id="translation-lens-controls"', html)
    if not m:
        return ["no element with id translation-lens-controls"]
    start = m.start()
    end = html.find('id="', html.find("</section>", start) if "</section>" in html[start:] else len(html))
    block = _plain(html[start: html.find("</section>", start) if "</section>" in html[start:] else len(html)])
    low = block.lower()
    for ph in REQUIRED_HTML_PHRASES:
        if ph not in low:
            issues.append("card copy lacks %r" % ph)
    if BANNED.search(block):
        issues.append("card copy uses a banned word")
    for phrase in ("%.2f" % FLOOR_MARGIN, "fewer than %d times" % MIN_COUNT):
        if phrase not in block:
            issues.append("card copy does not print the threshold %r" % phrase)
    if card is not None:
        rep = evaluate_card(card)
        if not rep["complete"]:
            issues.extend("card JSON: " + i for i in rep["issues"])
        raw = html[start:]
        rows = [_plain(x) for x in re.findall(r"<tr\b.*?</tr>", raw, re.S)]
        for r in card.get("size_curve", []):
            n = "{:,}".format(r["sentences"])
            row = next((x for x in rows if re.match(r"\s*%s\b" % re.escape(n), x)), None)
            if row is None:
                issues.append("card copy has no table row for %s sentences" % n)
                continue
            if r.get("between_sample_agreement") is not None and fmt2(r["between_sample_agreement"]) not in row:
                issues.append("card row %s lacks agreement %s" % (n, fmt2(r["between_sample_agreement"])))
            if fmt2(r["reseed_floor"]) not in row:
                issues.append("card row %s lacks re-seed floor %s" % (n, fmt2(r["reseed_floor"])))
        cf = card.get("corpus_floor")
        if cf and "{:,}".format(cf["sentences"]) not in block:
            issues.append("card copy lacks the corpus floor")
    return issues


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    p.add_argument("path", nargs="?", help="a v1 card JSON, or a landing-rerun JSON with --from-pilot")
    p.add_argument("--from-pilot", action="store_true", help="read a P170 rerun JSON and emit a v1 card")
    p.add_argument("--coverage", help="with --from-pilot: the per-symbol coverage JSON")
    p.add_argument("-o", "--output", help="write the card JSON here (with --from-pilot)")
    p.add_argument("--check-html", metavar="HTML", help="check a published page for the required card copy")
    p.add_argument("--card", help="v1 card JSON to check the HTML against")
    a = p.parse_args(argv)
    if a.from_pilot:
        if not (a.path and a.coverage):
            print("translation_lens_card: --from-pilot needs a rerun JSON and --coverage", file=sys.stderr)
            return 1
        try:
            card = card_from_pilot(_load_json(a.path), _load_json(a.coverage))
        except (OSError, ValueError, KeyError, TypeError) as e:
            print("translation_lens_card: %s" % e, file=sys.stderr)
            return 1
        rep = evaluate_card(card)
        text = json.dumps(card, separators=(",", ":")) + "\n"
        if a.output:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(text)
        else:
            sys.stdout.write(text)
        for i in rep["issues"]:
            print("translation_lens_card: %s" % i, file=sys.stderr)
        return 0 if rep["complete"] else 1
    card, rc = None, 0
    if a.path:
        try:
            card = _load_json(a.path)
        except (OSError, ValueError) as e:
            print("translation_lens_card: %s" % e, file=sys.stderr)
            return 1
        rep = evaluate_card(card)
        print(json.dumps({k: rep[k] for k in ("complete", "issues", "notes", "corpus_floor", "names_groups_licensed")}, indent=2))
        rc = 0 if rep["complete"] else 1
    if a.check_html:
        try:
            if a.card and card is None:
                card = _load_json(a.card)
            html = open(a.check_html, encoding="utf-8").read()
        except (OSError, ValueError) as e:
            print("translation_lens_card: %s" % e, file=sys.stderr)
            return 1
        hi = check_html(html, card)
        for i in hi:
            print("translation_lens_card: %s" % i, file=sys.stderr)
        if not hi:
            print("html card copy ok", file=sys.stderr)
        rc = rc or (1 if hi else 0)
    if not a.path and not a.check_html:
        p.print_help()
        return 2
    return rc


if __name__ == "__main__":
    sys.exit(main())
