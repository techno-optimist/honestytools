#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""rkc0_interval_card — P94 interval, rerun-floor and selection checks, plus the P120 margin rule, for every RKC0 verdict.

An RKC0 verdict is incomplete until it carries this card. The card does not
run a model. It checks that a result JSON (or a published HTML card) names
its interval method, judges any change against a replicated no-change floor,
keeps measurement noise separate from run-to-run variance, tests any
selection rule against shuffled labels and on held-out runs, and treats a
'no change' verdict as a stated-margin three-way decision rather than a
non-significant test.

WHAT THIS CHECKS

  (a) INTERVAL METHOD. Every interval names its method. For bounded
      few-valued scores (pass/fail, rubric) the certifying interval is exact
      (Clopper-Pearson or Gaffke). Known-answer worlds include small-n and
      near-boundary cases, and report the realized coverage of the method
      used (Wald may be shown for contrast).

  (b) REPLICATED NO-CHANGE FLOOR. Any 'change is harmless / change helps'
      certification is judged against a no-change floor built from at least
      3 replicas (restart and reorder), with a mandatory unchanged world the
      rule must not certify as changed. One replica pair is never a floor.

  (c) NOISE SPLIT. Method-level verdicts separate measurement noise
      (sigma^2: repeated evaluation of one artifact) from run-to-run
      variance (tau^2: independent runs of the method) and need independent
      runs per method.

  (d) SELECTION / GATING. Any selection or gating rule is run in a
      label-shuffled zero-effect world and on held-out runs. Its in-sample
      gain under the shuffle is reported as its noise gain, and the share of
      cells that cannot show a decrease (an arithmetic floor) is counted
      before any harm count.

  (e) MARGIN RULE (P120). A missed change is not a 'no change' verdict.
      Every 'no regression / harmless / equal' verdict names a margin
      before the runs and is three-way: the one-sided bound excludes -m
      (no change), excludes 0 the other way (regression), or is
      inconclusive. 'Not significant' alone is never 'no change'. The
      card records n, the flip rate and the 80%-power MDE, and refuses a
      no-change verdict when MDE > m. Paired items use an exact paired
      test. Known-answer worlds include true -1/-3/-5-point changes with
      each rule's certify rate. The checker requires margin and MDE
      whenever a no-change verdict is present.

    python3 -B rkc0_interval_card.py CARD.json
    python3 -B rkc0_interval_card.py --from-pilot PILOT.json
    python3 -B rkc0_interval_card.py --from-pilot P94.json --from-p120-pilot P120.json
    python3 -B rkc0_interval_card.py --check-html research.html --card CARD.json

Stdlib only. Exit 0 if the card is complete and any credit it claims is
justified. Exit 1 if required fields are missing or a claim is unjustified.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

SCHEMA = "honestytools.rkc0_interval_card.v1"
MIN_REPLICAS = 3
EXACT_METHODS = {
    "gaffke",
    "gaffke_interval",
    "clopper-pearson",
    "clopper_pearson",
    "clopper pearson",
    "exact",
    "exact_binomial",
    "exact-binomial",
}
APPROX_METHODS = {
    "wald",
    "student",
    "student_t",
    "student-t",
    "bootstrap",
    "percentile_bootstrap",
    "normal",
}
BOUNDED_SCORES = {
    "pass_fail",
    "pass/fail",
    "binary",
    "bernoulli",
    "rubric",
    "few_valued",
    "few-valued",
    "bounded",
    "bounded_few_valued",
}
REQUIRED_HTML_PHRASES = (
    "controls card",
    "interval",
    "gaffke",
    "replica",
    "shuffl",
    "held-out",
)


class CardError(ValueError):
    pass


def _norm(value):
    return re.sub(r"[\s-]+", "_", str(value or "").strip().lower())


def _num(value, field):
    if value is None:
        raise CardError("missing number: %s" % field)
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise CardError("not a number: %s (%r)" % (field, value)) from exc


def _is_exact(method):
    return _norm(method) in {_norm(m) for m in EXACT_METHODS}


def _is_approx(method):
    return _norm(method) in {_norm(m) for m in APPROX_METHODS}


def _is_bounded(score_type):
    return _norm(score_type) in {_norm(s) for s in BOUNDED_SCORES}


def evaluate_interval(doc, issues):
    block = doc.get("interval") or doc.get("interval_method") or {}
    if not isinstance(block, dict):
        issues.append("interval block is missing")
        return None
    method = block.get("certifying_method") or block.get("method") or doc.get("interval_method")
    if isinstance(method, dict):
        method = method.get("name") or method.get("method")
    if not method:
        issues.append("interval method is not named")
        return None
    score_type = block.get("score_type") or doc.get("score_type") or "pass_fail"
    if _is_bounded(score_type) and not _is_exact(method):
        issues.append(
            "certifying interval for a bounded few-valued score is %r; P94 requires an exact method (Clopper-Pearson or Gaffke)"
            % method
        )
    worlds = block.get("coverage_worlds") or block.get("worlds") or doc.get("coverage_worlds") or {}
    if not worlds:
        issues.append("known-answer coverage worlds are missing")
    return {
        "method": str(method),
        "score_type": score_type,
        "exact": _is_exact(method),
        "n_worlds": len(worlds) if isinstance(worlds, dict) else (len(worlds) if worlds else 0),
    }


