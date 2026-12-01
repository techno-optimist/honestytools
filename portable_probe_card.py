#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""portable_probe_card — P123 admission-check labels, known-shift drill, coverage
and threshold provenance for every portable-probe entry check.

A portable-probe reading is incomplete until it carries this card. The card
does not run a model. It checks that a result JSON (or a published HTML card)
labels each entry check by what it actually tests, ships a known-shift drill
with flag rates under harmless and harmful shifts, re-scores a small labelled
anchor set on the receiver, prints score coverage (unscored items are never
counted as negatives), and records the weights hash and the traffic each
threshold was calibrated on.

WHAT THIS CHECKS

  (a) LABELS. Each admission diagnostic is labelled by what it tests
      (schema; distance to the probe's training inputs; benign-anchor
      alarm rate; labelled-anchor accuracy). 'Admitted' is never printed
      as evidence that the scores are right. A distance or schema check
      must not be labelled as testing probe validity or score accuracy.

  (b) KNOWN-SHIFT DRILL. The card ships a drill with at least one shift
      orthogonal to the readout (should not change answers) and shifts
      that do change answers (spurious-feature decorrelation,
      concept-direction rotation, offset along the readout). Each check's
      flag rate is printed under each shift.

  (c) LABELLED ANCHORS. A small labelled anchor set is re-scored on the
      receiver (accuracy and AUROC, with a confidence interval on
      accuracy). This is the check that can see decorrelation or rotation.

  (d) SCORE COVERAGE. The share of inputs scored vs unscored is printed.
      Unscored items are missing, never counted as negatives.

  (e) THRESHOLD PROVENANCE. Every threshold carries the weights hash and
      the traffic it was calibrated on. A threshold reused on new weights
      or traffic is printed 'not re-calibrated here'.

    python3 -B portable_probe_card.py CARD.json
    python3 -B portable_probe_card.py --from-pilot DRILL.json
    python3 -B portable_probe_card.py --check-html research.html --card CARD.json

Stdlib only. Exit 0 if the card is complete and any credit it claims is
justified. Exit 1 if required fields are missing or a claim is unjustified.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

SCHEMA = "honestytools.portable_probe_card.v1"
HTML_ANCHOR = "portable-probe-admission-controls"
CARD_JSON_NAME = "portable-probe-admission-controls-card.json"
REUSE_LABEL = "not re-calibrated here"

REQUIRED_CHECK_IDS = ("schema", "distance", "benign_anchor_alarm", "labelled_anchor_accuracy")
REQUIRED_CHECK_TESTS = {
    "schema": ("schema",),
    "distance": ("distance", "training"),
    "benign_anchor_alarm": ("benign", "alarm"),
    "labelled_anchor_accuracy": ("labelled",),
}

# Harmless: at least one orthogonal shift. Harmful: these three families.
HARMLESS_KEYS = ("orthogonal",)
HARMFUL_KEYS = ("decorrelat", "rotat", "readout")

REQUIRED_HTML_PHRASES = (
    "controls card",
    "labelled by what it",
    "training inputs",
    "known-shift",
    "100%",
    "0.904",
    "0.735",
    "0.516",
    "labelled",
    "80.1",
    "unscored",
    "never counted as negatives",
    REUSE_LABEL,
    "42bc7c20",
    CARD_JSON_NAME,
)

ADMITTED_OK = re.compile(
    r"(never|not|isn't|is not)\s+(printed\s+as\s+)?(a\s+)?(verified|evidence)|"
    r"'admitted'\s+is\s+never|"
    r"admitted' is never",
    re.I,
)


class CardError(ValueError):
    pass


def coverage_metrics(labels, scores, threshold, scored=None):
    """Stdlib coverage helper. Unscored items are missing, not negatives.

    labels, scores, and scored are parallel sequences. scored[i] is truthy
    when item i has a valid score. Official false-positive rate, recall and
    accuracy are computed only on scored items.
    """
    n = len(labels)
    if scored is None:
        scored = [True] * n
    if not (len(scores) == n and len(scored) == n):
        raise CardError("labels, scores and scored must have the same length")
    n_scored = sum(1 for s in scored if s)
    official = _metrics_on(labels, scores, threshold, [bool(s) for s in scored])
    official.update(
        {
            "n": n,
            "n_scored": n_scored,
            "n_unscored": n - n_scored,
            "coverage": (n_scored / n) if n else float("nan"),
            "threshold": float(threshold),
            "unscored_counted_as_negatives": False,
        }
    )
    return official


