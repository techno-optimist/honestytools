#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""rotated_lens_card — P90 controls card for every rotated-lens result.

A rotated-lens result is incomplete until it carries this card. The card does not
run a model. It checks that a result JSON (or a published HTML card) states the
required controls and that any credit it claims is justified by those numbers.

WHAT THIS CHECKS

  (a) CONTROLS. The fitted rotation is reported beside at least 50 Haar-random
      orthogonal maps and 50 shuffled-pair Procrustes fits (p95 of each, and the
      percentile of the fitted score among them), a no-rotation / identity map,
      and, within one model, the source-probe reading on the target layer
      (ambient identity) when the width is full. Credit the rotation for a
      quantity only if the fitted score is strictly above the larger p95 and
      only with a gain over the identity map used for that quantity.

  (b) LAYER SELECTION. Layers must be chosen on a held-out validation split by
      the functional quantity claimed (transfer AUROC, accuracy, or swap
      success), never by a geometric similarity score (CKA, mKNN). The
      similarity score is reported beside it. Flag CEILING when validation
      saturates, because selection is then uninformative.

  (c) SCALE AND INTERCEPT. The global scale s and the carried intercept must be
      stated. Credit a scale fix for decision accuracy only if a change is
      shown; an intercept near zero cannot move a carried decision.

  (d) CROSS-MODEL. Cross-model claims must include a chain check (A->B->C vs
      A->C).

  (e) LAYER-CHOICE FIRMNESS (P168). Every grid cell is scored on validation, and
      the card prints the plausible set: the cells within one binomial SE of the
      validation pick, with their layer ranges and an on-edge flag. It prints how
      often at least 1,000 bootstrap resamples of the validation swaps choose
      each cell, and what each of at least 3 subject splits chooses. It prints
      transfer at the pick with the test range across the plausible set and the
      validation optimism (validation minus test at the pick), and a mean-key
      control (the recipient's mean training key) beside the random and shuffled
      rotations. "Layer X carries the key" is allowed only when the plausible set
      is narrow (at most MAX_TIED_CELLS cells) and stable (the modal bootstrap
      pick in at least MIN_MODAL_SHARE of resamples, and the same pick in every
      split); otherwise the card says "layer not identified". The checker
      recomputes the pick, the plausible set and the bootstrap counts from the
      grid and rejects a card whose stated figures or claim do not follow.

The ranking/threshold split (P64) is kept: AUROC and carried-threshold accuracy
are credited separately. A 0.001 AUROC difference is not treated as a ranking
gain (see MIN_RANKING_GAIN).

    python3 -B rotated_lens_card.py CARD.json
    python3 -B rotated_lens_card.py --from-pilot PILOT.json [--with-firmness P168_PILOT.json]
    python3 -B rotated_lens_card.py --firmness-from-pilot P168_PILOT.json
    python3 -B rotated_lens_card.py --check-html research.html --card CARD.json

Stdlib only. Exit 0 if the card is complete and any credit it claims is
justified. Exit 1 if required fields are missing or a credit is unjustified.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from typing import Any

SCHEMA = "honestytools.rotated_lens_card.v1"
MIN_CONTROLS = 50
MIN_RANKING_GAIN = 0.005
MIN_ACCURACY_GAIN = 0.01
INTERCEPT_NEAR_ZERO = 0.01
CEILING_AUROC = 0.999
# P168 layer-choice firmness.
MIN_BOOTSTRAP = 1000
MIN_SPLITS = 3
MAX_TIED_CELLS = 2  # "narrow": the pick plus at most one other cell within one SE
MIN_MODAL_SHARE = 0.80  # "stable": modal bootstrap pick in at least 80% of resamples
NOT_IDENTIFIED = "layer not identified"
FIRMNESS_TOL = 0.0006
TRANSFER_METHODS = {
    "heldout_transfer",
    "heldout_transfer_auroc",
    "heldout_transfer_accuracy",
    "heldout_swap_success",
    "held-out transfer",
    "held-out transfer auroc",
    "held-out transfer accuracy",
    "held-out swap success",
}
SIMILARITY_METHODS = {
    "cka",
    "linear_cka",
    "linear-cka",
    "mknn",
    "mknn10",
    "mutual_nearest_neighbours",
    "mutual nearest neighbours",
    "similarity",
    "geometric_similarity",
}


class CardError(ValueError):
    pass


def percentile_linear(values, q):
    """Numpy default method='linear' percentile; q is 0..100."""
    xs = sorted(float(x) for x in values)
    n = len(xs)
    if n == 0:
        raise CardError("percentile of an empty list")
    if n == 1:
        return xs[0]
    pos = (float(q) / 100.0) * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return xs[lo]
    w = pos - lo
    return xs[lo] * (1.0 - w) + xs[hi] * w


def percentile_rank(score, values):
    """Percent of control scores strictly below `score`, 0..100."""
    xs = [float(x) for x in values]
    if not xs:
        raise CardError("percentile rank of an empty list")
    below = sum(1 for x in xs if x < float(score))
    return 100.0 * below / len(xs)


def _get(d, *keys, default=None):
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def _num(value, field):
    if value is None:
        raise CardError("missing number: %s" % field)
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise CardError("not a number: %s (%r)" % (field, value)) from exc


def _int(value, field):
    if value is None:
        raise CardError("missing integer: %s" % field)
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise CardError("not an integer: %s (%r)" % (field, value)) from exc


def _norm_method(value):
    return re.sub(r"[\s-]+", "_", str(value or "").strip().lower())


def _control_block(block, name, fitted_auroc, issues, notes):
    if not isinstance(block, dict):
        issues.append("missing %s control block" % name)
        return None
    n = block.get("n")
    if n is None:
        scores = block.get("scores") or block.get("auroc_scores")
        n = len(scores) if scores else None
    try:
        n = int(n)
    except (TypeError, ValueError):
        issues.append("%s: n is not an integer" % name)
        return None
    if n < MIN_CONTROLS:
        issues.append("%s: n=%s, need at least %d" % (name, n, MIN_CONTROLS))
    p95 = block.get("auroc_p95")
    percentile = block.get("fitted_percentile")
    scores = block.get("scores") or block.get("auroc_scores")
    if scores is not None:
        if len(scores) != n:
            issues.append("%s: %d scores but n=%d" % (name, len(scores), n))
        computed_p95 = percentile_linear(scores, 95)
        computed_pct = percentile_rank(fitted_auroc, scores)
        if p95 is None:
            p95 = computed_p95
        elif abs(float(p95) - computed_p95) > 0.006:
            issues.append(
                "%s: stated p95 %s does not match scores (%.3f)"
                % (name, p95, computed_p95)
            )
        if percentile is None:
            percentile = computed_pct
        elif abs(float(percentile) - computed_pct) > 0.6:
            issues.append(
                "%s: stated percentile %s does not match scores (%.1f)"
                % (name, percentile, computed_pct)
            )
    if p95 is None:
        issues.append("%s: auroc_p95 is missing" % name)
        return None
    if percentile is None:
        issues.append("%s: fitted_percentile is missing (and no scores to recompute it)" % name)
        return None
    return {
        "n": n,
        "auroc_median": block.get("auroc_median"),
        "auroc_p95": float(p95),
        "fitted_percentile": float(percentile),
    }


def _identity_map(setting):
    """Identity used for credit: ambient (source probe on the target layer) when
    present, otherwise no-rotation in the same principal bases."""
    ambient = setting.get("ambient_identity")
    principal = setting.get("no_rotation_principal") or setting.get("no_rotation")
    if isinstance(ambient, dict) and ambient.get("auroc") is not None:
        return "ambient_identity", ambient
    if isinstance(principal, dict) and principal.get("auroc") is not None:
        return "no_rotation_principal", principal
    return None, None


def evaluate_setting(setting, intercept, issues, notes):
    label = "k=%s" % setting.get("k", "?")
    fitted = setting.get("fitted") or {}
    if fitted.get("auroc") is None:
        issues.append("%s: fitted AUROC is missing" % label)
        return None
    fitted_auroc = _num(fitted.get("auroc"), "%s fitted.auroc" % label)
    fitted_acc = fitted.get("accuracy_carried")
    if fitted_acc is not None:
        fitted_acc = _num(fitted_acc, "%s fitted.accuracy_carried" % label)

    if setting.get("scale_s") is None:
        issues.append("%s: scale s is missing" % label)
        scale_s = None
    else:
        scale_s = _num(setting.get("scale_s"), "%s scale_s" % label)

    random = _control_block(
        setting.get("random_rotations") or setting.get("random"),
        "%s random rotations" % label,
        fitted_auroc,
        issues,
        notes,
    )
    shuffled = _control_block(
        setting.get("shuffled_pair_rotations") or setting.get("shuffled_pair"),
        "%s shuffled-pair rotations" % label,
        fitted_auroc,
        issues,
        notes,
    )
    ident_name, ident = _identity_map(setting)
    if ident is None:
        issues.append("%s: no-rotation / identity map is missing" % label)

    larger_p95 = None
    above_controls = False
    if random and shuffled:
        larger_p95 = max(random["auroc_p95"], shuffled["auroc_p95"])
        above_controls = fitted_auroc > larger_p95
    elif random or shuffled:
        issues.append("%s: both random and shuffled-pair controls are required" % label)

    ranking_gain = None
    accuracy_gain = None
    credit_ranking = False
    credit_accuracy = False
    if ident is not None:
        ident_auroc = _num(ident.get("auroc"), "%s %s.auroc" % (label, ident_name))
        ranking_gain = fitted_auroc - ident_auroc
        if above_controls and ranking_gain >= MIN_RANKING_GAIN:
            credit_ranking = True
        elif above_controls and ranking_gain is not None and ranking_gain <= 0.001 + 1e-12:
            notes.append(
                "%s: fitted AUROC is above the control p95 but has no ranking gain "
                "over %s (%.3f vs %.3f)"
                % (label, ident_name, fitted_auroc, ident_auroc)
            )
        if fitted_acc is not None and ident.get("accuracy_carried") is not None:
            ident_acc = _num(ident.get("accuracy_carried"), "%s %s.accuracy_carried" % (label, ident_name))
            accuracy_gain = fitted_acc - ident_acc
            if above_controls and accuracy_gain >= MIN_ACCURACY_GAIN:
                credit_accuracy = True

    # Claimed credits in the JSON, if any, must be justified.
    claimed = setting.get("credit") or {}
    if claimed.get("ranking") and not credit_ranking:
        issues.append("%s: card credits ranking, but the numbers do not justify it" % label)
    if claimed.get("accuracy") and not credit_accuracy:
        issues.append("%s: card credits carried accuracy, but the numbers do not justify it" % label)
    if claimed.get("scale"):
        scale_ok, scale_reason = _scale_credit_ok(setting, intercept)
        if not scale_ok:
            issues.append("%s: card credits a scale fix, but %s" % (label, scale_reason))

    scale_changes = setting.get("scale_changes_decisions")
    if scale_changes is True:
        scale_ok, scale_reason = _scale_credit_ok(setting, intercept)
        if not scale_ok:
            issues.append("%s: scale_changes_decisions is true, but %s" % (label, scale_reason))

    return {
        "k": setting.get("k"),
        "fitted_auroc": fitted_auroc,
        "fitted_accuracy_carried": fitted_acc,
        "scale_s": scale_s,
        "identity_used": ident_name,
        "larger_p95": larger_p95,
        "random_percentile": None if not random else random["fitted_percentile"],
        "shuffled_percentile": None if not shuffled else shuffled["fitted_percentile"],
        "above_controls": above_controls,
        "ranking_gain": ranking_gain,
        "accuracy_gain": accuracy_gain,
        "credit_ranking": credit_ranking,
        "credit_accuracy": credit_accuracy,
    }


def _scale_credit_ok(setting, intercept):
    if intercept is None:
        return False, "the intercept is not stated"
    if abs(float(intercept)) <= INTERCEPT_NEAR_ZERO:
        return False, "the intercept is near zero (%.4f), so a global scale cannot move a carried decision" % float(intercept)
    rot = (setting.get("fitted_rotation_only") or setting.get("rotation_only") or {})
    scaled = (setting.get("fitted_rotation_plus_scale") or setting.get("rotation_plus_scale") or {})
    if rot.get("accuracy_carried") is not None and scaled.get("accuracy_carried") is not None:
        if abs(float(scaled["accuracy_carried"]) - float(rot["accuracy_carried"])) < 1e-9:
            return False, "rotation-only and rotation-plus-scale accuracy are the same"
        return True, "accuracy changed"
    if setting.get("scale_changes_decisions") is True and setting.get("credit", {}).get("scale"):
        # already handled; without a shown pair we cannot credit
        return False, "no rotation-only vs rotation-plus-scale accuracy is shown"
    return False, "no rotation-only vs rotation-plus-scale accuracy is shown"


def _cell_layers(cell):
    """'14-18' -> (14, 18): donor (source) layer, recipient (target) layer."""
    m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(cell))
    if not m:
        raise CardError("grid cell %r is not a layer pair like '14-18'" % (cell,))
    return int(m.group(1)), int(m.group(2))


