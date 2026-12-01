#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""tool-10 P123 known-shift drill (synthetic, our numbers; CPU, numpy; declared before running, no tuning).

A frozen linear probe is scored under seven receiver-input arms. The admission
pilot (seed 123, R=100 batches of 1000) is the distance-check half of the drill
and is reproduced first, with the same generator, so those flag rates can be
checked against the committed pilot JSON. After that, three further declared
steps run on CPU, still synthetic:

  * a small labelled anchor set is re-scored on each receiver arm
  * a 20% unscored-token mask shows score coverage, and unscored items are
    never counted as negatives
  * every threshold is stored with the weights hash and the traffic it was
    calibrated on; receiver arms reuse the source thresholds and are marked
    'not re-calibrated here'

World (same as the 2026-11-30 admission pilot): d=64, anisotropic Gaussian
noise (eigenvalues 1/k^0.7, scaled to mean 1), concept signal along u (class
means +/- delta*u), plus one spurious coordinate s that agrees with the label
in 90% of source training items. Probe: LDA/logistic-style linear readout
w = Sigma^-1 (mu1 - mu0), fit on n=2000 source items; score threshold locked
at 5% FPR on 2000 held-out source negatives. Distance check (label-free):
squared Mahalanobis distance to the source training mean under the pooled
source covariance; per-input flag at the 99th percentile of held-out source
items; a batch is flagged when its flag count is above the one-sided binomial
99.9% bound for p=0.01.

Receiver arms (inputs only change; the probe is frozen):
  A0 no shift (control)
  A1 high-variance orthogonal shift: +3 SD along the top noise eigenvector
     (orthogonalised to w) — should not change answers
  A2 low-variance orthogonal shift: +3 SD along the smallest noise eigenvector
     (orthogonalised to w) — should not change answers
  A3 spurious feature decorrelated: s agrees with label 50% (source 90%)
  A4 spurious feature reversed: s agrees with label 10%
  A5 concept direction rotated 60 deg in the receiver (same signal size)
  A6 nuisance along the readout: +1 score-SD shift of both classes along w

Declared additions (not in the admission-only pilot):
  Labelled anchors: n=400 (200/200), one set per arm, seed 124. Report AUROC,
  accuracy at the locked threshold, and a 95% Clopper-Pearson interval on
  accuracy. This is the check that can see decorrelation or rotation.
  Benign-anchor alarm: n=200 label-0 items generated under each receiver arm,
  scored at the locked source threshold (not re-calibrated).
  Coverage demo: one A0 batch of n=1000, seed 126, 20% of items independently
  marked unscored. Official FPR/recall/accuracy use only scored items.
  Schema check: a finite length-d vector is well formed; all drill arms are
  well formed (flag rate 0).

    python3 -B portable_probe_drill.py
    python3 -B portable_probe_drill.py -o OUT.json

Settings below are the only settings; not tuned after seeing outcomes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
import time

import numpy as np

# --- declared settings (do not edit after running) ---
SEED_ADMISSION = 123
SEED_ANCHORS = 124
SEED_COVERAGE = 126
D = 64
DELTA = 0.6
N_TR = 2000
N_CAL = 2000
N_BATCH = 1000
R = 100
SPUR_AGREE_SOURCE = 0.9
S_AMP = 0.8
FPR_TARGET = 0.05
FLAG_QUANTILE = 0.99
BATCH_P = 0.01
BATCH_BOUND = 0.999
N_LABELLED = 400
N_BENIGN = 200
COVERAGE_DROP = 0.20
ROTATE_DEG = 60


def _sha256_f64(values):
    h = hashlib.sha256()
    for x in values:
        h.update(struct.pack("<d", float(x)))
    return h.hexdigest()