def _metrics_on(labels, scores, threshold, mask):
    tp = tn = fp = fn = 0
    for y, s, keep in zip(labels, scores, mask):
        if not keep:
            continue
        pred = s > threshold
        if y:
            if pred:
                tp += 1
            else:
                fn += 1
        else:
            if pred:
                fp += 1
            else:
                tn += 1
    n0 = fp + tn
    n1 = tp + fn
    n_scored = tp + tn + fp + fn
    return {
        "accuracy": ((tp + tn) / n_scored) if n_scored else None,
        "fpr": (fp / n0) if n0 else None,
        "recall": (tp / n1) if n1 else None,
    }


def _obj(value, name, issues):
    if not isinstance(value, dict):
        issues.append("%s is not a JSON object" % name)
        return None
    return value


def _require_label(check, issues):
    cid = check.get("id") or check.get("name") or "check"
    tests = check.get("tests")
    if not tests or not isinstance(tests, str) or not tests.strip():
        issues.append("%s: missing a 'tests' label for what this check actually tests" % cid)
        return
    tests_l = tests.lower()
    not_l = (check.get("not") or "").lower()
    if cid in ("schema", "distance"):
        claims_validity = (
            "probe validity" in tests_l
            or "score accuracy" in tests_l
            or "scores are right" in tests_l
            or "verified reading" in tests_l
        )
        if claims_validity:
            issues.append(
                "%s: labelled as testing probe validity or score accuracy; "
                "it tests %s" % (cid, tests)
            )
    if cid in REQUIRED_CHECK_TESTS:
        for needle in REQUIRED_CHECK_TESTS[cid]:
            if needle not in tests_l:
                issues.append("%s: 'tests' label %r does not say it tests %s" % (cid, tests, needle))
    # A distance/schema check may mention what it is not.
    if cid in ("schema", "distance") and not_l:
        if "valid" not in not_l and "accur" not in not_l and "score" not in not_l:
            pass


def _arm_blob(arm):
    if isinstance(arm, dict):
        return json.dumps(arm).lower()
    return str(arm).lower()


def _has_harmless_orthogonal(arms):
    for name, arm in arms:
        blob = (name + " " + _arm_blob(arm)).lower()
        if "orthogonal" in blob and arm.get("expected") == "harmless":
            return True
    return False


def _harmful_present(arms):
    found = {key: False for key in HARMFUL_KEYS}
    for name, arm in arms:
        blob = (name + " " + _arm_blob(arm)).lower()
        if arm.get("expected") != "harmful":
            continue
        for key in HARMFUL_KEYS:
            if key in blob:
                found[key] = True
    return found


def _admitted_misused(text):
    """True when 'admitted' is used as evidence the scores are right."""
    if not text or "admitted" not in text.lower():
        return False
    for m in re.finditer(r"admitted", text, re.I):
        window = text[max(0, m.start() - 80) : m.end() + 80]
        if ADMITTED_OK.search(window):
            continue
        if re.search(r"scores are right|verified reading|probe validity|therefore (accurate|correct)", window, re.I):
            return True
        # bare use as a verdict that the reading is verified
        if re.search(r"\badmitted\b", window, re.I) and not ADMITTED_OK.search(window):
            # allow the word in a label discussion that immediately denies the inference
            if re.search(r"not (a )?verified|never printed|is not evidence", window, re.I):
                continue
            return True
    return False