def _split_label(split, index):
    seed = split.get("seed") if isinstance(split, dict) else None
    return "split %s" % (seed if seed is not None else index + 1)


def evaluate_split(split, index, issues):
    """Recompute one subject split's pick, plausible set and bootstrap agreement."""
    label = _split_label(split, index)
    if not isinstance(split, dict):
        issues.append("P168: %s is not an object" % label)
        return None
    val = split.get("val")
    if not isinstance(val, dict) or len(val) < 2:
        issues.append("P168: %s: every grid cell must be scored on validation (val is missing or has under 2 cells)" % label)
        return None
    try:
        scores = {str(c): _num(v, "%s val[%s]" % (label, c)) for c, v in val.items()}
        layers = {c: _cell_layers(c) for c in scores}
    except CardError as exc:
        issues.append("P168: %s: %s" % (label, exc))
        return None
    if any(v < 0 or v > 1 for v in scores.values()):
        issues.append("P168: %s: a validation score is not a rate in 0..1" % label)
        return None
    best = max(scores.values())
    pick = split.get("pick")
    if pick is None or str(pick) not in scores:
        issues.append("P168: %s: pick is missing or not a grid cell" % label)
        return None
    pick = str(pick)
    if scores[pick] < best - 1e-12:
        issues.append(
            "P168: %s: the stated pick %s scores %.4f on validation but the best cell scores %.4f"
            % (label, pick, scores[pick], best)
        )
    se = split.get("val_se")
    if se is None:
        issues.append("P168: %s: val_se is missing" % label)
        return None
    se = _num(se, "%s val_se" % label)
    if se <= 0:
        issues.append("P168: %s: val_se must be positive" % label)
        return None
    plausible = sorted(c for c, v in scores.items() if v >= scores[pick] - se - 1e-12)
    stated = split.get("plausible_set")
    if not isinstance(stated, list) or not stated:
        issues.append("P168: %s: the plausible set (cells within one SE of the pick) is not printed" % label)
    elif sorted(str(c) for c in stated) != plausible:
        issues.append(
            "P168: %s: the stated plausible set has %d cells but the grid gives %d within one SE of the pick"
            % (label, len(stated), len(plausible))
        )
    src_layers = sorted({layers[c][0] for c in plausible})
    tgt_layers = sorted({layers[c][1] for c in plausible})
    all_src = sorted({a for a, _ in layers.values()})
    all_tgt = sorted({b for _, b in layers.values()})
    pa, pb = layers[pick]
    on_edge = pa in (all_src[0], all_src[-1]) or pb in (all_tgt[0], all_tgt[-1])
    if split.get("on_edge") is not None and bool(split["on_edge"]) != on_edge:
        issues.append("P168: %s: the stated on-edge flag does not match the grid" % label)

    boot = split.get("bootstrap")
    if not isinstance(boot, dict):
        boot = {"n_resamples": None, "pick_freq": split.get("bootstrap_pick_freq")}
    n_boot = boot.get("n_resamples")
    freq = boot.get("pick_freq")
    modal_cell, modal_share = None, None
    try:
        n_boot = int(n_boot)
    except (TypeError, ValueError):
        issues.append("P168: %s: bootstrap n_resamples is missing" % label)
        n_boot = None
    if n_boot is not None and n_boot < MIN_BOOTSTRAP:
        issues.append("P168: %s: %d bootstrap resamples, need at least %d" % (label, n_boot, MIN_BOOTSTRAP))
    if not isinstance(freq, dict) or not freq:
        issues.append("P168: %s: bootstrap pick frequencies are missing" % label)
    else:
        try:
            counts = {str(c): int(v) for c, v in freq.items()}
        except (TypeError, ValueError):
            counts = None
            issues.append("P168: %s: bootstrap pick frequencies are not integers" % label)
        if counts is not None:
            unknown = [c for c in counts if c not in scores]
            if unknown:
                issues.append("P168: %s: bootstrap picks a cell that is not on the grid (%s)" % (label, unknown[0]))
            if n_boot is not None and sum(counts.values()) != n_boot:
                issues.append(
                    "P168: %s: bootstrap counts add to %d, not the %d resamples stated"
                    % (label, sum(counts.values()), n_boot)
                )
            if n_boot:
                modal_cell, modal_n = max(counts.items(), key=lambda kv: kv[1])
                modal_share = modal_n / float(n_boot)
                pick_share = counts.get(pick, 0) / float(n_boot)
                stated_share = boot.get("modal_share")
                if stated_share is not None and abs(float(stated_share) - modal_share) > FIRMNESS_TOL:
                    issues.append(
                        "P168: %s: stated modal share %s does not match the counts (%.3f)"
                        % (label, stated_share, modal_share)
                    )
            else:
                pick_share = None
    if modal_share is None:
        pick_share = None

    test_pick = split.get("test_pick")
    optimism = None
    if test_pick is None:
        issues.append("P168: %s: transfer at the pick (test_pick) is missing" % label)
    else:
        test_pick = _num(test_pick, "%s test_pick" % label)
        optimism = scores[pick] - test_pick
        stated_opt = split.get("validation_optimism")
        if stated_opt is not None and abs(float(stated_opt) - optimism) > FIRMNESS_TOL:
            issues.append(
                "P168: %s: stated validation optimism %s does not match validation minus test at the pick (%.4f)"
                % (label, stated_opt, optimism)
            )
    rng = split.get("test_range_plausible")
    if (
        not isinstance(rng, (list, tuple))
        or len(rng) != 2
        or any(not isinstance(x, (int, float)) for x in rng)
    ):
        issues.append("P168: %s: the test range across the plausible set is missing" % label)
    elif rng[0] > rng[1]:
        issues.append("P168: %s: test range is reversed" % label)
    elif test_pick is not None and not (rng[0] - 1e-9 <= test_pick <= rng[1] + 1e-9):
        issues.append("P168: %s: transfer at the pick lies outside the stated range across the plausible set" % label)
    test_cells = split.get("test")
    if isinstance(test_cells, dict) and isinstance(rng, (list, tuple)) and len(rng) == 2:
        try:
            t_in = [float(test_cells[c]) for c in plausible]
        except (KeyError, TypeError, ValueError):
            t_in = None
            issues.append("P168: %s: test scores are missing for some plausible cells" % label)
        if t_in and (abs(min(t_in) - rng[0]) > FIRMNESS_TOL or abs(max(t_in) - rng[1]) > FIRMNESS_TOL):
            issues.append("P168: %s: the stated test range does not match the test scores of the plausible set" % label)
    if split.get("mean_key_at_pick") is None and split.get("mean_key_test_at_pick") is None:
        issues.append("P168: %s: the mean-key control is missing" % label)
        mean_key = None
    else:
        mean_key = _num(
            split.get("mean_key_at_pick") if split.get("mean_key_at_pick") is not None else split.get("mean_key_test_at_pick"),
            "%s mean_key_at_pick" % label,
        )
    return {
        "label": label,
        "seed": split.get("seed"),
        "pick": pick,
        "n_cells": len(scores),
        "plausible_set": plausible,
        "n_tied": len(plausible),
        "donor_layers_tied": [src_layers[0], src_layers[-1]],
        "recipient_layers_tied": [tgt_layers[0], tgt_layers[-1]],
        "on_edge": on_edge,
        "bootstrap_n": n_boot,
        "bootstrap_modal_cell": modal_cell,
        "bootstrap_modal_share": modal_share,
        "bootstrap_pick_share": pick_share,
        "transfer_at_pick": test_pick,
        "test_range_plausible": list(rng) if isinstance(rng, (list, tuple)) else None,
        "validation_optimism": optimism,
        "mean_key_at_pick": mean_key,
        "narrow": len(plausible) <= MAX_TIED_CELLS,
        "stable_bootstrap": modal_share is not None and modal_share >= MIN_MODAL_SHARE and modal_cell == pick,
    }