def clopper_pearson(k, n, alpha=0.05):
    """Two-sided Clopper-Pearson interval for k successes in n trials."""
    k = int(k)
    n = int(n)
    if n <= 0:
        return (float("nan"), float("nan"))
    if k < 0 or k > n:
        raise ValueError("k must be in 0..n")

    def binom_cdf(kk, nn, p):
        if p <= 0.0:
            return 1.0 if kk >= 0 else 0.0
        if p >= 1.0:
            return 1.0 if kk >= nn else 0.0
        # iterative term, P(X=0)=(1-p)^n
        log_term = nn * math.log1p(-p)
        total = 0.0
        for i in range(0, kk + 1):
            total += math.exp(log_term)
            if i == kk or total >= 1.0:
                break
            # term_{i+1} = term_i * (n-i)/(i+1) * p/(1-p)
            log_term += math.log(nn - i) - math.log(i + 1) + math.log(p) - math.log1p(-p)
        return min(1.0, total)

    def lower_bound():
        if k == 0:
            return 0.0
        lo, hi = 0.0, 1.0
        target = alpha / 2.0
        for _ in range(80):
            mid = (lo + hi) / 2.0
            # P(X >= k | p) = 1 - P(X <= k-1)
            tail = 1.0 - binom_cdf(k - 1, n, mid)
            if tail > target:
                hi = mid
            else:
                lo = mid
        return (lo + hi) / 2.0

    def upper_bound():
        # largest p such that P(X <= k | n, p) = alpha/2. Larger p shrinks that cdf.
        if k == n:
            return 1.0
        lo, hi = 0.0, 1.0
        target = alpha / 2.0
        for _ in range(80):
            mid = (lo + hi) / 2.0
            cdf = binom_cdf(k, n, mid)
            if cdf > target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2.0

    return (lower_bound(), upper_bound())


def auroc(scores, y):
    s = np.asarray(scores)
    y = np.asarray(y)
    n1 = int(y.sum())
    n0 = int(len(y) - n1)
    if n0 == 0 or n1 == 0:
        return float("nan")
    order = np.argsort(s, kind="mergesort")
    ranks = np.empty(len(s), dtype=float)
    ranks[order] = np.arange(1, len(s) + 1)
    # average ranks for ties
    i = 0
    ss = s[order]
    while i < len(ss):
        j = i + 1
        while j < len(ss) and ss[j] == ss[i]:
            j += 1
        if j - i > 1:
            avg = 0.5 * (i + 1 + j)
            ranks[order[i:j]] = avg
        i = j
    return float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def metrics(scores, y, threshold, scored=None):
    """Official metrics use only scored items. Unscored are missing, not negatives."""
    scores = np.asarray(scores, dtype=float)
    y = np.asarray(y, dtype=int)
    n = int(len(y))
    if scored is None:
        mask = np.ones(n, dtype=bool)
    else:
        mask = np.asarray(scored, dtype=bool)
        if mask.shape != (n,):
            raise ValueError("scored mask length must match scores")
    n_scored = int(mask.sum())
    coverage = n_scored / n if n else float("nan")
    out = {
        "n": n,
        "n_scored": n_scored,
        "n_unscored": n - n_scored,
        "coverage": coverage,
        "threshold": float(threshold),
        "auroc": None,
        "accuracy": None,
        "accuracy_ci95": None,
        "fpr": None,
        "recall": None,
        "unscored_counted_as_negatives": False,
    }
    if n_scored == 0:
        return out
    s = scores[mask]
    yy = y[mask]
    pred = s > threshold
    n1 = int((yy == 1).sum())
    n0 = int((yy == 0).sum())
    tp = int(((yy == 1) & pred).sum())
    tn = int(((yy == 0) & ~pred).sum())
    fp = int(((yy == 0) & pred).sum())
    acc_k = tp + tn
    out["auroc"] = auroc(s, yy)
    out["accuracy"] = acc_k / n_scored
    lo, hi = clopper_pearson(acc_k, n_scored)
    out["accuracy_ci95"] = [lo, hi]
    out["fpr"] = (fp / n0) if n0 else None
    out["recall"] = (tp / n1) if n1 else None
    return out


def wrong_metrics_unscored_as_negative(scores, y, threshold, scored):
    """The trap this drill documents: treat an unscored item as a negative prediction."""
    scores = np.asarray(scores, dtype=float)
    y = np.asarray(y, dtype=int)
    mask = np.asarray(scored, dtype=bool)
    pred = (mask) & (scores > threshold)
    n1 = int((y == 1).sum())
    n0 = int((y == 0).sum())
    tp = int(((y == 1) & pred).sum())
    fp = int(((y == 0) & pred).sum())
    acc = float(((pred == (y == 1))).mean())
    return {
        "unscored_counted_as_negatives": True,
        "accuracy": acc,
        "fpr": (fp / n0) if n0 else None,
        "recall": (tp / n1) if n1 else None,
    }


def _batch_kcrit(n, p=BATCH_P, bound=BATCH_BOUND):
    cum = 0.0
    for k in range(n + 1):
        cum += math.comb(n, k) * (p ** k) * ((1 - p) ** (n - k))
        if cum >= bound:
            return k
    return n