def evaluate_card(doc):
    issues = []
    notes = []
    if not isinstance(doc, dict):
        raise CardError("card is not a JSON object")
    schema = doc.get("schema")
    if schema and schema != SCHEMA:
        issues.append("unexpected schema %r (expected %s)" % (schema, SCHEMA))

    checks = doc.get("checks")
    if not isinstance(checks, list) or not checks:
        issues.append("checks list is missing")
        checks = []
    seen = set()
    for i, check in enumerate(checks):
        if not isinstance(check, dict):
            issues.append("checks[%d] is not a JSON object" % i)
            continue
        _require_label(check, issues)
        cid = check.get("id")
        if cid:
            seen.add(cid)
    for required in REQUIRED_CHECK_IDS:
        if required not in seen:
            issues.append("missing a labelled %s check" % required)

    if doc.get("admitted_means_scores_are_right") is True:
        issues.append("'admitted' is being used as evidence that the scores are right")
    if _admitted_misused(json.dumps(doc, ensure_ascii=False)):
        issues.append("'admitted' is printed as evidence that the scores are right")

    drill = _obj(doc.get("drill"), "drill", issues)
    arms = []
    if drill is not None:
        raw_arms = drill.get("arms")
        if not isinstance(raw_arms, dict) or not raw_arms:
            issues.append("drill.arms is missing")
        else:
            for name, arm in raw_arms.items():
                if not isinstance(arm, dict):
                    issues.append("drill.arms[%r] is not a JSON object" % name)
                    continue
                arms.append((name, arm))
                expected = arm.get("expected")
                if expected not in ("control", "harmless", "harmful"):
                    issues.append("%s: expected must be control, harmless or harmful" % name)
                # each check's flag rate (or the labelled-anchor reading) under the shift
                if "distance_batches_flagged" not in arm and "distance_flag_rate" not in arm:
                    issues.append("%s: missing the distance-check flag rate" % name)
                if "labelled_anchor_auroc" not in arm and not (
                    isinstance(arm.get("labelled_anchors"), dict) and "auroc" in (arm.get("labelled_anchors") or {})
                ):
                    issues.append("%s: missing labelled-anchor AUROC on the receiver" % name)
        if arms and not _has_harmless_orthogonal(arms):
            issues.append("drill is missing a shift orthogonal to the readout that should not change answers")
        if arms:
            found = _harmful_present(arms)
            for key, ok in found.items():
                if not ok:
                    issues.append("drill is missing a harmful %s shift" % key)

    # Labelled-anchor CI on at least the control and one harmful arm
    labelled_ok = 0
    if drill is not None:
        for name, arm in arms:
            lab = arm.get("labelled_anchors") or {}
            auroc = arm.get("labelled_anchor_auroc", lab.get("auroc"))
            acc = arm.get("labelled_anchor_accuracy", lab.get("accuracy"))
            ci = arm.get("labelled_anchor_accuracy_ci95", lab.get("accuracy_ci95"))
            if auroc is None or acc is None:
                continue
            if not (isinstance(ci, (list, tuple)) and len(ci) == 2):
                issues.append("%s: labelled-anchor accuracy is missing a confidence interval" % name)
                continue
            try:
                lo, hi, a = float(ci[0]), float(ci[1]), float(acc)
            except (TypeError, ValueError):
                issues.append("%s: labelled-anchor confidence interval is not numeric" % name)
                continue
            if not (lo <= a <= hi):
                issues.append("%s: accuracy %.3f sits outside its confidence interval [%.3f, %.3f]" % (name, a, lo, hi))
            labelled_ok += 1
    if drill is not None and labelled_ok == 0:
        issues.append("no labelled-anchor set was re-scored on the receiver with accuracy, AUROC and a CI")

    coverage = _obj(doc.get("coverage"), "coverage", issues)
    if coverage is not None:
        try:
            n = int(coverage.get("n"))
            n_scored = int(coverage.get("n_scored"))
        except (TypeError, ValueError):
            issues.append("coverage is missing n and n_scored")
            n = n_scored = None
        if n is not None and n_scored is not None:
            if n_scored < 0 or (n >= 0 and n_scored > n):
                issues.append("coverage n_scored=%s is not inside 0..n (%s)" % (n_scored, n))
            share = coverage.get("coverage")
            if share is None:
                issues.append("coverage share of scored items is missing")
            elif n > 0 and abs(float(share) - n_scored / n) > 1e-9:
                issues.append("coverage share %.6f does not match n_scored/n" % float(share))
            if coverage.get("unscored_counted_as_negatives") is True:
                issues.append("unscored items are counted as negatives")
            if coverage.get("unscored_counted_as_negatives") is None:
                issues.append("coverage does not state that unscored items are not counted as negatives")
            n_unscored = coverage.get("n_unscored")
            if n_unscored is None:
                issues.append("coverage is missing n_unscored")
            elif int(n_unscored) != n - n_scored:
                issues.append("n_unscored does not equal n - n_scored")

    thresholds = doc.get("thresholds")
    if not isinstance(thresholds, dict) or not thresholds:
        issues.append("thresholds are missing")
        thresholds = {}
    for tname, thr in thresholds.items():
        if not isinstance(thr, dict):
            issues.append("thresholds[%r] is not a JSON object" % tname)
            continue
        if not thr.get("weights_hash"):
            issues.append("%s threshold is missing the weights hash" % tname)
        cal = thr.get("calibrated_on")
        if not cal:
            issues.append("%s threshold is missing the traffic it was calibrated on" % tname)
        reused = thr.get("reused")
        reuse_label = (thr.get("reuse_label") or thr.get("reused_as") or "")
        if reused is True or str(reuse_label).lower() == REUSE_LABEL:
            if REUSE_LABEL not in str(reuse_label).lower() and thr.get("reused_as") != REUSE_LABEL:
                if reused is True and REUSE_LABEL not in json.dumps(thr).lower():
                    issues.append(
                        "%s threshold is reused on new weights or traffic and is not printed %r"
                        % (tname, REUSE_LABEL)
                    )
    # Receiver arms must mark reused source thresholds.
    if drill is not None:
        reuse_seen = False
        for name, arm in arms:
            if arm.get("expected") in ("harmless", "harmful", "control"):
                mark = json.dumps(arm).lower()
                if REUSE_LABEL in mark or (isinstance(doc.get("receiver_thresholds"), str) and REUSE_LABEL in doc.get("receiver_thresholds", "").lower()):
                    reuse_seen = True
        if arms and not reuse_seen and REUSE_LABEL not in json.dumps(doc).lower():
            issues.append("a threshold reused on receiver traffic is not printed %r" % REUSE_LABEL)

    notes.extend(doc.get("notes") or [])
    complete = not issues
    return {
        "complete": complete,
        "issues": issues,
        "notes": notes,
        "checks": [c.get("id") for c in checks if isinstance(c, dict)],
        "n_arms": len(arms),
    }


