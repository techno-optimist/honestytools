#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""whitening_port_drill — P125 synthetic floor-vs-question drill for the whitening port.

Declared before running (2026-11-30, P125 ship). This drill reuses the design of
the 19:00 MST discovery pilot (tool12_p125_floor_vs_question_pilot_20261130.py)
and adds only a size bar. No other parameter was changed or selected after the
discovery numbers were known.

Question tested: tool-12's question is 'Does covariance conditioning change a
transport comparison?', but a matched-rotation floor (whitened map vs the same
whitened pipeline with a random rotation) only answers 'is the fitted pairing
real?'. This drill shows how often that floor check passes in worlds where
whitening is known to help, known not to help, or neither, and compares that
with the two comparisons that bear on the tool's question: whitened vs plain
(rotation + one global scale) and whitened vs a same-spectrum, random-direction
'whitening' (eigenvalues kept, eigenvectors random; after Acharya, Rimal and
Dhakal, arXiv:2605.01609).

Declared design (no tuning, run once):
  d = 32, n_fit = 200, n_test = 400, 60 seeds per world, seed base 1251.
  A ~ N(0, Sigma_A), eigenvalues k^-1.5 (k=1..d), random eigenvectors.
  Worlds (row form, B = f(A) + noise, noise sd 0.3 * sqrt(mean eigenvalue of
  the clean B)):
    'rotation'   : B = A Q
                   (plain Procrustes is the true family; any whitened-vs-plain
                   gain is noise shrinkage from recolouring, not a covariance
                   difference between the models)
    'covariance' : B = A Sigma_A^-1/2 Q Sigma_B^1/2
                   (whitened rotation is the true family; Sigma_B eigenvalues
                   k^-0.5 with its own random eigenvectors)
    'general'    : B = A M, M iid N(0, 1/d)
                   (neither family is exact)
  Shrinkage: Sigma_s = 0.9 Sigma + 0.1 (tr Sigma / d) I, fixed (declared, not
  selected).
  Arms, all fit B->A on fit items, scored on test items:
    plain      : centred orthogonal Procrustes + one global scale
    whitened   : whiten both sides (own shrunk covariance), Procrustes,
                 recolour with Sigma_A^1/2
    samespec   : as whitened, but each side's whitener uses its own
                 eigenvalues with random orthonormal eigenvectors (fresh draw
                 per side)
    floor      : whitened pipeline with the Procrustes rotation replaced by a
                 random rotation
  Probe: least squares (with intercept) on A fit items, labels
  y = 1[A c + 0.5 sd noise > 0], c a random unit direction scaled to the A
  score sd. Read-outs per arm: held-out map R2 in A and carried-probe AUROC on
  mapped B test items.