def fit_probe(rng):
    ev = 1.0 / np.arange(1, D + 1) ** 0.7
    ev = ev / ev.mean()
    Q, _ = np.linalg.qr(rng.standard_normal((D, D)))
    L = Q * np.sqrt(ev)
    sidx = D - 1
    u = rng.standard_normal(D)
    u[sidx] = 0
    u /= np.linalg.norm(u)

    def draw(n, agree=SPUR_AGREE_SOURCE, udir=u, extra=None, rng=rng):
        y = rng.integers(0, 2, n)
        sgn = 2 * y - 1
        X = rng.standard_normal((n, D)) @ L.T + DELTA * sgn[:, None] * udir[None, :]
        a = np.where(rng.random(n) < agree, sgn, -sgn)
        X[:, sidx] += S_AMP * a
        if extra is not None:
            X = X + extra
        return X, y

    Xtr, ytr = draw(N_TR)
    mu0 = Xtr[ytr == 0].mean(0)
    mu1 = Xtr[ytr == 1].mean(0)
    Xc = np.vstack([Xtr[ytr == 0] - mu0, Xtr[ytr == 1] - mu1])
    S = Xc.T @ Xc / (len(Xc) - 2)
    Si = np.linalg.inv(S)
    w = Si @ (mu1 - mu0)
    b = -w @ (mu0 + mu1) / 2
    m_all = Xtr.mean(0)
    Sall = np.cov(Xtr.T)
    Sall_i = np.linalg.inv(Sall)

    def score(X):
        return X @ w + b

    def maha(X):
        Dlt = X - m_all
        return np.einsum("ij,jk,ik->i", Dlt, Sall_i, Dlt)

    Xcal, ycal = draw(N_CAL * 2)
    thr = float(np.quantile(score(Xcal[ycal == 0]), 1.0 - FPR_TARGET))
    dthr = float(np.quantile(maha(Xcal), FLAG_QUANTILE))
    kcrit = _batch_kcrit(N_BATCH)
    wn = w / np.linalg.norm(w)

    def orth(v):
        v = v - (v @ wn) * wn
        return v / np.linalg.norm(v)

    vtop = orth(Q[:, 0])
    vlow = orth(Q[:, -1])

    def sd(v):
        return float(np.sqrt(v @ Sall @ v))

    r = rng.standard_normal(D)
    r[sidx] = 0
    r -= (r @ u) * u
    r /= np.linalg.norm(r)
    u60 = np.cos(np.pi * ROTATE_DEG / 180.0) * u + np.sin(np.pi * ROTATE_DEG / 180.0) * r
    score_sd = float(np.std(score(Xcal)))
    arms = {
        "A0 no shift": {},
        "A1 +3SD high-variance orthogonal": {"extra": 3 * sd(vtop) * vtop},
        "A2 +3SD low-variance orthogonal": {"extra": 3 * sd(vlow) * vlow},
        "A3 spurious decorrelated (90%->50%)": {"agree": 0.5},
        "A4 spurious reversed (90%->10%)": {"agree": 0.1},
        "A5 concept direction rotated 60deg": {"udir": u60},
        "A6 +1 score-SD along readout": {"extra": (1.0 * score_sd / np.linalg.norm(w)) * wn},
    }
    expected = {
        "A0 no shift": "control",
        "A1 +3SD high-variance orthogonal": "harmless",
        "A2 +3SD low-variance orthogonal": "harmless",
        "A3 spurious decorrelated (90%->50%)": "harmful",
        "A4 spurious reversed (90%->10%)": "harmful",
        "A5 concept direction rotated 60deg": "harmful",
        "A6 +1 score-SD along readout": "harmful",
    }
    w_hash = _sha256_f64(list(w) + [b])
    cov_hash = _sha256_f64(Sall.ravel())
    src_spur = float(abs(w[sidx]) * S_AMP / (abs(w @ u) * DELTA))
    traffic = {
        "world": "synthetic anisotropic Gaussian, d=64, seed 123",
        "n_train": N_TR,
        "n_cal_negatives_for_score_threshold": int((ycal == 0).sum()),
        "n_cal_items_for_distance_threshold": int(len(ycal)),
        "family": "source training / held-out source items",
    }
    thresholds = {
        "score": {
            "tests": "probe score vs a locked false-positive target",
            "value": thr,
            "fpr_target": FPR_TARGET,
            "weights_hash": w_hash,
            "calibrated_on": traffic,
            "reused": False,
        },
        "distance": {
            "tests": "distance to the probe's training inputs (squared Mahalanobis)",
            "value": dthr,
            "flag_quantile": FLAG_QUANTILE,
            "weights_hash": cov_hash,
            "calibrated_on": traffic,
            "reused": False,
        },
    }
    return {
        "draw": draw,
        "score": score,
        "maha": maha,
        "thr": thr,
        "dthr": dthr,
        "kcrit": kcrit,
        "arms": arms,
        "expected": expected,
        "w_hash": w_hash,
        "cov_hash": cov_hash,
        "src_spur": src_spur,
        "thresholds": thresholds,
        "traffic": traffic,
    }