def evaluate_firmness(block, validation_ceiling, issues, notes):
    """P168: how firmly validation pins down the swap layers, and what the card may say about it."""
    if not isinstance(block, dict):
        issues.append(
            "P168: layer_choice_firmness block is missing (plausible set, bootstrap pick frequency, "
            "subject splits, mean-key control)"
        )
        return None
    scope = block.get("scope")
    if scope not in ("this_result", "companion_check"):
        issues.append("P168: layer_choice_firmness.scope must be 'this_result' or 'companion_check'")
    if not str(block.get("setup") or "").strip():
        issues.append("P168: layer_choice_firmness.setup is missing (name the models, items and splits it was measured on)")
    splits = block.get("splits")
    if not isinstance(splits, list) or len(splits) < MIN_SPLITS:
        issues.append(
            "P168: %d subject splits, need at least %d"
            % (len(splits) if isinstance(splits, list) else 0, MIN_SPLITS)
        )
        splits = splits if isinstance(splits, list) else []
    reports = [evaluate_split(sp, i, issues) for i, sp in enumerate(splits)]
    reports = [r for r in reports if r]
    picks = [r["pick"] for r in reports]
    modal_pick, split_agree = None, None
    if picks:
        modal_pick = max(set(picks), key=picks.count)
        split_agree = picks.count(modal_pick) / float(len(picks))
    narrow = bool(reports) and all(r["narrow"] for r in reports)
    stable = (
        bool(reports)
        and len(reports) >= MIN_SPLITS
        and all(r["stable_bootstrap"] for r in reports)
        and split_agree == 1.0
    )
    firm = narrow and stable and scope == "this_result" and not validation_ceiling
    claim_block = block.get("layer_claim")
    claim = None
    if not isinstance(claim_block, dict) or not claim_block.get("claim"):
        issues.append("P168: layer_choice_firmness.layer_claim.claim is missing (say a layer, or '%s')" % NOT_IDENTIFIED)
    else:
        claim = str(claim_block["claim"]).strip()
        wording = str(claim_block.get("wording") or "")
        says_layer = claim.lower() != NOT_IDENTIFIED
        if not says_layer and re.search(r"carries the key", wording, re.IGNORECASE):
            issues.append("P168: the card says '%s' but its wording says a layer carries the key" % NOT_IDENTIFIED)
        if says_layer and not firm:
            reasons = []
            if scope != "this_result":
                reasons.append("the firmness was measured on a companion check, not this result")
            if validation_ceiling:
                reasons.append("validation transfer saturated (ceiling)")
            if not narrow:
                reasons.append(
                    "the plausible set is wide (%s cells; at most %d allowed)"
                    % ("/".join(str(r["n_tied"]) for r in reports), MAX_TIED_CELLS)
                )
            if not stable:
                reasons.append(
                    "the pick is not stable (modal bootstrap share %s; picks %s)"
                    % (
                        "/".join("%.0f%%" % (100 * r["bootstrap_modal_share"]) if r["bootstrap_modal_share"] is not None else "?" for r in reports),
                        "/".join(picks),
                    )
                )
            issues.append(
                "P168: the card says layer %s carries the key, but %s; it must say '%s'"
                % (claim_block.get("layer", claim), "; ".join(reasons), NOT_IDENTIFIED)
            )
        if says_layer and firm and str(claim_block.get("layer")) != modal_pick:
            issues.append("P168: the card names layer %s but every split picked %s" % (claim_block.get("layer"), modal_pick))
    if claim is not None and claim.lower() == NOT_IDENTIFIED:
        notes.append("P168: %s (plausible set %s cells, picks %s)" % (NOT_IDENTIFIED, "/".join(str(r["n_tied"]) for r in reports), "/".join(picks)))
    return {
        "scope": scope,
        "n_splits": len(reports),
        "splits": reports,
        "modal_pick": modal_pick,
        "split_agreement": split_agree,
        "narrow": narrow,
        "stable": stable,
        "firm": firm,
        "claim": claim,
    }