def evaluate_change_floor(doc, issues):
    block = doc.get("change_floor") or doc.get("rerun_floor") or doc.get("change_gate") or {}
    if not block:
        issues.append("replicated no-change floor is missing")
        return None
    if not isinstance(block, dict):
        issues.append("change floor block is not an object")
        return None
    n = block.get("n_replicas") or block.get("replicas") or block.get("n")
    try:
        n = int(n) if n is not None else None
    except (TypeError, ValueError):
        issues.append("n_replicas is not an integer")
        n = None
    if n is None:
        issues.append("change floor does not state the number of replicas")
    elif n < MIN_REPLICAS:
        issues.append("change floor uses n=%s replicas; P94 requires at least %d" % (n, MIN_REPLICAS))
    worlds = block.get("worlds") or {}
    unchanged = worlds.get("unchanged") if isinstance(worlds, dict) else block.get("unchanged")
    if not isinstance(unchanged, dict):
        issues.append("mandatory unchanged world is missing from the change floor")
        unchanged = {}
    if block.get("floor_is_single_pair") is True or block.get("n_replicas") == 1:
        issues.append("one replica pair is never a floor")
    # If the card certifies a change using only a single-pair rate, fail.
    certified_on = block.get("certified_against") or block.get("floor_used")
    if certified_on is not None and _norm(certified_on) in {"single_pair", "one_pair", "one_replica_pair", "n_1"}:
        issues.append("a change was certified against a single replica pair; P94 requires at least 3 replicas")
    return {
        "n_replicas": n,
        "unchanged": unchanged,
        "changed": (worlds.get("changed") if isinstance(worlds, dict) else block.get("changed")),
    }


def evaluate_noise_split(doc, issues):
    block = doc.get("noise_split") or doc.get("method_verdicts") or doc.get("variance_split")
    # Optional unless a method-level verdict is claimed.
    claims_method = bool(doc.get("method_level") or doc.get("method_comparison") or (isinstance(block, dict) and block.get("claimed")))
    if not block and not claims_method:
        return None
    if not isinstance(block, dict):
        issues.append("method-level verdict is missing a measurement-noise (sigma^2) vs run-to-run (tau^2) split")
        return None
    sigma = block.get("sigma2")
    if sigma is None:
        sigma = block.get("eval_noise") or block.get("measurement_noise")
    tau = block.get("tau2")
    if tau is None:
        tau = block.get("run_to_run") or block.get("run_to_run_variance")
    if sigma is None or tau is None:
        issues.append("method-level verdict must separate measurement noise (sigma^2) from run-to-run variance (tau^2)")
    runs = block.get("independent_runs_per_method") or block.get("n_runs")
    if runs is None or (isinstance(runs, (int, float)) and int(runs) < 2):
        issues.append("method-level verdict needs independent runs per method")
    return {"sigma2": sigma, "tau2": tau, "independent_runs_per_method": runs}


def evaluate_selection(doc, issues):
    block = doc.get("selection") or doc.get("gating") or doc.get("selection_rule")
    if not block:
        return None
    if not isinstance(block, dict):
        issues.append("selection rule block is not an object")
        return None
    shuffle = block.get("shuffle_null") or block.get("label_shuffle") or block.get("zero_effect")
    if not isinstance(shuffle, dict):
        issues.append("selection rule is missing a label-shuffled zero-effect world")
        shuffle = {}
    in_sample = shuffle.get("in_sample_gain_pp")
    if in_sample is None:
        in_sample = shuffle.get("in_sample_gain_pp_mean") or shuffle.get("noise_gain_pp")
    if in_sample is None:
        issues.append("selection rule does not report its in-sample noise gain under the shuffle")
    held = block.get("held_out") or shuffle.get("held_out")
    if not isinstance(held, dict) and block.get("held_out_gain_pp_mean") is None:
        # also accept flat keys on the block
        if block.get("held_out_gain_pp") is None and shuffle.get("held_out_gain_pp_mean") is None:
            issues.append("selection rule is missing a held-out check")
            held = {}
        else:
            held = {
                "gain_pp": block.get("held_out_gain_pp_mean") or block.get("held_out_gain_pp") or shuffle.get("held_out_gain_pp_mean")
            }
    elif isinstance(held, dict) and held.get("gain_pp") is None and held.get("gain_pp_mean") is None and block.get("held_out_gain_pp_mean") is None:
        if "held_out_gain_pp_mean" not in (block or {}) and "held_out_gain_pp_mean" not in (shuffle or {}):
            # held dict might already use the pilot key at the parent
            pass
    # Arithmetic floor before any harm count.
    cannot = (
        block.get("share_cannot_show_decrease")
        or shuffle.get("share_tasks_baseline_0_of_3_cannot_show_decrease")
        or block.get("share_tasks_baseline_0_of_3_cannot_show_decrease")
        or block.get("arithmetic_floor_share")
    )
    if block.get("harm_count") is not None and cannot is None:
        issues.append("a harm count is present, but the share of cells that cannot show a decrease (arithmetic floor) was not counted first")
    return {
        "in_sample_gain_pp": in_sample if in_sample is None else float(in_sample) if not isinstance(in_sample, (list, dict)) else in_sample,
        "held_out": held,
        "arithmetic_floor_share": cannot,
    }