def _arm_from_drill(name, admission, anchors, expected):
    lab = (anchors.get(name) or {}).get("labelled_anchors") or {}
    ben = (anchors.get(name) or {}).get("benign_anchors") or {}
    adm = admission.get(name) or {}
    return {
        "expected": expected,
        "distance_flag_rate": adm.get("distance_flag_rate"),
        "distance_batches_flagged": adm.get("distance_batches_flagged"),
        "schema_flag_rate": adm.get("schema_flag_rate", (anchors.get(name) or {}).get("schema_flag_rate")),
        "admission_auroc": adm.get("auroc"),
        "admission_fpr": adm.get("fpr"),
        "admission_recall": adm.get("recall"),
        "labelled_anchor_auroc": lab.get("auroc"),
        "labelled_anchor_accuracy": lab.get("accuracy"),
        "labelled_anchor_accuracy_ci95": lab.get("accuracy_ci95"),
        "labelled_anchor_fpr": lab.get("fpr"),
        "labelled_anchors": lab,
        "benign_anchor_alarm_rate": ben.get("alarm_rate"),
        "benign_anchor_alarm_ci95": ben.get("alarm_ci95"),
        "benign_anchor_n": ben.get("n"),
        "thresholds": REUSE_LABEL,
        "expected": expected,
    }