def evaluate_card(doc):
    issues = []
    notes = []
    if not isinstance(doc, dict):
        raise CardError("card is not a JSON object")
    schema = doc.get("schema")
    if schema and schema != SCHEMA:
        issues.append("unexpected schema %r (expected %s)" % (schema, SCHEMA))

    intercept = doc.get("intercept")
    if intercept is None:
        issues.append("carried intercept is missing")
    else:
        intercept = _num(intercept, "intercept")

    selection = doc.get("layer_selection") or {}
    method_raw = selection.get("method")
    if not method_raw:
        issues.append("layer_selection.method is missing")
        method_ok = False
        method_norm = ""
    else:
        method_norm = _norm_method(method_raw)
        if method_norm in {_norm_method(m) for m in SIMILARITY_METHODS}:
            issues.append("layers were chosen by a geometric similarity score (%s); P90 requires held-out transfer" % method_raw)
            method_ok = False
        elif method_norm in {_norm_method(m) for m in TRANSFER_METHODS}:
            method_ok = True
        else:
            issues.append("layer_selection.method %r is not a held-out transfer method" % method_raw)
            method_ok = False

    ceiling = bool(selection.get("validation_ceiling"))
    if ceiling:
        notes.append("CEILING: validation transfer saturated, so layer selection is uninformative")

    settings = doc.get("settings")
    if not settings:
        issues.append("settings list is missing")
        setting_reports = []
    else:
        setting_reports = [evaluate_setting(s, intercept, issues, notes) for s in settings]
        setting_reports = [s for s in setting_reports if s]

    cross_model = bool(doc.get("cross_model"))
    if not cross_model:
        models = {doc.get("source_model"), doc.get("target_model")} - {None}
        if len(models) > 1:
            cross_model = True
    chain = doc.get("chain_check")
    if cross_model:
        if not isinstance(chain, dict) or chain.get("a_b_c") is None or chain.get("a_c") is None:
            issues.append("cross-model claim is missing a chain check (A->B->C vs A->C)")
            chain_ok = False
        else:
            chain_ok = True
    else:
        chain_ok = True

    firmness = evaluate_firmness(doc.get("layer_choice_firmness"), ceiling, issues, notes)

    complete = not issues
    return {
        "complete": complete,
        "issues": issues,
        "notes": notes,
        "intercept": intercept,
        "layer_choice": firmness,
        "layer_method_ok": method_ok,
        "validation_ceiling": ceiling,
        "cross_model": cross_model,
        "chain_ok": chain_ok,
        "settings": setting_reports,
    }