NO_CHANGE_VERDICT_VALUES = {
    "no_change",
    "no-change",
    "no change",
    "no_regression",
    "no-regression",
    "no regression",
    "harmless",
    "equal",
    "equivalent",
    "non_inferior",
    "non-inferior",
    "noninferior",
    "no_difference",
    "no-difference",
    "no difference",
    "not_significant",
    "not-significant",
    "not significant",
}
VERDICT_KEYS = (
    "verdict",
    "claimed_verdict",
    "certified_as",
    "certification",
    "certify_as",
    "decision_verdict",
)
NO_CHANGE_FLAG_KEYS = (
    "certified_no_change",
    "no_regression_certified",
    "certified_harmless",
    "certified_equal",
)
EXACT_PAIRED_TESTS = {
    "mcnemar",
    "exact_mcnemar",
    "exact-mcnemar",
    "exact mcnemar",
    "exact_paired",
    "exact-paired",
    "exact paired",
    "exact_paired_test",
    "conditional_binomial",
    "conditional-binomial",
    "conditional binomial",
    "exact_binomial",
    "exact-binomial",
    "exact binomial",
}
REQUIRED_TRUE_CHANGES = (-0.01, -0.03, -0.05)


def _as_rate(value, field):
    """Accept a fraction (0.03) or a point/percent figure (3 or 3.0)."""
    n = _num(value, field)
    # Point figures used on this card are 1, 3, 5, 8.5, 11, ... never a raw
    # fraction greater than 1 except by mistake. Values in (1, 100] are points.
    if n > 1:
        return n / 100.0
    return n


def _change_key(delta):
    # Prefer the compact point label used in prose ("-3") when it is a
    # whole number of points; keep the fraction key otherwise.
    return str(delta)


def _world_delta(world):
    if not isinstance(world, dict):
        return None
    for key in ("true_change", "delta", "true_change_rate", "points"):
        if world.get(key) is None:
            continue
        val = world[key]
        try:
            n = float(val)
        except (TypeError, ValueError):
            continue
        if key == "points" or (abs(n) >= 1 and abs(n) <= 20):
            return n / 100.0
        return n
    return None


def _is_no_change_verdict(value):
    if value is True:
        return True
    return _norm(value).replace("-", "_") in {_norm(v).replace("-", "_") for v in NO_CHANGE_VERDICT_VALUES}


def _collect_no_change_verdicts(doc):
    """Return paths of explicit no-change / harmless / equal verdicts.

    Only looks at verdict-like keys and certify flags, so a known-answer
    'unchanged' world or a decision-rule string is not treated as a verdict.
    """
    found = []

    def walk(obj, path):
        if isinstance(obj, dict):
            for key, val in obj.items():
                here = "%s.%s" % (path, key) if path else key
                if key in VERDICT_KEYS and _is_no_change_verdict(val):
                    found.append((here, val))
                elif key in NO_CHANGE_FLAG_KEYS and val is True:
                    found.append((here, val))
                else:
                    walk(val, here)
        elif isinstance(obj, list):
            for i, val in enumerate(obj):
                walk(val, "%s[%d]" % (path, i))

    walk(doc, "")
    return found


def _margin_worlds(block):
    worlds = block.get("worlds") or block.get("cells") or []
    if isinstance(worlds, dict):
        out = []
        for name, world in worlds.items():
            if isinstance(world, dict):
                item = dict(world)
                item.setdefault("name", name)
                out.append(item)
            else:
                out.append(world)
        return out
    if isinstance(worlds, list):
        return worlds
    return []


def _cell_mde(cell, field="mde"):
    if not isinstance(cell, dict):
        return None
    for key in ("mde80", "mde_80", "mde80_rate", "mde", "mde80_points", "mde_points"):
        if cell.get(key) is None:
            continue
        val = cell[key]
        try:
            n = float(val)
        except (TypeError, ValueError):
            raise CardError("not a number: %s (%r)" % (field, val))
        if key.endswith("_points") or n > 1:
            return n / 100.0
        return n
    return None