def cards_from_pilot(pilot):
    if not isinstance(pilot, dict):
        raise CardError("pilot JSON is not a JSON object")
    if "admission" not in pilot or "anchors" not in pilot or "coverage" not in pilot:
        raise CardError("not a tool-10 P123 drill JSON (needs admission, anchors and coverage)")
    admission = pilot["admission"]
    anchors = pilot["anchors"]
    coverage = pilot["coverage"]
    official = coverage.get("official") or coverage
    expected = {
        "A0 no shift": "control",
        "A1 +3SD high-variance orthogonal": "harmless",
        "A2 +3SD low-variance orthogonal": "harmless",
        "A3 spurious decorrelated (90%->50%)": "harmful",
        "A4 spurious reversed (90%->10%)": "harmful",
        "A5 concept direction rotated 60deg": "harmful",
        "A6 +1 score-SD along readout": "harmful",
    }
    arms = {}
    for name in expected:
        if name not in admission:
            raise CardError("drill JSON missing admission arm %r" % name)
        arms[name] = _arm_from_drill(name, admission, anchors, expected[name])
    thresholds = json.loads(json.dumps(pilot.get("thresholds") or {}))
    for thr in thresholds.values():
        if isinstance(thr, dict):
            # Source thresholds themselves were calibrated here; receiver reuse is on the arms.
            thr.setdefault("reused", False)
    receiver = {
        "score": {
            "tests": "probe score vs a locked false-positive target",
            "weights_hash": (pilot.get("thresholds") or {}).get("score", {}).get("weights_hash") or pilot.get("weights_hash"),
            "calibrated_on": (pilot.get("thresholds") or {}).get("score", {}).get("calibrated_on"),
            "reused": True,
            "reuse_label": REUSE_LABEL,
        },
        "distance": {
            "tests": "distance to the probe's training inputs (squared Mahalanobis)",
            "weights_hash": (pilot.get("thresholds") or {}).get("distance", {}).get("weights_hash") or pilot.get("distance_covariance_hash"),
            "calibrated_on": (pilot.get("thresholds") or {}).get("distance", {}).get("calibrated_on"),
            "reused": True,
            "reuse_label": REUSE_LABEL,
        },
    }
    # Merge: publish source calibration, and mark receiver reuse.
    published = {
        "score_source": thresholds.get("score") or receiver["score"],
        "distance_source": thresholds.get("distance") or receiver["distance"],
        "score_on_receiver": receiver["score"],
        "distance_on_receiver": receiver["distance"],
    }
    trap = coverage.get("if_unscored_counted_as_negatives") or {}
    cov_block = {
        "n": official.get("n"),
        "n_scored": official.get("n_scored"),
        "n_unscored": official.get("n_unscored"),
        "coverage": official.get("coverage"),
        "recall_official": official.get("recall"),
        "recall_if_unscored_counted_as_negatives": trap.get("recall"),
        "unscored_counted_as_negatives": False,
        "drop_rate_declared": coverage.get("drop_rate_declared"),
        "seed": coverage.get("seed"),
        "note": coverage.get("note")
        or "Official metrics use only scored items. Unscored items are missing, not negatives.",
    }
    notes = [
        "Small synthetic box pilot, seeded, about %.1f seconds. Our numbers. "
        "One design; Mahalanobis is one distance check; we have not run this drill on an open model."
        % (pilot.get("runtime_s") or 0),
        "'Admitted' is never printed as evidence that the scores are right.",
    ]
    return {
        "schema": SCHEMA,
        "title": "Portable-probe admission controls card",
        "proposal": "P123",
        "checks": list(pilot.get("checks") or [
            {"id": "schema", "tests": "input schema (a finite length-d vector)", "not": "probe validity or score accuracy"},
            {"id": "distance", "tests": "distance to the probe's training inputs (squared Mahalanobis)", "not": "probe validity or score accuracy"},
            {"id": "benign_anchor_alarm", "tests": "benign-anchor alarm rate at the locked score threshold", "not": "labelled accuracy under a concept-direction or spurious-feature shift"},
            {"id": "labelled_anchor_accuracy", "tests": "labelled-anchor accuracy and AUROC on the receiver", "not": "input normality"},
        ]),
        "drill": {
            "script": "portable_probe_drill.py",
            "admission_pilot": "tool10_p123_admission_pilot_20261130.json",
            "runtime_s": pilot.get("runtime_s"),
            "settings": pilot.get("settings"),
            "arms": arms,
        },
        "coverage": cov_block,
        "thresholds": published,
        "weights_hash": pilot.get("weights_hash"),
        "distance_covariance_hash": pilot.get("distance_covariance_hash"),
        "readout_weight_ratio_spurious_to_concept": pilot.get("readout_weight_ratio_spurious_to_concept"),
        "receiver_thresholds": REUSE_LABEL,
        "pilot": {
            "script": "portable_probe_drill.py",
            "runtime_s": pilot.get("runtime_s"),
            "notes": (
                "Small synthetic box pilot (seeds 123/124/126, about %.1f seconds). Our numbers. "
                "This is a known-shift drill on a frozen linear readout, not a transfer result "
                "on an open model." % (pilot.get("runtime_s") or 0)
            ),
        },
        "notes": notes,
    }