def cards_from_pilot(pilot):
    """Map the 2026-11-26 SmolLM2 box-pilot JSON into a v1 controls card."""
    if not isinstance(pilot, dict) or "B20_k64" not in pilot:
        raise CardError("not a tool-05 P90 pilot JSON")
    intercept = pilot["carried_intercept_bA"]
    sweep = {int(k): v for k, v in (pilot.get("sweep_k576_rotation_plus_scale") or {}).items()}
    ceiling_layers = [b for b, v in sweep.items() if v.get("val_auc", 0) >= CEILING_AUROC]
    if not ceiling_layers and _get(pilot, "layer_selection_ceiling", "validation_auc_ceiling_layers"):
        ceiling_layers = list(pilot["layer_selection_ceiling"]["validation_auc_ceiling_layers"])
    selected = _get(pilot, "selected_layers", "by_val_transfer_auc", "layer")
    settings = []
    ambient = pilot.get("B20_identity_map")
    for k in (64, 576):
        block = pilot["B20_k%d" % k]
        rot = block["rotation_only"]
        scaled = block["rotation_plus_scale"]
        setting = {
            "k": k,
            "fitted": {"auroc": rot["auc"], "accuracy_carried": rot["acc_carried"]},
            "rotation_only": {"auroc": rot["auc"], "accuracy_carried": rot["acc_carried"]},
            "rotation_plus_scale": {"auroc": scaled["auc"], "accuracy_carried": scaled["acc_carried"]},
            "scale_s": block["global_scale_s"],
            "scale_changes_decisions": rot["acc_carried"] != scaled["acc_carried"],
            "no_rotation_principal": {
                "auroc": block["no_rotation"]["auc"],
                "accuracy_carried": block["no_rotation"]["acc_carried"],
            },
            "random_rotations": {
                "n": int(pilot.get("n_controls") or len(block["random_rotation_aucs"])),
                "auroc_median": block["random_rotation_auc_median_p95"][0],
                "auroc_p95": block["random_rotation_auc_median_p95"][1],
                "fitted_percentile": block["random_rotation_fitted_percentile"],
                "scores": block["random_rotation_aucs"],
            },
            "shuffled_pair_rotations": {
                "n": int(pilot.get("n_controls") or len(block["shuffled_pair_rotation_aucs"])),
                "auroc_median": block["shuffled_pair_rotation_auc_median_p95"][0],
                "auroc_p95": block["shuffled_pair_rotation_auc_median_p95"][1],
                "fitted_percentile": block["shuffled_pair_rotation_fitted_percentile"],
                "scores": block["shuffled_pair_rotation_aucs"],
            },
        }
        if k == 576 and ambient:
            setting["ambient_identity"] = {
                "auroc": ambient["auc"],
                "accuracy_carried": ambient["acc_carried"],
            }
        settings.append(setting)
    cka_range = [sweep[b]["linear_cka"] for b in range(11, 21) if b in sweep]
    transfer_range = [sweep[b]["test_auc"] for b in range(11, 21) if b in sweep]
    return {
        "schema": SCHEMA,
        "title": "Rotated-lens controls card",
        "proposal": "P90",
        "model": pilot["model"],
        "within_model": True,
        "source_layer": pilot["source_layer"],
        "target_layer": 20,
        "n_neutral": pilot.get("n_neutral"),
        "n_train": pilot.get("n_train"),
        "n_val": pilot.get("n_val"),
        "n_test": pilot["n_test"],
        "n_controls": int(pilot.get("n_controls") or 50),
        "source_probe_test": {
            "auroc": pilot["source_probe_test"]["auc"],
            "accuracy": pilot["source_probe_test"]["acc"],
        },
        "intercept": intercept,
        "layer_selection": {
            "method": "heldout_transfer_auroc",
            "selected_layer": selected,
            "validation_ceiling": bool(ceiling_layers),
            "validation_ceiling_layers": ceiling_layers,
            "also_selected_by": {
                "mknn": _get(pilot, "selected_layers", "by_mknn", "layer"),
                "linear_cka": _get(pilot, "selected_layers", "by_linear_cka", "layer"),
            },
            "linear_cka_layers_11_20": cka_range,
            "transported_auroc_layers_11_20": transfer_range,
        },
        "settings": settings,
        "cross_model": False,
        "chain_check": None,
        "pilot": {
            "script": "tool05_p90_scale_controls_layer_pilot_20261126.py",
            "runtime_s": pilot.get("runtime_s"),
            "notes": (
                "Tiny single-model box pilot on SmolLM2-135M-Instruct. Our numbers. "
                "Not a reproduction of Plato's Key."
            ),
        },
    }