def _cell_certify(cell, rule, delta):
    if not isinstance(cell, dict):
        return None
    block = None
    if rule == "A":
        block = cell.get("certify_not_significant_as_harmless") or cell.get("certify_A") or cell.get("rule_A")
    else:
        block = cell.get("certify_margin_rule") or cell.get("certify_B") or cell.get("rule_B")
    if not isinstance(block, dict):
        return None
    keys = (str(delta), ("%g" % delta), str(int(round(delta * 100))), "%+g" % (delta * 100), "%d" % int(round(delta * 100)))
    # also "-3" / "-0.03" / -3 points
    points = int(round(delta * 100))
    keys = (str(delta), repr(delta), "%s" % delta, str(points), "%+d" % points, "%d" % points, "%.2f" % delta, "%.3f" % delta)
    for k in keys:
        if k in block:
            return block[k]
        if str(k) in block:
            return block[str(k)]
    # try numeric equality on keys
    for k, v in block.items():
        try:
            kn = float(k)
        except (TypeError, ValueError):
            continue
        if abs(kn - delta) < 1e-12 or abs(kn - points) < 1e-12:
            return v
    return None


def evaluate_margin_rule(doc, issues):
    block = doc.get("margin_rule") or doc.get("absence_power") or doc.get("non_inferiority")
    verdicts = _collect_no_change_verdicts(doc)
    if not block and not verdicts:
        return None
    if verdicts and not block:
        issues.append(
            "a no-change / no-regression / harmless / equal verdict is present, but margin and MDE are missing"
        )
        return None
    if not isinstance(block, dict):
        issues.append("margin rule block is not an object")
        return None

    margin = block.get("margin")
    if margin is None:
        margin = block.get("m") or block.get("margin_rate")
    margin_points = block.get("margin_points")
    if margin is None and margin_points is not None:
        margin = _as_rate(margin_points, "margin_points")
    elif margin is not None:
        try:
            margin = float(margin)
        except (TypeError, ValueError):
            issues.append("margin is not a number")
            margin = None
        else:
            if margin > 1:
                margin = margin / 100.0
    if margin is None:
        issues.append("a no-change verdict (or a margin-rule block) does not name a margin")

    worlds = _margin_worlds(block)
    mde = block.get("mde")
    if mde is None:
        mde = block.get("mde80") or block.get("mde_80") or block.get("mde80_points")
    if mde is not None:
        try:
            mde = float(mde)
            if mde > 1 or str(block.get("mde80_points") or "").strip() != "":
                # if the only provided key is mde80_points, treat as points
                if block.get("mde80_points") is not None and block.get("mde") is None and block.get("mde80") is None:
                    mde = float(block["mde80_points"]) / 100.0
                elif mde > 1:
                    mde = mde / 100.0
        except (TypeError, ValueError):
            issues.append("MDE is not a number")
            mde = None
    cell_mdes = []
    for i, cell in enumerate(worlds):
        if not isinstance(cell, dict):
            continue
        cm = _cell_mde(cell, "worlds[%d].mde" % i)
        if cm is not None:
            cell_mdes.append((cell, cm))
    if mde is None and not cell_mdes:
        issues.append("80%-power MDE is not reported")

    rule_text = " ".join(
        str(block.get(k) or "")
        for k in ("decision", "decision_rule", "rule", "verdict_rule", "three_way")
    ).lower()
    three_way = (
        _norm(block.get("decision")) in {"three_way", "three-way", "threeway"}
        or block.get("three_way") is True
        or ("inconclusive" in rule_text and ("regression" in rule_text or "no change" in rule_text or "no_change" in rule_text or "non-inferior" in rule_text or "non_inferior" in rule_text or "-m" in rule_text)
        )
    )
    if not three_way:
        issues.append("margin rule is not a three-way decision (no change / regression / inconclusive)")

    # Paired items need an exact paired test.
    paired = block.get("paired")
    if paired is None:
        paired = block.get("items") in {"paired", "paired_pass_fail", "paired pass/fail"}
    test = block.get("paired_test") or block.get("test") or block.get("exact_paired_test")
    if paired or (isinstance(test, str) and test.strip()):
        if not test or _norm(test).replace("-", "_") not in {_norm(t).replace("-", "_") for t in EXACT_PAIRED_TESTS}:
            issues.append("paired items must use an exact paired test")

    # Known-answer worlds must include true -1/-3/-5-point regressions
    # with each rule's certify rate. A single world that itself is the
    # grid (certify_A / certify_B maps) also counts.
    def deltas_covered(cell):
        found = set()
        if not isinstance(cell, dict):
            return found
        d = _world_delta(cell)
        if d is not None:
            for target in REQUIRED_TRUE_CHANGES:
                if abs(d - target) < 1e-12:
                    found.add(target)
        for rule in ("A", "B"):
            for target in REQUIRED_TRUE_CHANGES:
                if _cell_certify(cell, rule, target) is not None:
                    found.add(target)
        return found

    covered = set()
    for cell in worlds:
        covered |= deltas_covered(cell)
    # Also accept a top-level certify map.
    for rule, key in (("A", "certify_A"), ("B", "certify_B")):
        if isinstance(block.get(key), dict):
            covered |= deltas_covered({key: block[key], "certify_A": block.get("certify_A"), "certify_B": block.get("certify_B")})
    if not worlds and not (isinstance(block.get("certify_A"), dict) or isinstance(block.get("certify_margin_rule"), dict)):
        issues.append("known-answer worlds for the margin rule are missing")
    elif not set(REQUIRED_TRUE_CHANGES).issubset(covered):
        issues.append("known-answer worlds must include true -1/-3/-5-point regressions with each rule's certify rate")
    else:
        # require both rules on at least one cell for each required delta
        missing_rates = []
        source_cells = worlds or [block]
        for target in REQUIRED_TRUE_CHANGES:
            has_a = any(_cell_certify(c, "A", target) is not None for c in source_cells if isinstance(c, dict))
            has_b = any(_cell_certify(c, "B", target) is not None for c in source_cells if isinstance(c, dict))
            if not (has_a and has_b):
                missing_rates.append(target)
        if missing_rates:
            issues.append("known-answer worlds must include true -1/-3/-5-point regressions with each rule's certify rate")

    # Refuse a no-change verdict when MDE > m.
    def refused(cell):
        if not isinstance(cell, dict):
            return False
        if cell.get("no_change_refused") is True:
            return True
        v = cell.get("verdict") or cell.get("claimed_verdict") or cell.get("no_change_verdict")
        if isinstance(v, str) and _norm(v) in {"refused", "inconclusive", "mde_exceeds_margin", "not_certified"}:
            return True
        return False

    def issues_no_change_when_underpowered(label, this_mde, cell=None, top_level=False):
        if margin is None or this_mde is None:
            return
        if this_mde <= margin + 1e-15:
            return
        # A documented cell must mark the refusal. A claimed no-change
        # verdict at this MDE is always an issue.
        if cell is not None and not refused(cell):
            issues.append("no-change verdict is refused when MDE exceeds the stated margin (%s)" % label)
            return
        if top_level and verdicts:
            # top-level no-change with MDE > m, unless the block itself is marked refused
            if not refused(block):
                issues.append("no-change verdict is refused when MDE exceeds the stated margin (%s)" % label)

    if cell_mdes:
        for cell, cm in cell_mdes:
            n = cell.get("n")
            d = cell.get("flip_rate") or cell.get("d")
            label = "n=%s flip_rate=%s" % (n, d)
            issues_no_change_when_underpowered(label, cm, cell=cell)
    elif mde is not None:
        issues_no_change_when_underpowered("card MDE", mde, cell=block, top_level=True)

    # A card-level (or other non-cell) no-change verdict is also refused
    # when every reported MDE exceeds the margin, unless the margin-rule
    # block itself is marked refused.
    if verdicts and margin is not None:
        mdes = [cm for _, cm in cell_mdes]
        if mde is not None:
            mdes.append(mde)
        underpowered = bool(mdes) and all(x > margin + 1e-15 for x in mdes)
        external = [
            (path, val)
            for path, val in verdicts
            if not path.startswith("margin_rule.worlds")
            and not path.startswith("absence_power.worlds")
            and not path.startswith("non_inferiority.worlds")
        ]
        if underpowered and external and not refused(block):
            issues.append("no-change verdict is refused when MDE exceeds the stated margin (card)")

    return {
        "margin": margin,
        "mde": mde,
        "n_worlds": len(worlds),
        "paired": bool(paired),
        "three_way": True if three_way else False,
    }