Size bar (declared before this run, before any seed was scored):
  metric = carried-AUROC
  minimum = 0.05
  A seed counts as better on a comparison only if (whitened AUROC minus the
  other arm's AUROC) >= 0.05, worse only if that difference is <= -0.05,
  otherwise no different. A world is called 'better' / 'worse' / 'no different'
  by the same rule on the mean gain. 0.05 is a conventional twentieth of the
  AUROC scale. The verdict 'covariance conditioning changed the comparison'
  or 'the models differ by more than a rotation' is issued only if the
  whitened map beats the plain map against this margin. The matched-rotation
  floor is a pairing check and is never used for that verdict.

  Significance-only tallies (per-item paired squared-error z, Holm across the
  60 seeds of a world at 0.05) are also printed, so the drill can show that
  the floor check, and a significance-only whitened-vs-plain tally, can pass
  in every world, including the rotation-only world.

P176 addition (declared 2026-12-15 before the label-paired arm was run; the
P125 design, seeds and size bar above are unchanged and every P125 figure must
reproduce exactly):
  Label-paired map control. Fit the same map (whitened, and plain) on the fit
  items with the B-side rows re-paired at random within each probe-label class
  (a permutation of the fit rows inside y = 0 and inside y = 1; its own random
  stream, seed + 20,000,000, so no other arm's draws move). It has no item
  pairing beyond the label, so a carried AUROC it also reaches is class-mean
  alignment, not item-level transport. Both its held-out map R2 and carried
  AUROC are printed beside the matched map.
  Transport size bar (declared before this arm was run): the same 0.05
  carried-AUROC bar. A carried AUROC is read as item-level transport only if
  (matched AUROC minus label-paired AUROC) >= 0.05 on the world mean.
  Otherwise the card reads: 'probe carries, but a map with no item pairing
  carries it as well here'.

Gaps declared up front: synthetic; one shrinkage value; one probe type;
per-item z test treats items as independent given the fitted map; Holm is per
world; no separate noise-matched plain arm (the rotation-only world is the
shrinkage control; the size bar is what stops a shrinkage-sized gain from
being counted as better).

    python3 -B whitening_port_drill.py
    python3 -B whitening_port_drill.py -o drill.json

Numpy, box CPU. Stdlib argparse/json only besides numpy.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time

import numpy as np

D, NF, NT, SEEDS, BASE, ALPHA = 32, 200, 400, 60, 1251, 0.1
MARGIN = 0.05
MARGIN_METRIC = "carried_auroc"


def rand_orth(rng, d):
    q, r = np.linalg.qr(rng.standard_normal((d, d)))
    return q * np.sign(np.diag(r))


def cov_with(rng, eig):
    U = rand_orth(rng, len(eig))
    return (U * eig) @ U.T


def msqrt(S, p):
    w, U = np.linalg.eigh(S)
    w = np.clip(w, 1e-12, None)
    return (U * w ** p) @ U.T


def shrink(S):
    d = S.shape[0]
    return (1 - ALPHA) * S + ALPHA * np.trace(S) / d * np.eye(d)


def samespec_whitener(rng, S, p):
    w = np.clip(np.linalg.eigvalsh(S), 1e-12, None)
    U = rand_orth(rng, len(w))
    return (U * w ** p) @ U.T


def procrustes(X, Y):
    u, _, vt = np.linalg.svd(X.T @ Y)
    return u @ vt


def auroc(s, y):
    order = np.argsort(s, kind="mergesort")
    r = np.empty(len(s))
    r[order] = np.arange(1, len(s) + 1)
    n1 = y.sum()
    n0 = len(y) - n1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def r2(pred, true):
    return float(1 - ((pred - true) ** 2).sum() / ((true - true.mean(0)) ** 2).sum())


def one_seed(world, seed):
    rng = np.random.default_rng(seed)
    eigA = np.arange(1, D + 1) ** -1.5
    SA = cov_with(rng, eigA)
    A = rng.multivariate_normal(np.zeros(D), SA, size=NF + NT)
    Q = rand_orth(rng, D)
    if world == "rotation":
        Bc = A @ Q
    elif world == "covariance":
        SB = cov_with(rng, np.arange(1, D + 1) ** -0.5)
        Bc = A @ msqrt(SA, -0.5) @ Q @ msqrt(SB, 0.5)
    else:
        Bc = A @ (rng.standard_normal((D, D)) / math.sqrt(D))
    nsd = 0.3 * math.sqrt(np.trace(np.cov(Bc.T)) / D)
    B = Bc + nsd * rng.standard_normal(Bc.shape)
    c = rng.standard_normal(D)
    c /= np.linalg.norm(c)
    sc = A @ c
    y = (sc + 0.5 * sc.std() * rng.standard_normal(len(sc)) > 0).astype(int)
    Af, At, Bf, Bt, yf, yt = A[:NF], A[NF:], B[:NF], B[NF:], y[:NF], y[NF:]
    ma, mb = Af.mean(0), Bf.mean(0)
    Af0, Bf0, Bt0 = Af - ma, Bf - mb, Bt - mb
    X1 = np.c_[np.ones(NF), Af]
    beta = np.linalg.lstsq(X1, yf, rcond=None)[0]

    def probe(Z):
        return beta[0] + Z @ beta[1:]

    out = {}
    R = procrustes(Bf0, Af0)
    s = np.trace((Bf0 @ R).T @ Af0) / np.trace(Bf0.T @ Bf0)
    preds = {"plain": s * Bt0 @ R + ma}
    SAf, SBf = shrink(np.cov(Af0.T)), shrink(np.cov(Bf0.T))

    def whiten_pipe(WA, WB, CA, rot=None):
        a, b = Af0 @ WA, Bf0 @ WB
        Rw = procrustes(b, a) if rot is None else rot
        return Bt0 @ WB @ Rw @ CA + ma

    preds["whitened"] = whiten_pipe(msqrt(SAf, -0.5), msqrt(SBf, -0.5), msqrt(SAf, 0.5))
    rs = np.random.default_rng(seed + 10_000_000)
    WA_r = samespec_whitener(rs, SAf, -0.5)
    WB_r = samespec_whitener(rs, SBf, -0.5)
    preds["samespec"] = whiten_pipe(WA_r, WB_r, np.linalg.inv(WA_r))
    preds["floor"] = whiten_pipe(
        msqrt(SAf, -0.5), msqrt(SBf, -0.5), msqrt(SAf, 0.5), rot=rand_orth(rs, D)
    )
    # P176: label-paired map. B fit rows re-paired at random within each probe
    # label class; own stream so no existing draw moves. Whitening covariances
    # are permutation-invariant, so only the pairing changes.
    perm = label_paired_perm(np.random.default_rng(seed + 20_000_000), yf)
    Bp0 = Bf0[perm]
    a_w = Af0 @ msqrt(SAf, -0.5)
    b_w = Bp0 @ msqrt(SBf, -0.5)
    preds["label_paired"] = (
        Bt0 @ msqrt(SBf, -0.5) @ procrustes(b_w, a_w) @ msqrt(SAf, 0.5) + ma
    )
    Rp = procrustes(Bp0, Af0)
    sp = np.trace((Bp0 @ Rp).T @ Af0) / np.trace(Bp0.T @ Bp0)
    preds["label_paired_plain"] = sp * Bt0 @ Rp + ma
    err = {}
    for k, P in preds.items():
        out[k] = {"r2": r2(P, At), "auroc": auroc(probe(P), yt)}
        err[k] = ((P - At) ** 2).sum(1)
    out["native_A_auroc"] = auroc(probe(At), yt)

    def z(a, b):
        dlt = err[b] - err[a]
        return float(dlt.mean() / (dlt.std(ddof=1) / math.sqrt(len(dlt))))

    out["z"] = {
        "whitened_vs_floor": z("whitened", "floor"),
        "whitened_vs_plain": z("whitened", "plain"),
        "whitened_vs_samespec": z("whitened", "samespec"),
    }
    out["auroc_gain"] = {
        "whitened_vs_floor": out["whitened"]["auroc"] - out["floor"]["auroc"],
        "whitened_vs_plain": out["whitened"]["auroc"] - out["plain"]["auroc"],
        "whitened_vs_samespec": out["whitened"]["auroc"] - out["samespec"]["auroc"],
        "whitened_vs_label_paired": out["whitened"]["auroc"] - out["label_paired"]["auroc"],
        "plain_vs_label_paired": out["plain"]["auroc"] - out["label_paired_plain"]["auroc"],
    }
    return out


def label_paired_perm(rng, y):
    """Row permutation that shuffles within each label class (P176)."""
    perm = np.arange(len(y))
    for v in np.unique(y):
        idx = np.flatnonzero(y == v)
        perm[idx] = rng.permutation(idx)
    return perm


NOT_TRANSPORT_READING = (
    "probe carries, but a map with no item pairing carries it as well here"
)


def transport_reading(gain, margin=MARGIN):
    """P176: a carried AUROC is read as item-level transport only if the
    matched map beats the label-paired map by the declared margin."""
    if gain >= margin:
        return {"read_as_transport": True, "reading": "item-level transport"}
    return {"read_as_transport": False, "reading": NOT_TRANSPORT_READING}


def p_two(zv):
    return math.erfc(abs(zv) / math.sqrt(2))


def holm_tally(zs):
    ps = [p_two(v) for v in zs]
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    sig = [False] * m
    for rank, i in enumerate(order):
        if ps[i] <= 0.05 / (m - rank):
            sig[i] = True
        else:
            break
    better = sum(1 for i in range(m) if sig[i] and zs[i] > 0)
    worse = sum(1 for i in range(m) if sig[i] and zs[i] < 0)
    return {"better": better, "no_different": m - better - worse, "worse": worse}


def margin_tally(gains, margin=MARGIN):
    better = sum(1 for g in gains if g >= margin)
    worse = sum(1 for g in gains if g <= -margin)
    return {"better": better, "no_different": len(gains) - better - worse, "worse": worse}


def verdict_from_gain(gain, margin=MARGIN):
    if gain >= margin:
        return "better"
    if gain <= -margin:
        return "worse"
    return "no different"


def run_drill():
    t0 = time.time()
    res = {
        "declared": (
            "tool-12 Whitening port, P125 shipped drill (seed base 1251). "
            "Design and size bar declared before running. "
            "Margin: 0.05 carried-AUROC."
        ),
        "proposal": "P125+P176",
        "tool": "tool-12",
        "design": {
            "d": D,
            "n_fit": NF,
            "n_test": NT,
            "seeds": SEEDS,
            "seed_base": BASE,
            "shrinkage_alpha": ALPHA,
            "noise_sd_factor": 0.3,
        },
        "margin": {
            "metric": MARGIN_METRIC,
            "minimum": MARGIN,
            "declared_before_outcomes": True,
            "rule": (
                "A seed is better only if (whitened carried-AUROC minus the other "
                "arm) >= 0.05, worse only if that difference is <= -0.05, otherwise "
                "no different. A world uses the same rule on the mean gain. The "
                "verdict that covariance conditioning changed the comparison, or "
                "that the models differ by more than a rotation, is issued only if "
                "the whitened map beats the plain map against this margin."
            ),
        },
        "transport_margin": {
            "metric": "carried_auroc_matched_minus_label_paired",
            "minimum": MARGIN,
            "declared_before_outcomes": True,
            "rule": (
                "A carried AUROC is read as item-level transport only if the "
                "matched map's carried AUROC minus the label-paired map's is "
                ">= 0.05 (world mean). Otherwise: " + NOT_TRANSPORT_READING + "."
            ),
        },
        "worlds": {},
        "controls": {
            "floor": {
                "id": "pairing_check",
                "label": "pairing check",
                "tests": "is the fitted pairing real?",
                "not_evidence_of": "covariance conditioning changed the comparison",
            },
            "plain": {
                "id": "plain_map",
                "label": "whitened vs plain",
                "tests": "did covariance conditioning change the comparison?",
            },
            "label_paired": {
                "id": "label_paired_map",
                "label": "label-paired map",
                "tests": "does a map with no item pairing carry the probe as well?",
            },
            "samespec": {
                "id": "same_spectrum",
                "label": "same-spectrum, random-direction control",
                "tests": "is a whitening-shaped gain just spectral regularization?",
            },
        },
    }
    lines = []
    for wi, world in enumerate(["rotation", "covariance", "general"]):
        runs = [one_seed(world, BASE * 1000 + wi * 100 + s) for s in range(SEEDS)]
        summ = {}
        for arm in ["plain", "whitened", "samespec", "floor", "label_paired", "label_paired_plain"]:
            summ[arm] = {
                m: round(float(np.mean([r[arm][m] for r in runs])), 3)
                for m in ["r2", "auroc"]
            }
        summ["native_A_auroc"] = round(float(np.mean([r["native_A_auroc"] for r in runs])), 3)
        summ["tally_significance_only"] = {
            k: holm_tally([r["z"][k] for r in runs]) for k in runs[0]["z"]
        }
        summ["tally_with_margin"] = {
            k: margin_tally([r["auroc_gain"][k] for r in runs]) for k in runs[0]["auroc_gain"]
        }
        gains = {
            k: round(float(np.mean([r["auroc_gain"][k] for r in runs])), 4)
            for k in runs[0]["auroc_gain"]
        }
        summ["mean_auroc_gain"] = gains
        summ["mean_auroc_gain_whitened_minus_plain"] = gains["whitened_vs_plain"]
        summ["verdict_whitened_vs_plain"] = verdict_from_gain(gains["whitened_vs_plain"])
        summ["verdict_more_than_a_rotation"] = (
            summ["verdict_whitened_vs_plain"] == "better"
        )
        summ["item_level_transport"] = {}
        for map_name, key in (("whitened", "whitened_vs_label_paired"), ("plain", "plain_vs_label_paired")):
            g = gains[key]
            summ["item_level_transport"][map_name] = {
                "mean_auroc_gain_over_label_paired": g,
                "verdict_vs_label_paired": verdict_from_gain(g),
                **transport_reading(g),
            }
        if world == "rotation":
            summ["role"] = (
                "plain map is the true family; any whitened-vs-plain gain is "
                "noise shrinkage from recolouring"
            )
        elif world == "covariance":
            summ["role"] = "whitened rotation is the true family"
        else:
            summ["role"] = "neither family is exact"
        res["worlds"][world] = summ
        lines.append(f"[{world}] native-A AUROC {summ['native_A_auroc']}")
        for arm in ["plain", "whitened", "samespec", "floor", "label_paired", "label_paired_plain"]:
            lines.append(
                f"  {arm:9s} map R2 {summ[arm]['r2']:7.3f}  "
                f"carried AUROC {summ[arm]['auroc']:.3f}"
            )
        for k, t in summ["tally_significance_only"].items():
            lines.append(
                f"  {k:22s} significance-only better/no-diff/worse "
                f"(Holm, {SEEDS} seeds): {t['better']}/{t['no_different']}/{t['worse']}"
            )
        for k, t in summ["tally_with_margin"].items():
            lines.append(
                f"  {k:22s} size bar {MARGIN} AUROC better/no-diff/worse: "
                f"{t['better']}/{t['no_different']}/{t['worse']}"
            )
        for map_name, t in summ["item_level_transport"].items():
            lines.append(
                f"  matched {map_name} minus label-paired {map_name} carried AUROC: "
                f"{t['mean_auroc_gain_over_label_paired']:+.4f} "
                f"-> {t['verdict_vs_label_paired']}; reads as: {t['reading']}"
            )
        lines.append(
            f"  mean carried-AUROC gain whitened - plain: "
            f"{summ['mean_auroc_gain_whitened_minus_plain']:+.4f} "
            f"-> {summ['verdict_whitened_vs_plain']}"
        )
    res["runtime_s"] = round(time.time() - t0, 1)
    lines.append(f"runtime {res['runtime_s']} s (box CPU)")
    return res, "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    p.add_argument("-o", "--output", help="write the drill JSON here")
    args = p.parse_args(argv)
    res, text = run_drill()
    print(text)
    payload = json.dumps(res, indent=1) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