def firmness_from_pilot(pilot, scope="companion_check"):
    """Map the 2026-12-04 tool-05 P168 pilot JSON into a layer_choice_firmness block.

    The pilot is a cross-model swap check (SmolLM2-135M-Instruct -> SmolLM2-360M-Instruct), so by
    default its scope is 'companion_check'. The block's layer claim is derived, never copied:
    a layer is named only when the recomputed plausible set is narrow and stable.
    """
    if not isinstance(pilot, dict) or "splits" not in pilot or "grid_layers" not in pilot:
        raise CardError("not a tool-05 P168 pilot JSON")
    splits = []
    for seed in sorted(pilot["splits"], key=lambda k: int(k)):
        rec = pilot["splits"][seed]
        splits.append(
            {
                "seed": int(seed),
                "n_val": rec["n_val"],
                "n_test": rec["n_test"],
                "val": rec["val"],
                "test": rec["test"],
                "val_se": rec["val_se"],
                "pick": rec["pick"],
                "plausible_set": rec["plausible_set"],
                "test_range_plausible": rec["test_range_plausible"],
                "bootstrap": {
                    "n_resamples": sum(rec["bootstrap_pick_freq"].values()),
                    "pick_freq": rec["bootstrap_pick_freq"],
                },
                "test_pick": rec["test_pick"],
                "test_se_pick": rec["test_se_pick"],
                "mean_key_at_pick": rec["mean_key_test_at_pick"],
                "test_best_cell": rec["test_best"],
                "test_best_rate": rec["test_best_rate"],
                "linear_cka_pick": rec["cka_pick"],
                "test_at_linear_cka_pick": rec["test_cka_pick"],
            }
        )
    probe = {"splits": splits, "layer_claim": {"claim": NOT_IDENTIFIED}}
    issues, notes = [], []
    reports = [evaluate_split(sp, i, issues) for i, sp in enumerate(splits)]
    reports = [r for r in reports if r]
    firm = (
        scope == "this_result"
        and reports
        and all(r["narrow"] and r["stable_bootstrap"] for r in reports)
        and len({r["pick"] for r in reports}) == 1
    )
    if firm:
        probe["layer_claim"] = {"claim": "identified", "layer": reports[0]["pick"]}
    else:
        probe["layer_claim"]["wording"] = (
            "layer not identified: the plausible set holds %s of %s grid cells in the three splits, and "
            "the validation picks are %s"
            % (
                "/".join(str(r["n_tied"]) for r in reports),
                "/".join(str(r["n_cells"]) for r in reports),
                "/".join(r["pick"] for r in reports),
            )
        )
    return {
        "scope": scope,
        "setup": (
            "Cross-model swap check, not the rotated lens's unreleased source: SmolLM2-135M-Instruct donor "
            "to SmolLM2-360M-Instruct recipient, 158 countries, 14 fit templates, 4 test relations, "
            "self-consistent scoring; 3 subject splits (seeds %s); a %dx%d grid of donor and recipient layers %s; "
            "every cell scored on validation and test."
            % (
                "/".join(str(sp["seed"]) for sp in splits),
                len(pilot["grid_layers"]),
                len(pilot["grid_layers"]),
                "/".join(str(x) for x in pilot["grid_layers"]),
            )
        ),
        "criterion": "swap success (the share of test swaps that move the recipient to the donor's answer)",
        "grid_layers": pilot["grid_layers"],
        "splits": splits,
        "layer_claim": probe["layer_claim"],
        "key_card_v0_fields": {
            "plausible_set": "splits[].plausible_set",
            "pick_frequency": "splits[].bootstrap.pick_freq",
            "split_agreement": "layer_choice.split_agreement",
            "control": "splits[].mean_key_at_pick",
        },
    }