def margin_rule_from_pilot(pilot):
    """Map the 2026-11-30 P120 absence-power box-pilot JSON into a margin_rule block."""
    if not isinstance(pilot, dict) or "cells" not in pilot or "margin" not in pilot:
        raise CardError("not a tool-17 P120 pilot JSON")
    cells = pilot.get("cells")
    if not isinstance(cells, list) or not cells:
        raise CardError("P120 pilot JSON has no cells")
    required = {"d", "n", "certify_A", "certify_B", "mde80"}
    for i, cell in enumerate(cells):
        if not isinstance(cell, dict) or not required.issubset(cell):
            raise CardError("P120 pilot cell %d lacks the P120 fields" % i)
        for key in ("certify_A", "certify_B"):
            if not isinstance(cell[key], dict):
                raise CardError("P120 pilot cell %d %s is not an object" % (i, key))

    margin = float(pilot["margin"])
    worlds = []
    a_at_3 = []
    b_at_3 = []
    mdes = []
    unchanged_b = []
    for cell in cells:
        mde = cell["mde80"]
        mde_rate = float(mde)
        world = {
            "n": int(cell["n"]),
            "flip_rate": float(cell["d"]),
            "mde80": mde_rate,
            "mde80_points": round(mde_rate * 100, 4),
            "no_change_refused": True if (margin is not None and mde_rate > margin) else False,
            "certify_not_significant_as_harmless": {str(k): float(v) for k, v in cell["certify_A"].items()},
            "certify_margin_rule": {str(k): float(v) for k, v in cell["certify_B"].items()},
        }
        worlds.append(world)
        if "-0.03" in cell["certify_A"] or -0.03 in { _safe_float(k) for k in cell["certify_A"] }:
            a_at_3.append(float(_cell_certify(world, "A", -0.03)))
            b_at_3.append(float(_cell_certify(world, "B", -0.03)))
        if cell["n"] == 144:
            mdes.append(mde_rate)
            unchanged_b.append(float(_cell_certify(world, "B", 0.0)))

    headline_a = [r for r, w in zip(a_at_3, worlds) if w["n"] == 144]
    headline_b = [r for r, w in zip(b_at_3, worlds) if w["n"] == 144]
    all_b_at_3 = [r for r in b_at_3 if r is not None]

    return {
        "proposal": "P120",
        "margin": margin,
        "margin_points": round(margin * 100, 4),
        "nominal": 0.95,
        "decision": "three_way",
        "decision_rule": (
            "one-sided 95% non-inferiority bound: excludes -m -> no change; "
            "excludes 0 the other way -> regression; else inconclusive. "
            "'Not significant' alone is never 'no change'. "
            "A no-change verdict is refused when the 80%-power MDE exceeds the margin."
        ),
        "paired": True,
        "paired_test": "exact_mcnemar",
        "flip_rates": sorted({w["flip_rate"] for w in worlds}),
        "n": sorted({w["n"] for w in worlds}),
        "true_changes": [-0.01, -0.03, -0.05, 0.0],
        "worlds": worlds,
        "headline": {
            "n": 144,
            "true_change": -0.03,
            "true_change_points": -3,
            "rule_A_range": [min(headline_a), max(headline_a)] if headline_a else None,
            "rule_B_max": max(headline_b) if headline_b else (max(all_b_at_3) if all_b_at_3 else None),
            "rule_B_max_all_cells": max(all_b_at_3) if all_b_at_3 else None,
            "mde80_range_points": [round(min(mdes) * 100, 4), round(max(mdes) * 100, 4)] if mdes else None,
            "unchanged_rule_B_range": [min(unchanged_b), max(unchanged_b)] if unchanged_b else None,
        },
        "pilot": {
            "script": "tool17_p120_absence_power_pilot_20261130.py",
            "runtime_s": pilot.get("seconds"),
            "R": pilot.get("R"),
            "seed": pilot.get("seed"),
            "notes": (
                "Small known-answer simulation, seeded, about 15 seconds, "
                "4,000 repeats. Our numbers. One design; the bound is a "
                "conditional Clopper-Pearson approximation; the margin was "
                "chosen by us; synthetic worlds only. This is not a "
                "reproduction of Zhang and Fan (arXiv:2611.37140)."
            ),
        },
    }


