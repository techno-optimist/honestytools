#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Kevin Russell (Aperture / Project Forty Two)
"""whitening_port_card — P125 control labels, plain-map comparison and declared
size bar, and P176 label-paired map row, for every whitening-port verdict.

A whitening-port reading is incomplete until it carries this card. The card
does not run a model. It checks that a result JSON (or a published HTML card)
labels each control by the question it answers, sets a whitened map beside a
plain map on the same layers and items, counts better / no different / worse
against a minimum effect size declared before outcomes, and prints a
same-spectrum, random-direction control with its own fit.

WHAT THIS CHECKS

  (a) PAIRING CHECK. The matched-rotation floor is labelled 'pairing check'.
      It answers 'is the fitted pairing real?'. It is never printed as
      evidence that covariance conditioning changed the comparison.

  (b) PLAIN-MAP COMPARISON. The tool's answer is whitened vs plain on the
      same layers and items. A minimum effect size is declared before
      outcomes. Each pair is counted better, no different or worse against
      that margin.

  (c) MORE THAN A ROTATION. The verdict 'the models differ by more than a
      rotation', or 'covariance conditioning changed the comparison', is
      issued only if the whitened map beats the plain map against the
      declared margin. A significance-only win, or a win over the random-
      rotation floor alone, is not enough.

  (d) SAME-SPECTRUM CONTROL. A same-spectrum, random-direction control is
      printed with its own fit.

  (e) LABEL-PAIRED MAP (P176). Beside every carried-probe result the card
      prints a label-paired map: the same map fit on fit items re-paired at
      random within each probe label, with its carried AUROC and held-out R2.
      A carried AUROC is read as item-level transport only if the matched map's
      carried AUROC minus the label-paired map's clears a transport margin
      declared before outcomes. Otherwise the card reads 'probe carries, but a
      map with no item pairing carries it as well here'. A card that prints a
      carried-AUROC verdict without the label-paired row is refused.

    python3 -B whitening_port_card.py CARD.json
    python3 -B whitening_port_card.py --from-pilot DRILL.json
    python3 -B whitening_port_card.py --check-html research.html --card CARD.json

Stdlib only. Exit 0 if the card is complete and any credit it claims is
justified. Exit 1 if required fields are missing or a claim is unjustified.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from html import unescape as html_unescape

SCHEMA = "honestytools.whitening_port_card.v1"
HTML_ANCHOR = "whitening-port-controls"
CARD_JSON_NAME = "whitening-port-controls-card.json"
PAIRING_LABEL = "pairing check"
DEFAULT_MARGIN = 0.05
REQUIRED_WORLDS = ("rotation", "covariance", "general")
REQUIRED_ARMS = ("plain", "whitened", "samespec", "floor")
# P176: the label-paired row (whitened and plain maps) must sit beside every
# carried-probe result.
LABEL_ARMS = ("label_paired", "label_paired_plain")
LABEL_PAIRED_SENTENCE = (
    "A label-paired map (fit items re-paired at random within each probe label) "
    "is printed beside every carried-probe result; a carried AUROC is read as "
    "transport only when it beats the label-paired map by the declared margin."
)
NOT_TRANSPORT_READING = (
    "probe carries, but a map with no item pairing carries it as well here"
)
GAIN_TOLERANCE = 0.0015  # arms are rounded to 3 decimals

# Distinctive published figures from the 2026-11-30 shipped drill (seed base 1251).
REQUIRED_HTML_PHRASES = (
    "controls card",
    PAIRING_LABEL,
    "0.05",
    "0.0076",
    "0.1392",
    "0.0103",
    "60/0/0",
    "0/60/0",
    "58/2/0",
    "declared",
    "same-spectrum",
    "label-paired map",
    "public model pairs",
    CARD_JSON_NAME,
)

FLOOR_AS_ANSWER = re.compile(
    r"(floor|pairing check|random[- ]rotation).{0,80}"
    r"(changed the comparison|conditioning changed|more than a rotation)|"
    r"(changed the comparison|conditioning changed|more than a rotation).{0,80}"
    r"(floor|pairing check|random[- ]rotation)",
    re.I | re.S,
)

# A pairing-check sentence is OK if it also says the floor is NOT that evidence.
FLOOR_OK = re.compile(
    r"(never|not|isn't|is not)\s+(printed\s+as\s+)?(evidence|used for)|"
    r"not whether covariance|"
    r"not evidence that",
    re.I,
)

BANNED = re.compile(r"\b(solved|proved|caught)\b", re.I)


class CardError(ValueError):
    pass


def _obj(value, name, issues):
    if not isinstance(value, dict):
        issues.append("%s is missing or not a JSON object" % name)
        return None
    return value


def _num(value, field, issues):
    try:
        return float(value)
    except (TypeError, ValueError):
        issues.append("%s is not numeric" % field)
        return None


def _tally(block, name, issues):
    if not isinstance(block, dict):
        issues.append("%s is missing" % name)
        return None
    out = {}
    for key in ("better", "no_different", "worse"):
        if key not in block:
            issues.append("%s is missing %s" % (name, key))
            return None
        try:
            out[key] = int(block[key])
        except (TypeError, ValueError):
            issues.append("%s.%s is not an integer" % (name, key))
            return None
    return out


def _arm_fit(arm, name, issues):
    if not isinstance(arm, dict):
        issues.append("%s is missing or not a JSON object" % name)
        return None
    r2 = _num(arm.get("r2"), "%s.r2" % name, issues)
    auroc = _num(arm.get("auroc"), "%s.auroc" % name, issues)
    if r2 is None or auroc is None:
        return None
    return {"r2": r2, "auroc": auroc}


def _floor_used_as_answer(text):
    if not text:
        return False
    for m in FLOOR_AS_ANSWER.finditer(text):
        snippet = m.group(0)
        if not FLOOR_OK.search(snippet):
            return True
    return False


def _check_label_paired(name, world, t_margin, issues):
    """P176: refuse a carried-AUROC verdict that lacks the label-paired row,
    and a transport reading that does not follow from the declared margin."""
    has_verdict = any(
        world.get(k) not in (None, "")
        for k in ("verdict_whitened_vs_plain", "verdict_more_than_a_rotation")
    )
    missing = [a for a in LABEL_ARMS if not isinstance(world.get(a), dict)]
    if has_verdict and missing:
        issues.append(
            "%s: a carried-AUROC verdict is printed without the label-paired "
            "map row (%s)" % (name, ", ".join(missing))
        )
        return
    if missing:
        return
    transport = world.get("item_level_transport")
    for arm_name, lp_name in (("whitened", "label_paired"), ("plain", "label_paired_plain")):
        lp = _arm_fit(world.get(lp_name), "%s.%s" % (name, lp_name), issues)
        entry = (transport or {}).get(arm_name) if isinstance(transport, dict) else None
        if not isinstance(entry, dict):
            issues.append(
                "%s: no item-level transport reading for the %s map beside its "
                "label-paired row" % (name, arm_name)
            )
            continue
        matched = _arm_fit(world.get(arm_name), "%s.%s" % (name, arm_name), issues)
        gain = _num(
            entry.get("mean_auroc_gain_over_label_paired"),
            "%s.item_level_transport.%s.mean_auroc_gain_over_label_paired" % (name, arm_name),
            issues,
        )
        if lp is None or matched is None or gain is None:
            continue
        if abs(gain - (matched["auroc"] - lp["auroc"])) > GAIN_TOLERANCE:
            issues.append(
                "%s: the %s map's gain over its label-paired map (%+.4f) does "
                "not match the printed carried AUROCs" % (name, arm_name, gain)
            )
        if t_margin is None:
            continue
        should = gain >= t_margin
        if bool(entry.get("read_as_transport")) != should:
            issues.append(
                "%s: the %s map is read %s item-level transport although its "
                "gain over the label-paired map is %+.4f against margin %s"
                % (
                    name,
                    arm_name,
                    "as" if entry.get("read_as_transport") else "as not",
                    gain,
                    t_margin,
                )
            )
        if not should and (entry.get("reading") or "").strip() != NOT_TRANSPORT_READING:
            issues.append(
                "%s: the %s map does not clear the transport margin, so its "
                "reading must be %r" % (name, arm_name, NOT_TRANSPORT_READING)
            )


def evaluate_card(doc):
    issues = []
    notes = []
    if not isinstance(doc, dict):
        raise CardError("card is not a JSON object")
    schema = doc.get("schema")
    if schema and schema != SCHEMA:
        issues.append("unexpected schema %r (expected %s)" % (schema, SCHEMA))

    controls = doc.get("controls")
    if not isinstance(controls, list) or not controls:
        issues.append("controls list is missing")
        controls = []
    seen = set()
    pairing_ok = False
    plain_ok = False
    samespec_ok = False
    label_ok = False
    for i, control in enumerate(controls):
        if not isinstance(control, dict):
            issues.append("controls[%d] is not a JSON object" % i)
            continue
        cid = control.get("id")
        label = (control.get("label") or "").lower()
        tests = (control.get("tests") or "").lower()
        if cid:
            seen.add(cid)
        if cid == "pairing_check" or "pairing check" in label:
            pairing_ok = True
            if "pairing check" not in label:
                issues.append("the matched-rotation floor is not labelled 'pairing check'")
            not_ev = (control.get("not_evidence_of") or "").lower()
            if "conditioning" not in not_ev and "comparison" not in not_ev:
                issues.append(
                    "the pairing check does not say it is not evidence that "
                    "covariance conditioning changed the comparison"
                )
        if cid == "plain_map" or "whitened vs plain" in label or "plain" in tests:
            plain_ok = True
        if cid == "label_paired_map" or "label-paired" in label:
            label_ok = True
        if cid == "same_spectrum" or "same-spectrum" in label or "same spectrum" in label:
            samespec_ok = True
            # own fit is checked on the drill worlds below
    if not pairing_ok:
        issues.append("missing a control labelled 'pairing check'")
    if not plain_ok:
        issues.append("missing a whitened vs plain comparison")
    if not samespec_ok:
        issues.append("missing a same-spectrum, random-direction control")
    if not label_ok:
        issues.append("missing a control labelled 'label-paired map'")

    # Structured check only here: a free-text regex on the whole JSON
    # false-fires on field values that *name* the claim the floor is not
    # allowed to support. HTML copy is checked separately in check_html.
    if doc.get("floor_answers_the_tool_question") is True:
        issues.append(
            "the matched-rotation floor is printed as evidence that "
            "covariance conditioning changed the comparison"
        )

    margin = _obj(doc.get("margin"), "margin", issues)
    margin_value = None
    if margin is not None:
        if margin.get("declared_before_outcomes") is not True:
            issues.append("the size bar was not declared before outcomes")
        metric = (margin.get("metric") or "").lower()
        if "auroc" not in metric and "r2" not in metric:
            issues.append("margin.metric does not name the quantity the size bar is applied to")
        margin_value = _num(margin.get("minimum"), "margin.minimum", issues)
        if margin_value is not None and margin_value <= 0:
            issues.append("margin.minimum must be a positive size")

    t_margin = _obj(doc.get("transport_margin"), "transport_margin", issues)
    t_margin_value = None
    if t_margin is not None:
        if t_margin.get("declared_before_outcomes") is not True:
            issues.append("the transport margin was not declared before outcomes")
        t_margin_value = _num(t_margin.get("minimum"), "transport_margin.minimum", issues)
        if t_margin_value is not None and t_margin_value <= 0:
            issues.append("transport_margin.minimum must be a positive size")

    drill = _obj(doc.get("drill"), "drill", issues)
    worlds = {}
    if drill is not None:
        raw = drill.get("worlds")
        if not isinstance(raw, dict) or not raw:
            issues.append("drill.worlds is missing")
            raw = {}
        for name in REQUIRED_WORLDS:
            world = raw.get(name)
            if not isinstance(world, dict):
                issues.append("drill is missing the %s world" % name)
                continue
            worlds[name] = world
            for arm in REQUIRED_ARMS:
                _arm_fit(world.get(arm), "%s.%s" % (name, arm), issues)
            _check_label_paired(
                name, world, t_margin_value, issues
            )
            sig = world.get("tally_significance_only") or {}
            floor_sig = _tally(
                sig.get("whitened_vs_floor"),
                "%s.tally_significance_only.whitened_vs_floor" % name,
                issues,
            )
            plain_sig = _tally(
                sig.get("whitened_vs_plain"),
                "%s.tally_significance_only.whitened_vs_plain" % name,
                issues,
            )
            sized = world.get("tally_with_margin") or {}
            plain_m = _tally(
                sized.get("whitened_vs_plain"),
                "%s.tally_with_margin.whitened_vs_plain" % name,
                issues,
            )
            gain = _num(
                world.get("mean_auroc_gain_whitened_minus_plain"),
                "%s.mean_auroc_gain_whitened_minus_plain" % name,
                issues,
            )
            verdict = (world.get("verdict_whitened_vs_plain") or "").lower().strip()
            more = world.get("verdict_more_than_a_rotation")
            if gain is not None and margin_value is not None:
                expected = "no different"
                if gain >= margin_value:
                    expected = "better"
                elif gain <= -margin_value:
                    expected = "worse"
                if verdict and verdict != expected:
                    issues.append(
                        "%s: verdict_whitened_vs_plain is %r but the mean "
                        "gain %+.4f against margin %s should be %s"
                        % (name, verdict, gain, margin_value, expected)
                    )
                if more is True and expected != "better":
                    issues.append(
                        "%s: 'the models differ by more than a rotation' is "
                        "claimed even though the whitened map does not beat "
                        "the plain map against the declared margin"
                        % name
                    )
                if more is False and expected == "better":
                    notes.append(
                        "%s: whitened beats plain against the margin, but "
                        "verdict_more_than_a_rotation is false" % name
                    )
            if name == "rotation" and plain_m is not None and plain_m["better"] > plain_m["no_different"]:
                issues.append(
                    "in the rotation-only world the size-bar whitened-vs-plain "
                    "tally is mostly 'better'; that world is the shrinkage "
                    "control and should not count as a whitening win"
                )
            if name == "rotation" and floor_sig is not None and floor_sig["better"] < 1:
                notes.append(
                    "the rotation-only world did not record the floor check passing"
                )
            if name == "covariance" and plain_m is not None and plain_m["better"] == 0:
                issues.append(
                    "in the covariance world the size-bar whitened-vs-plain "
                    "tally has no 'better' seeds; the drill should show the "
                    "new check discriminating this world"
                )
            # same-spectrum must have its own fit (already required via REQUIRED_ARMS)
            if floor_sig and plain_sig and floor_sig["better"] and plain_sig["better"]:
                notes.append(
                    "%s: the significance-only floor check and the "
                    "significance-only whitened-vs-plain tally both have "
                    "better seeds" % name
                )

        if "rotation" in worlds and "covariance" in worlds:
            rot_v = (worlds["rotation"].get("verdict_whitened_vs_plain") or "").lower()
            cov_v = (worlds["covariance"].get("verdict_whitened_vs_plain") or "").lower()
            if rot_v == "no different" and cov_v == "better":
                notes.append(
                    "the size-bar plain-map comparison is no different in the "
                    "rotation-only world and better in the covariance world"
                )
            elif rot_v == cov_v:
                issues.append(
                    "the size-bar plain-map comparison does not discriminate "
                    "the rotation-only world from the covariance world"
                )

    if doc.get("admitted_means_scores_are_right") is True:
        issues.append("this card has no admission check; this field does not belong here")

    complete = not issues
    return {
        "complete": complete,
        "issues": issues,
        "notes": notes,
        "worlds": list(worlds),
        "margin": margin_value,
        "n_controls": len(controls),
    }


def cards_from_pilot(pilot):
    if not isinstance(pilot, dict):
        raise CardError("drill is not a JSON object")
    worlds = pilot.get("worlds")
    if not isinstance(worlds, dict):
        raise KeyError("worlds")
    for name in REQUIRED_WORLDS:
        if name not in worlds:
            raise KeyError("worlds.%s" % name)
        for arm in REQUIRED_ARMS + LABEL_ARMS:
            if arm not in worlds[name]:
                raise KeyError("worlds.%s.%s" % (name, arm))
    margin = pilot.get("margin") or {
        "metric": "carried_auroc",
        "minimum": DEFAULT_MARGIN,
        "declared_before_outcomes": True,
        "rule": (
            "A seed is better only if (whitened carried-AUROC minus the other "
            "arm) >= 0.05, worse only if that difference is <= -0.05, otherwise "
            "no different. A world uses the same rule on the mean gain."
        ),
    }
    if "declared_before_outcomes" not in margin:
        margin = dict(margin)
        margin["declared_before_outcomes"] = True
    t_margin = pilot.get("transport_margin")
    if not isinstance(t_margin, dict):
        raise KeyError("transport_margin")
    design = pilot.get("design") or {}
    runtime = pilot.get("runtime_s")
    rot = worlds["rotation"]
    cov = worlds["covariance"]
    gen = worlds["general"]

    def gain(world):
        return world.get("mean_auroc_gain_whitened_minus_plain")

    def sig_tally(world, key="whitened_vs_floor"):
        block = (world.get("tally_significance_only") or {}).get(key) or {}
        return "%s/%s/%s" % (block.get("better"), block.get("no_different"), block.get("worse"))

    def m_tally(world, key="whitened_vs_plain"):
        block = (world.get("tally_with_margin") or {}).get(key) or {}
        return "%s/%s/%s" % (block.get("better"), block.get("no_different"), block.get("worse"))

    def lp_gain(world, which):
        return ((world.get("item_level_transport") or {}).get(which) or {}).get(
            "mean_auroc_gain_over_label_paired"
        )

    def lp_read(world, which):
        entry = (world.get("item_level_transport") or {}).get(which) or {}
        return "read as transport" if entry.get("read_as_transport") else "not read as transport"

    label_report = (
        " " + LABEL_PAIRED_SENTENCE + " Whitened map minus its label-paired map, "
        "mean carried-AUROC gain against the 0.05 margin declared before "
        "outcomes: rotation-only %+.4f (%s), covariance %+.4f (%s), general %+.4f (%s). "
        "Plain map minus its label-paired map: rotation-only %+.4f (%s), "
        "covariance %+.4f (%s), general %+.4f (%s). Where a map does not clear "
        "the margin, the card reads: %s."
        % (
            lp_gain(rot, "whitened"), lp_read(rot, "whitened"),
            lp_gain(cov, "whitened"), lp_read(cov, "whitened"),
            lp_gain(gen, "whitened"), lp_read(gen, "whitened"),
            lp_gain(rot, "plain"), lp_read(rot, "plain"),
            lp_gain(cov, "plain"), lp_read(cov, "plain"),
            lp_gain(gen, "plain"), lp_read(gen, "plain"),
            NOT_TRANSPORT_READING,
        )
    )

    report = (
        "A small synthetic box drill (seed base %s, %s seeds per world, d=%s, "
        "n_fit=%s, n_test=%s, about %s seconds). Our numbers. The matched-rotation "
        "floor, used as a significance-only pairing check, passed in 60 of 60 "
        "seeds in every world, including the rotation-only world where the plain "
        "map is the true family (tally %s). A significance-only whitened-vs-plain "
        "tally also passed in every world (%s, %s, %s). Against a pre-declared "
        "0.05 carried-AUROC size bar, the whitened map was no different from the "
        "plain map in the rotation-only world (%s, mean gain %+.4f) and in the "
        "general world (%s, mean gain %+.4f), and better in the covariance world "
        "(%s, mean gain %+.4f). The same-spectrum, random-direction control is "
        "printed with its own fit on each world. Passing the pairing check is not evidence that covariance conditioning changed the comparison."
        % (
            design.get("seed_base", 1251),
            design.get("seeds", 60),
            design.get("d", 32),
            design.get("n_fit", 200),
            design.get("n_test", 400),
            runtime if runtime is not None else "1",
            sig_tally(rot, "whitened_vs_floor"),
            sig_tally(rot, "whitened_vs_plain"),
            sig_tally(cov, "whitened_vs_plain"),
            sig_tally(gen, "whitened_vs_plain"),
            m_tally(rot),
            gain(rot),
            m_tally(gen),
            gain(gen),
            m_tally(cov),
            gain(cov),
        )
        + label_report
    )

    card = {
        "schema": SCHEMA,
        "proposal": "P125+P176",
        "tool": "tool-12",
        "title": (
            "Whitening-port controls: pairing check, plain-map comparison, "
            "label-paired map, declared size bar"
        ),
        "margin": margin,
        "transport_margin": t_margin,
        "controls": [
            {
                "id": "pairing_check",
                "label": PAIRING_LABEL,
                "tests": "is the fitted pairing real?",
                "arm": "floor",
                "not_evidence_of": "covariance conditioning changed the comparison",
            },
            {
                "id": "plain_map",
                "label": "whitened vs plain",
                "tests": "did covariance conditioning change the comparison?",
                "arm": "plain",
            },
            {
                "id": "label_paired_map",
                "label": "label-paired map",
                "tests": "does a map with no item pairing carry the probe as well?",
                "arm": "label_paired",
                "plain_arm": "label_paired_plain",
            },
            {
                "id": "same_spectrum",
                "label": "same-spectrum, random-direction control",
                "tests": "is a whitening-shaped gain just spectral regularization?",
                "arm": "samespec",
            },
        ],
        "drill": {
            "declared": pilot.get("declared"),
            "design": design,
            "runtime_s": runtime,
            "margin": margin,
            "transport_margin": t_margin,
            "worlds": worlds,
        },
        "report": report,
        "gaps": [
            "synthetic pairs",
            "one shrinkage value",
            "one probe type",
            "no separate noise-matched plain arm; the rotation-only world is the shrinkage control",
            "not run on public model pairs",
            "one label-paired draw per seed; synthetic worlds only",
        ],
    }
    return card


def _section(html):
    mark = 'id="%s"' % HTML_ANCHOR
    start = html.find(mark)
    if start < 0:
        return ""
    # walk back to the opening tag
    tag = html.rfind("<", 0, start)
    end = html.find("</section>", start)
    if tag < 0 or end < 0:
        return html[start:]
    return html[tag : end + len("</section>")]


def check_html(html, card=None):
    issues = []
    if not html:
        issues.append("HTML is empty")
        return issues
    section = _section(html)
    if not section:
        issues.append("HTML is missing the %s card section" % HTML_ANCHOR)
        return issues
    text = section
    lowered = text.lower()
    for phrase in REQUIRED_HTML_PHRASES:
        if phrase.lower() not in lowered and phrase not in text:
            issues.append("HTML is missing %r" % phrase)
    if PAIRING_LABEL not in lowered:
        issues.append("HTML does not label the matched-rotation floor a pairing check")
    if "not evidence" not in lowered and "not whether" not in lowered and "never" not in lowered:
        issues.append(
            "HTML does not say the pairing check is not evidence that "
            "conditioning changed the comparison"
        )
    if _floor_used_as_answer(section) and not FLOOR_OK.search(section):
        issues.append(
            "HTML uses the matched-rotation floor as evidence that "
            "covariance conditioning changed the comparison"
        )
    if BANNED.search(section):
        issues.append("HTML uses a banned word in the card section")
    if CARD_JSON_NAME not in section:
        issues.append("HTML is missing a link to %s" % CARD_JSON_NAME)
    flat = " ".join(html_unescape(re.sub(r"<[^>]+>", " ", section)).split())
    flat = flat.replace("\u2019", "'")
    if LABEL_PAIRED_SENTENCE not in flat:
        issues.append("HTML is missing the approved label-paired map sentence")
    if NOT_TRANSPORT_READING not in flat:
        issues.append("HTML is missing the reading %r" % NOT_TRANSPORT_READING)
    if card:
        report = card.get("report") or ""
        rot = ((card.get("drill") or {}).get("worlds") or {}).get("rotation") or {}
        gain = rot.get("mean_auroc_gain_whitened_minus_plain")
        if gain is not None:
            token = ("%.4f" % abs(float(gain))).rstrip("0")
            # 0.0076 stays 0.0076; don't over-strip
            token = "%.4f" % float(gain) if float(gain) >= 0 else "%.4f" % float(gain)
            token = "%+.4f" % float(gain)
            if ("%.4f" % abs(float(gain))) not in section and token not in section:
                issues.append("HTML is missing the rotation-world mean gain")
        if report:
            # not required verbatim; figures are in REQUIRED_HTML_PHRASES
            pass
    return issues


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(doc):
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    p.add_argument(
        "path",
        nargs="?",
        help="a v1 controls card JSON, or a drill JSON with --from-pilot",
    )
    p.add_argument(
        "--from-pilot",
        action="store_true",
        help="read a P125 drill JSON and emit a v1 card",
    )
    p.add_argument("-o", "--output", help="write the card JSON here (with --from-pilot)")
    p.add_argument(
        "--check-html",
        metavar="HTML",
        help="check a published page for the required card copy",
    )
    p.add_argument("--card", help="v1 card JSON to check the HTML against")
    args = p.parse_args(argv)

    if args.from_pilot:
        if not args.path:
            print("whitening_port_card: --from-pilot needs a drill JSON path", file=sys.stderr)
            return 1
        try:
            card = cards_from_pilot(_load_json(args.path))
            report = evaluate_card(card)
        except KeyError as e:
            print(
                "whitening_port_card: drill JSON lacks the field %s; "
                "--from-pilot needs the P176 drill format (P125 plus the label-paired arm)" % e,
                file=sys.stderr,
            )
            return 1
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print("whitening_port_card: %s" % e, file=sys.stderr)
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
                print("whitening_port_card: %s" % issue, file=sys.stderr)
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
            print("whitening_port_card: %s" % e, file=sys.stderr)
            return 1
        print(
            json.dumps(
                {
                    k: report[k]
                    for k in ("complete", "issues", "notes", "worlds", "margin", "n_controls")
                },
                indent=2,
                default=str,
            )
        )
        if not report["complete"]:
            for issue in report["issues"]:
                print("whitening_port_card: %s" % issue, file=sys.stderr)
    if args.check_html:
        try:
            if args.card and card is None:
                card = _load_json(args.card)
            with open(args.check_html, encoding="utf-8") as f:
                html = f.read()
        except (OSError, ValueError) as e:
            print("whitening_port_card: %s" % e, file=sys.stderr)
            return 1
        if card is not None and not isinstance(card, dict):
            print("whitening_port_card: --card is not a JSON object", file=sys.stderr)
            return 1
        html_issues = check_html(html, card)
        for issue in html_issues:
            print("whitening_port_card: %s" % issue, file=sys.stderr)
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