REQUIRED_HTML_PHRASES = (
    "controls card",
    "random",
    "shuffled",
    "percentile",
    "held-out",
    "not by",  # "not by CKA" / "not by a geometric similarity score"
    "scale",
    "intercept",
    "plausible set",
    "resample",
    "mean-key",
)


def check_html(html, card=None):
    issues = []
    text = re.sub(r"<[^>]+>", " ", html)
    text_l = text.lower()
    if 'id="rotated-lens-controls"' not in html and "id='rotated-lens-controls'" not in html:
        issues.append("HTML is missing id=\"rotated-lens-controls\"")
    for phrase in REQUIRED_HTML_PHRASES:
        if phrase not in text_l:
            issues.append("HTML is missing the phrase %r" % phrase)
    if "cka" not in text_l:
        issues.append("HTML does not mention CKA (required: layers were not chosen by CKA)")
    if card:
        if card.get("intercept") is not None and ("0.003" not in text and "-0.0028" not in text and "\u22120.003" not in text and "-0.003" not in text):
            # allow a rounded intercept
            issues.append("HTML does not state the carried intercept")
        for setting in card.get("settings") or []:
            k = setting.get("k")
            fitted = (setting.get("fitted") or {}).get("auroc")
            if fitted is not None and ("%.3f" % fitted) not in text and ("%.3g" % fitted) not in text:
                issues.append("HTML is missing fitted AUROC %.3f for k=%s" % (fitted, k))
            rnd = setting.get("random_rotations") or {}
            if rnd.get("fitted_percentile") is not None:
                pct = rnd["fitted_percentile"]
                # 98.0 may appear as 98th
                token = str(int(pct)) if float(pct) == int(pct) else str(pct)
                if token not in text:
                    issues.append("HTML is missing the random-rotation percentile %s for k=%s" % (token, k))
        selection = card.get("layer_selection") or {}
        if selection.get("validation_ceiling") and "ceiling" not in text_l:
            issues.append("HTML does not flag CEILING, but the card's validation transfer saturated")
    firm = (card or {}).get("layer_choice_firmness")
    if card is not None:
        if not isinstance(firm, dict):
            issues.append("HTML cannot be checked for P168: the card has no layer_choice_firmness block")
        else:
            claim = str((firm.get("layer_claim") or {}).get("claim") or "")
            if claim.lower() == NOT_IDENTIFIED and NOT_IDENTIFIED not in text_l:
                issues.append("HTML does not say %r, but the card's claim is that" % NOT_IDENTIFIED)
            for split in firm.get("splits") or []:
                pick = split.get("pick")
                if pick is not None and str(pick) not in text:
                    issues.append("HTML is missing the validation pick %s for split %s" % (pick, split.get("seed")))
                tied = len(split.get("plausible_set") or [])
                if tied and not re.search(r"\b%d of %d\b" % (tied, len(split.get("val") or {})), text):
                    issues.append(
                        "HTML does not print the plausible-set size (%d of %d cells) for split %s"
                        % (tied, len(split.get("val") or {}), split.get("seed"))
                    )
                freq = (split.get("bootstrap") or {}).get("pick_freq") or {}
                n_boot = (split.get("bootstrap") or {}).get("n_resamples")
                if freq and n_boot:
                    modal = max(freq.values()) / float(n_boot)
                    if ("%.0f%%" % (100 * modal)) not in text and ("%.1f%%" % (100 * modal)) not in text:
                        issues.append("HTML is missing the bootstrap modal share (%.1f%%) for split %s" % (100 * modal, split.get("seed")))
    # tag balance on the snippet if we can find it
    start = html.find('id="rotated-lens-controls"')
    if start < 0:
        start = html.find("id='rotated-lens-controls'")
    if start >= 0:
        # balance on the whole page instead, later; here just the file-level check is in the site test
        pass
    return issues


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(doc):
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    p.add_argument("path", nargs="?", help="a v1 controls card JSON, or a pilot JSON with --from-pilot")
    p.add_argument("--from-pilot", action="store_true", help="read a P90 box-pilot JSON and emit a v1 card")
    p.add_argument("-o", "--output", help="write the card JSON here (with --from-pilot)")
    p.add_argument("--with-firmness", metavar="P168_PILOT", help="with --from-pilot: also add the layer_choice_firmness block built from a P168 pilot JSON")
    p.add_argument("--firmness-from-pilot", action="store_true", help="read a P168 box-pilot JSON and emit a layer_choice_firmness block")
    p.add_argument("--check-html", metavar="HTML", help="check a published page for the required card copy")
    p.add_argument("--card", help="v1 card JSON to check the HTML against")
    args = p.parse_args(argv)

    if args.firmness_from_pilot:
        if not args.path:
            print("rotated_lens_card: --firmness-from-pilot needs a pilot JSON path", file=sys.stderr)
            return 1
        try:
            block = firmness_from_pilot(_load_json(args.path))
        except KeyError as e:
            print("rotated_lens_card: pilot JSON lacks the field %s; --firmness-from-pilot needs the P168 pilot format" % e, file=sys.stderr)
            return 1
        except (OSError, ValueError, CardError) as e:
            print("rotated_lens_card: %s" % e, file=sys.stderr)
            return 1
        text = _dump(block)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(text)
        else:
            sys.stdout.write(text)
        return 0

    if args.from_pilot:
        if not args.path:
            print("rotated_lens_card: --from-pilot needs a pilot JSON path", file=sys.stderr)
            return 1
        try:
            card = cards_from_pilot(_load_json(args.path))
            if args.with_firmness:
                card["layer_choice_firmness"] = firmness_from_pilot(_load_json(args.with_firmness))
                card["proposal"] = "P90 + P168"
        except KeyError as e:
            print("rotated_lens_card: pilot JSON lacks the field %s; --from-pilot needs the P90 pilot format "
                  "with the no-rotation arm, percentiles and control scores" % e, file=sys.stderr)
            return 1
        except (OSError, ValueError, CardError) as e:
            print("rotated_lens_card: %s" % e, file=sys.stderr)
            return 1
        report = evaluate_card(card)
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
                print("rotated_lens_card: %s" % issue, file=sys.stderr)
            return 1
        return 0

    html_issues = []
    card = None
    report = None
    if args.path:
        try:
            card = _load_json(args.path)
        except (OSError, ValueError) as e:
            print("rotated_lens_card: %s" % e, file=sys.stderr)
            return 1
        report = evaluate_card(card)
        print(json.dumps({k: report[k] for k in ("complete", "issues", "notes", "layer_method_ok", "validation_ceiling", "cross_model", "chain_ok", "settings", "layer_choice")}, indent=2))
        if not report["complete"]:
            for issue in report["issues"]:
                print("rotated_lens_card: %s" % issue, file=sys.stderr)
    if args.check_html:
        if args.card and card is None:
            card = _load_json(args.card)
        html = open(args.check_html, encoding="utf-8").read()
        html_issues = check_html(html, card)
        for issue in html_issues:
            print("rotated_lens_card: %s" % issue, file=sys.stderr)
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