def _safe_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def attach_margin_rule(card, pilot):
    if not isinstance(card, dict):
        raise CardError("card is not a JSON object")
    out = json.loads(json.dumps(card))  # deep copy via JSON
    out["margin_rule"] = margin_rule_from_pilot(pilot)
    prop = out.get("proposal")
    if prop in (None, "P94"):
        out["proposal"] = "P94+P120"
    elif isinstance(prop, str) and "P120" not in prop:
        out["proposal"] = prop + "+P120"
    return out


def evaluate_card(doc):
    issues = []
    notes = []
    if not isinstance(doc, dict):
        raise CardError("card is not a JSON object")
    schema = doc.get("schema")
    if schema and schema != SCHEMA:
        issues.append("unexpected schema %r (expected %s)" % (schema, SCHEMA))

    interval = evaluate_interval(doc, issues)
    change = evaluate_change_floor(doc, issues)
    noise = evaluate_noise_split(doc, issues)
    if noise is None:
        notes.append("this card has no method-level verdict, so the sigma^2 / tau^2 split is not required here")
    selection = evaluate_selection(doc, issues)
    margin = evaluate_margin_rule(doc, issues)
    if margin is None:
        notes.append("this card has no no-change verdict, so the P120 margin rule is not required here")

    complete = not issues
    return {
        "complete": complete,
        "issues": issues,
        "notes": notes,
        "interval": interval,
        "change_floor": change,
        "noise_split": noise,
        "selection": selection,
        "margin_rule": margin,
    }