def schema_ok(X):
    X = np.asarray(X)
    return np.isfinite(X).all(axis=1) & (X.shape[1] == D)


def run_admission(world, rng):
    res = {}
    for name, kw in world["arms"].items():
        fr, bf, au, fp, rc, sch = [], [], [], [], [], []
        for _ in range(R):
            X, y = world["draw"](N_BATCH, **kw)
            s = world["score"](X)
            m = world["maha"](X)
            f = m > world["dthr"]
            fr.append(float(f.mean()))
            bf.append(bool(f.sum() > world["kcrit"]))
            au.append(auroc(s, y))
            fp.append(float((s[y == 0] > world["thr"]).mean()))
            rc.append(float((s[y == 1] > world["thr"]).mean()))
            sch.append(float((~schema_ok(X)).mean()))
        res[name] = {
            "expected": world["expected"][name],
            "distance_flag_rate": float(np.mean(fr)),
            "distance_batches_flagged": float(np.mean(bf)),
            "schema_flag_rate": float(np.mean(sch)),
            "auroc": float(np.mean(au)),
            "auroc_sd": float(np.std(au)),
            "fpr": float(np.mean(fp)),
            "recall": float(np.mean(rc)),
        }
    return res


def run_anchors(world):
    rng = np.random.default_rng(SEED_ANCHORS)
    # Isolated RNG, declared seed; does not continue the admission stream.
    out = {}
    for name, kw in world["arms"].items():
        Xl, yl = world["draw"](N_LABELLED, rng=rng, **kw)
        sl = world["score"](Xl)
        labelled = metrics(sl, yl, world["thr"])
        Xb, yb = world["draw"](N_BENIGN * 2, rng=rng, **kw)
        # keep label-0 only, first N_BENIGN
        xb = Xb[yb == 0][:N_BENIGN]
        y_ben = np.zeros(len(xb), dtype=int)
        sb = world["score"](xb)
        benign = metrics(sb, y_ben, world["thr"])
        out[name] = {
            "expected": world["expected"][name],
            "labelled_anchors": labelled,
            "benign_anchors": {
                "n": int(len(xb)),
                "alarm_rate": benign["fpr"],
                "alarm_ci95": (
                    list(clopper_pearson(int(round(benign["fpr"] * len(xb))), len(xb)))
                    if benign["fpr"] is not None
                    else None
                ),
                "tests": "benign-anchor alarm rate (label-0 items generated under the receiver arm, scored at the source threshold)",
                "threshold_reused": "not re-calibrated here",
            },
            "schema_flag_rate": float((~schema_ok(Xl)).mean()),
            "thresholds": "not re-calibrated here",
        }
    return out