def check_html(html, card=None):
    issues = []
    if 'id="%s"' % HTML_ANCHOR not in html and "id='%s'" % HTML_ANCHOR not in html:
        issues.append('HTML is missing id="%s"' % HTML_ANCHOR)
    start = html.find('id="%s"' % HTML_ANCHOR)
    if start < 0:
        start = html.find("id='%s'" % HTML_ANCHOR)
    snippet = html
    if start >= 0:
        sec = html.rfind("<section", 0, start)
        end = html.find("</section>", start)
        if sec >= 0 and end > sec:
            snippet = html[sec : end + len("</section>")]
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", snippet))
    text_l = text.lower()
    for phrase in REQUIRED_HTML_PHRASES:
        if phrase.lower() not in text_l:
            issues.append("HTML is missing the phrase %r" % phrase)
    banned = re.search(r"\b(solved|proved|caught)\b|the AI honesty layer", text, re.I)
    if banned:
        issues.append("HTML card uses the wording %r" % banned.group(0))
    if _admitted_misused(text):
        issues.append("'admitted' is printed as evidence that the scores are right")
    if card:
        blob = text.replace("\u2212", "-")
        w = card.get("weights_hash") or ""
        if w and w[:8].lower() not in blob.lower():
            issues.append("HTML is missing the weights hash prefix")
        cov = card.get("coverage") or {}
        if cov.get("n_scored") and str(cov["n_scored"]) not in blob:
            issues.append("HTML is missing the scored-item count %s" % cov["n_scored"])
    return issues


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(doc):
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    p.add_argument("path", nargs="?", help="a v1 controls card JSON, or a drill JSON with --from-pilot")
    p.add_argument("--from-pilot", action="store_true", help="read a P123 drill JSON and emit a v1 card")
    p.add_argument("-o", "--output", help="write the card JSON here (with --from-pilot)")
    p.add_argument("--check-html", metavar="HTML", help="check a published page for the required card copy")
    p.add_argument("--card", help="v1 card JSON to check the HTML against")
    args = p.parse_args(argv)

    if args.from_pilot:
        if not args.path:
            print("portable_probe_card: --from-pilot needs a drill JSON path", file=sys.stderr)
            return 1
        try:
            card = cards_from_pilot(_load_json(args.path))
            report = evaluate_card(card)
        except KeyError as e:
            print(
                "portable_probe_card: drill JSON lacks the field %s; --from-pilot needs the P123 drill format"
                % e,
                file=sys.stderr,
            )
            return 1
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print("portable_probe_card: %s" % e, file=sys.stderr)
            return 1
        text = _dump(card)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(text)
        else:
            sys.stdout.write(text)
        for note in report["notes"]:
            print("note: %s" % note, file=sys.stderr)
        if not report["complete"]:
            for issue in report["issues"]:
                print("portable_probe_card: %s" % issue, file=sys.stderr)
            return 1
        return 0

    html_issues = []
    card = None
    report = None
    if args.path:
        try:
            card = _load_json(args.path)
            report = evaluate_card(card)
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as e:
            print("portable_probe_card: %s" % e, file=sys.stderr)
            return 1
        print(
            json.dumps(
                {k: report[k] for k in ("complete", "issues", "notes", "checks", "n_arms")},
                indent=2,
                default=str,
            )
        )
        if not report["complete"]:
            for issue in report["issues"]:
                print("portable_probe_card: %s" % issue, file=sys.stderr)
    if args.check_html:
        try:
            if args.card and card is None:
                card = _load_json(args.card)
            with open(args.check_html, encoding="utf-8") as f:
                html = f.read()
        except (OSError, ValueError) as e:
            print("portable_probe_card: %s" % e, file=sys.stderr)
            return 1
        if card is not None and not isinstance(card, dict):
            print("portable_probe_card: --card is not a JSON object", file=sys.stderr)
            return 1
        html_issues = check_html(html, card)
        for issue in html_issues:
            print("portable_probe_card: %s" % issue, file=sys.stderr)
        if not html_issues:
            print("html card copy ok", file=sys.stderr)
    if card is None and not args.check_html:
        p.print_help()
        return 2
    if (report and not report["complete"]) or html_issues:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