def cards_from_pilot(pilot):
    """Map the 2026-11-26 RKC0 interval-floor box-pilot JSON into a v1 card."""
    if not isinstance(pilot, dict) or "A_interval_coverage_nominal_0.95" not in pilot:
        raise CardError("not a tool-17 P94 pilot JSON")
    coverage = pilot["A_interval_coverage_nominal_0.95"]
    gate = pilot["B_change_gate_reject_rate"]
    select = pilot["C_selection_on_noise"]
    worlds = {}
    for name, methods in coverage.items():
        worlds[name] = {
            method: {"coverage": float(vals["coverage"]), "mean_width": float(vals["mean_width"])}
            for method, vals in methods.items()
        }
    # Headline cells used on the public card: 98% pass rate at n = 10, 20, 30.
    headline = {
        str(n): {
            method: worlds["binary_p0.98_n%d" % n][method]["coverage"]
            for method in ("wald", "student_t", "bootstrap", "gaffke")
        }
        for n in (10, 20, 30)
    }
    gaffke_coverages = [methods["gaffke"]["coverage"] for methods in coverage.values()]
    return {
        "schema": SCHEMA,
        "title": "RKC0 interval and rerun controls card",
        "proposal": "P94",
        "score_type": "pass_fail",
        "interval": {
            "certifying_method": "gaffke",
            "score_type": "pass_fail",
            "nominal_coverage": 0.95,
            "contrast_methods": ["wald", "student_t", "bootstrap"],
            "coverage_worlds": worlds,
            "headline_binary_p0.98": headline,
            "gaffke_coverage_range": [min(gaffke_coverages), max(gaffke_coverages)],
        },
        "change_floor": {
            "n_replicas": 3,
            "also_reported": [5],
            "floor_used": "floor3_p95_binomial",
            "construction": "restart and reorder",
            "worlds": {
                "unchanged": dict(gate["unchanged"]),
                "changed": dict(gate["changed_+1.5pct_items_flip"]),
            },
            "changed_world": "+1.5% item flips",
        },
        "selection": {
            "rule": "per-task gate",
            "tasks": select["tasks"],
            "runs_per_condition": select["runs_per_condition"],
            "true_effect_pp": select["true_effect_pp"],
            "shuffle_null": {
                "in_sample_gain_pp_mean": select["in_sample_gain_pp_mean"],
                "in_sample_gain_pp_p5_p95": list(select["in_sample_gain_pp_p5_p95"]),
                "held_out_gain_pp_mean": select["held_out_gain_pp_mean"],
                "held_out_gain_pp_p5_p95": list(select["held_out_gain_pp_p5_p95"]),
                "share_tasks_baseline_0_of_3_cannot_show_decrease": select[
                    "share_tasks_baseline_0_of_3_cannot_show_decrease"
                ],
            },
            "held_out": {"gain_pp_mean": select["held_out_gain_pp_mean"]},
            "arithmetic_floor_share": select["share_tasks_baseline_0_of_3_cannot_show_decrease"],
        },
        "method_level": False,
        "pilot": {
            "script": "tool17_p94_interval_floor_pilot_20261126.py",
            "runtime_s": pilot.get("seconds"),
            "notes": (
                "Small known-answer simulation, seeded, about 7 seconds. Our "
                "numbers. This is not a reproduction of Abraham (arXiv:2611.29512) "
                "or Rane (arXiv:2611.29663)."
            ),
        },
    }