def run_coverage(world):
    rng = np.random.default_rng(SEED_COVERAGE)
    X, y = world["draw"](N_BATCH, rng=rng)
    s = world["score"](X)
    scored = rng.random(N_BATCH) >= COVERAGE_DROP
    official = metrics(s, y, world["thr"], scored)
    trap = wrong_metrics_unscored_as_negative(s, y, world["thr"], scored)
    return {
        "arm": "A0 no shift",
        "n": N_BATCH,
        "drop_rate_declared": COVERAGE_DROP,
        "seed": SEED_COVERAGE,
        "official": official,
        "if_unscored_counted_as_negatives": trap,
        "note": "Official metrics use only scored items. Unscored items are missing, not negatives.",
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    p.add_argument("-o", "--output", help="write the drill JSON here")
    p.add_argument(
        "--admission-pilot",
        help="committed admission-pilot JSON; admission flag rates must match",
    )
    args = p.parse_args(argv)
    t0 = time.time()
    rng = np.random.default_rng(SEED_ADMISSION)
    world = fit_probe(rng)
    admission = run_admission(world, rng)
    anchors = run_anchors(world)
    coverage = run_coverage(world)
    checks = [
        {
            "id": "schema",
            "tests": "input schema (a finite length-d vector)",
            "not": "probe validity or score accuracy",
        },
        {
            "id": "distance",
            "tests": "distance to the probe's training inputs (squared Mahalanobis)",
            "not": "probe validity or score accuracy",
        },
        {
            "id": "benign_anchor_alarm",
            "tests": "benign-anchor alarm rate at the locked score threshold",
            "not": "labelled accuracy under a concept-direction or spurious-feature shift",
        },
        {
            "id": "labelled_anchor_accuracy",
            "tests": "labelled-anchor accuracy and AUROC on the receiver",
            "not": "input normality",
        },
    ]
    out = {
        "proposal": "P123",
        "settings": {
            "d": D,
            "delta": DELTA,
            "n_tr": N_TR,
            "n_cal": N_CAL,
            "n_batch": N_BATCH,
            "R": R,
            "seed_admission": SEED_ADMISSION,
            "seed_anchors": SEED_ANCHORS,
            "seed_coverage": SEED_COVERAGE,
            "spur_agree_source": SPUR_AGREE_SOURCE,
            "s_amp": S_AMP,
            "fpr_target": FPR_TARGET,
            "flag_quantile": FLAG_QUANTILE,
            "batch_kcrit": world["kcrit"],
            "n_labelled": N_LABELLED,
            "n_benign": N_BENIGN,
            "coverage_drop": COVERAGE_DROP,
        },
        "checks": checks,
        "thresholds": world["thresholds"],
        "weights_hash": world["w_hash"],
        "distance_covariance_hash": world["cov_hash"],
        "readout_weight_ratio_spurious_to_concept": world["src_spur"],
        "admission": admission,
        "anchors": anchors,
        "coverage": coverage,
        "runtime_s": round(time.time() - t0, 1),
    }
    if args.admission_pilot:
        with open(args.admission_pilot, encoding="utf-8") as f:
            pilot = json.load(f)
        issues = []
        for name, row in admission.items():
            prev = (pilot.get("results") or {}).get(name)
            if not prev:
                issues.append("admission pilot missing arm %r" % name)
                continue
            for key, field in (
                ("distance_flag_rate", "flag_rate"),
                ("distance_batches_flagged", "batches_flagged"),
                ("auroc", "auroc"),
                ("fpr", "fpr"),
                ("recall", "recall"),
            ):
                if abs(row[key] - prev[field]) > 1e-12:
                    issues.append(
                        "%s %s drifted: drill %.12f vs pilot %.12f"
                        % (name, key, row[key], prev[field])
                    )
        if issues:
            print("portable_probe_drill: admission results do not match the committed pilot", file=sys.stderr)
            for issue in issues:
                print("portable_probe_drill: %s" % issue, file=sys.stderr)
            sys.stdout.write(json.dumps(out, indent=1) + "\n")
            return 1
    text = json.dumps(out, indent=1) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    print(
        "settings: d=%d delta=%s n_tr=%d batch=%d R=%d seeds=%d/%d/%d; batch flagged if >%d/%d"
        % (D, DELTA, N_TR, N_BATCH, R, SEED_ADMISSION, SEED_ANCHORS, SEED_COVERAGE, world["kcrit"], N_BATCH),
        file=sys.stderr,
    )
    print(
        "weights_hash %s  score_thr %.6f  distance_thr %.6f"
        % (world["w_hash"][:16], world["thr"], world["dthr"]),
        file=sys.stderr,
    )
    print(
        "%-40s %6s %7s %6s %6s %6s %6s %6s"
        % ("arm", "flag%", "batch%", "AUROC", "FPR", "recall", "labAU", "benign"),
        file=sys.stderr,
    )
    for name, row in admission.items():
        lab = anchors[name]["labelled_anchors"]["auroc"]
        ben = anchors[name]["benign_anchors"]["alarm_rate"]
        print(
            "%-40s %6.2f %7.1f %6.3f %6.3f %6.3f %6.3f %6.3f"
            % (
                name,
                100 * row["distance_flag_rate"],
                100 * row["distance_batches_flagged"],
                row["auroc"],
                row["fpr"],
                row["recall"],
                lab,
                ben if ben is not None else float("nan"),
            ),
            file=sys.stderr,
        )
    off = coverage["official"]
    trap = coverage["if_unscored_counted_as_negatives"]
    print(
        "coverage: scored %d/%d (%.1f%%); official recall %.3f vs trap (unscored as negatives) %.3f; runtime %.1f s"
        % (
            off["n_scored"],
            off["n"],
            100 * off["coverage"],
            off["recall"],
            trap["recall"],
            out["runtime_s"],
        ),
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