def check_html(html, card=None):
    issues = []
    if 'id="rkc0-interval-controls"' not in html and "id='rkc0-interval-controls'" not in html:
        issues.append("HTML is missing id=\"rkc0-interval-controls\"")
    start = html.find('id="rkc0-interval-controls"')
    if start < 0:
        start = html.find("id='rkc0-interval-controls'")
    snippet = html
    if start >= 0:
        sec = html.rfind("<section", 0, start)
        end = html.find("</section>", start)
        if sec >= 0 and end > sec:
            snippet = html[sec : end + len("</section>")]
    text = re.sub(r"<[^>]+>", " ", snippet)
    text_l = text.lower()
    for phrase in REQUIRED_HTML_PHRASES:
        if phrase not in text_l:
            if phrase == "replica" and ("rerun" in text_l or "re-run" in text_l):
                continue
            if phrase == "held-out" and "held out" in text_l:
                continue
            if phrase == "gaffke" and "exact" in text_l and "clopper" in text_l:
                continue
            issues.append("HTML is missing the phrase %r" % phrase)
    banned = re.search(
        r"\b(solved|proved|caught)\b|the AI honesty layer|no resolvable difference|\bno loss\b",
        text,
        re.I,
    )
    if banned:
        issues.append("HTML card uses the wording %r" % banned.group(0))
    if card:
        blob = text.replace("\u2212", "-")
        # Headline figures from the 98% pass-rate worlds and the change floor.
        if "18" not in blob and "0.18" not in blob:
            issues.append("HTML is missing the Wald coverage 18% at n=10")
        if "48.6" not in blob and "49%" not in blob and "half" not in text_l:
            issues.append("HTML is missing the single-pair unchanged reject rate 48.6%")
        if "9.46" not in blob:
            issues.append("HTML is missing the in-sample shuffle gain 9.46 pp")
        if "0.02" not in blob:
            issues.append("HTML is missing the held-out shuffle gain 0.02 pp")
        interval = (card.get("interval") or {})
        if interval.get("certifying_method") and str(interval["certifying_method"]).lower() not in text_l:
            if "gaffke" not in text_l:
                issues.append("HTML does not name the certifying interval method")
        margin = card.get("margin_rule") or card.get("absence_power") or {}
        if isinstance(margin, dict) and margin:
            if "margin" not in text_l:
                issues.append("HTML is missing the stated margin")
            if "inconclusive" not in text_l:
                issues.append("HTML is missing the inconclusive branch of the three-way rule")
            headline = margin.get("headline") or {}
            a_range = headline.get("rule_A_range") or []
            if a_range:
                # 0.881 -> 88.1
                lo = min(a_range) * 100
                lo_s = ("%.1f" % lo).rstrip("0").rstrip(".")
                if lo_s not in blob and "88.1" not in blob and "90%" not in blob and "88%" not in blob:
                    issues.append("HTML is missing the n=144 'not significant' as harmless rate")
            b_max = headline.get("rule_B_max")
            if b_max is not None:
                if "2.0" not in blob and "2%" not in blob and "1.95" not in blob and "at most 2" not in text_l:
                    issues.append("HTML is missing the n=144 margin-rule certify rate (at most 2%)")
            if "144" not in blob:
                issues.append("HTML is missing the n=144 headline")
            if "8.5" not in blob and "mde" not in text_l:
                issues.append("HTML is missing the 80%-power MDE at n=144")
    return issues


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(doc):
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    p.add_argument("path", nargs="?", help="a v1 controls card JSON, or a pilot JSON with --from-pilot")
    p.add_argument("--from-pilot", action="store_true", help="read a P94 box-pilot JSON and emit a v1 card")
    p.add_argument("--from-p120-pilot", metavar="JSON", help="P120 absence-power pilot JSON; merge a margin_rule block into the card")
    p.add_argument("-o", "--output", help="write the card JSON here (with --from-pilot)")
    p.add_argument("--check-html", metavar="HTML", help="check a published page for the required card copy")
    p.add_argument("--card", help="v1 card JSON to check the HTML against, or a base card to merge --from-p120-pilot into")
    args = p.parse_args(argv)

    if args.from_pilot or args.from_p120_pilot:
        if args.from_pilot and not args.path:
            print("rkc0_interval_card: --from-pilot needs a pilot JSON path", file=sys.stderr)
            return 1
        if args.from_p120_pilot and not args.from_pilot and not args.card:
            print("rkc0_interval_card: --from-p120-pilot needs --from-pilot or --card", file=sys.stderr)
            return 1
        try:
            if args.from_pilot:
                card = cards_from_pilot(_load_json(args.path))
            else:
                card = _load_json(args.card)
                if not isinstance(card, dict):
                    raise CardError("--card is not a JSON object")
            if args.from_p120_pilot:
                card = attach_margin_rule(card, _load_json(args.from_p120_pilot))
            report = evaluate_card(card)
        except KeyError as e:
            print("rkc0_interval_card: pilot JSON lacks the field %s; --from-pilot needs the P94 or P120 pilot format" % e,
                  file=sys.stderr)
            return 1
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print("rkc0_interval_card: %s" % e, file=sys.stderr)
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
                print("rkc0_interval_card: %s" % issue, file=sys.stderr)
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
            print("rkc0_interval_card: %s" % e, file=sys.stderr)
            return 1
        print(
            json.dumps(
                {
                    k: report[k]
                    for k in ("complete", "issues", "notes", "interval", "change_floor", "noise_split", "selection", "margin_rule")
                },
                indent=2,
                default=str,
            )
        )
        if not report["complete"]:
            for issue in report["issues"]:
                print("rkc0_interval_card: %s" % issue, file=sys.stderr)
    if args.check_html:
        try:
            if args.card and card is None:
                card = _load_json(args.card)
            with open(args.check_html, encoding="utf-8") as f:
                html = f.read()
        except (OSError, ValueError) as e:
            print("rkc0_interval_card: %s" % e, file=sys.stderr)
            return 1
        if card is not None and not isinstance(card, dict):
            print("rkc0_interval_card: --card is not a JSON object", file=sys.stderr)
            return 1
        html_issues = check_html(html, card)
        for issue in html_issues:
            print("rkc0_interval_card: %s" % issue, file=sys.stderr)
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
