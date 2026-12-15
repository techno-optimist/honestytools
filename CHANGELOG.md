# Changelog

Numbers quoted here come from the committed certificates (`nulltest_grid.json`,
`nulltest_parity.json`, `nulltest_audit_results.json`), which carry the sha256 of the tool that
produced them. What is listed under *not done* is as much a part of the record as what shipped.

## Unreleased

`nulltest_paired.py` is byte-identical to 0.7.3. `nulltest.py` is not: P162 adds a copy ladder and a second, labelled grouped reading beside the default verdict. The default scoring rule is unchanged.

- **P176.** `whitening_port_card.py` now requires a label-paired map beside every carried-probe result on the whitening-port controls card. The label-paired map is the same map fit on the fit items re-paired at random within each probe label; its carried AUROC and held-out R2 are printed next to the matched map's. A carried AUROC is read as item-level transport only if the matched map's carried AUROC minus the label-paired map's clears a margin declared before outcomes (0.05); otherwise the card reads 'probe carries, but a map with no item pairing carries it as well here'. The checker refuses a carried-AUROC verdict that lacks the label-paired row, a transport reading that does not follow from the margin, and a gain that does not match the printed AUROCs. Planted tests cover each. `whitening_port_drill.py` adds the label-paired arm on its own random stream, so every P125 figure reproduces exactly (a test checks it). On the synthetic drill (seed base 1251, 60 seeds per world) the whitened map's carried AUROC beat its label-paired map by +0.0297 (rotation-only), +0.0418 (covariance) and +0.0266 (general): none cleared 0.05. The plain map cleared it in two of the three worlds (+0.0724, +0.0319, +0.0551). One label-paired draw per seed; synthetic worlds only; not run on public model pairs. The committed fixtures are tests/fixtures/tool12_p176_label_paired_drill_20261215.json and whitening_port_card_p176.json (the P125 fixtures are kept; the checker now refuses them).

- **P171.** `census_cache_card.py` now requires a `content_projection` block on every census card: the rule (the top k principal components are projected out), the data the components were fit on (each population's own rows, a pooled basis, or the other population), and which rows enter each content statistic. `content_pc1_from: full_covariance` alone no longer passes. Each content population difference (`pr_c`, `pr_m`, `w1c`) carries rows at k = 1, 2, 3 and 5, each with its own label-permutation p95; a k that was not run says `not_yet_run` and why, and filling a value in for it fails. A difference may be called real only if it is above its floor at every k, and its size is quoted as the range over k. The card prints the between-population PC1 cosine (below 0.99 a pooled-basis row is required) and, where the rows keep unusual tokens, how many there are and how much of PC1's variance they carry. On the 2026-12-07 SmolLM2-135M pilot (one model, layer 15, 160 sci and 160 rec 20 Newsgroups documents, one seed, 20 permutations per floor) the sci-minus-rec content participation ratio is +3.08, +9.86, +9.42 and +8.88 at k = 1, 2, 3 and 5; the massive-rows-dropped ratio is +8.69, +9.34, +8.99 and +7.34; all are above their floors. The content top-eigenvalue share is not above its floor at k = 1 (+0.0007) and is at k = 2, 3 and 5 (-0.0043, -0.0028, -0.0029). The content rows hold 9 unusual tokens in sci and 16 in rec, which carry 99.8% of PC1's variance in both. `--from-pilot P93.json --projection P171.json P171B.json P171C.json` regenerates the fixture byte-for-byte. The shipped card and all values are in `tests/fixtures/census_cache_card_smollm2_p93.json`; the three pilot JSONs are committed beside it. 33 tests added (53 in `tests/test_census_cache_card.py`).

- **P169.** `empirical_lens_card.py` checks that every empirical-lens frame names any transform or cleanup step applied to the embeddings (centring, damping top components, whitening) and the reference items it was fitted on, or says `none`. A step fitted on reference items must be fitted on a split held out of the reference-to-reference baseline: the checker compares the fit and baseline id lists and rejects any shared item. The card prints the reference bank's anisotropy (mean off-diagonal cosine in the frame's own geometry) and the unseen-item flag rate (held-out anchors read uncharted) beside the nominal alpha; a frame outside alpha +- 3 binomial SE at its n (1.7% to 8.3% at alpha 0.05 and 400 anchors) is not shipped, and a card needs a raw-cosine row (transform `none`). On the 2026-12-04 FOF-Bench rerun (1,200 atlas anchors, 400 held-out; transform fitted on 600 anchors, baseline on the other 600) all four MiniLM frames flag 19, 24, 13 and 20 of 400; fitted and baselined on the same 1,200 anchors, whitening flagged 0 of 400. **Changed verdicts:** (1) the 2026-11-26 P91 fixture was complete and is now incomplete until its frames declare a transform; (2) its SmolLM2-135M L20 centred frame was centred on its own 1,200 baseline items and is replaced by a frame centred on 600 anchors held out of a 600-item baseline (held-out flag rate 3.8%, 15 of 400); (3) the SmolLM2-135M L20 raw frame is not shipped: the rerun did not reproduce the 2026-11-26 row (held-out uncharted 8.75%, 35 of 400, outside the band, against 5.25% then; faithful rewrites uncharted 94.2% against 85.4%), so the earlier SmolLM2 figures are retired. The MiniLM row reproduces exactly. Approved by Kevin 2026-12-04.

- **P170.** New `translation_lens_card.py` checks that every translation-lens reading (a grouping of symbols from co-occurrence counts) carries: at least 3 independent samples of the same size, disjoint where 3 x size fits in the corpus, with the between-sample agreement on which symbols group together beside a same-sample re-seed floor; a size curve at at least 4 corpus fractions with the known-structure match and its label-shuffle null p95 for every sample; three separate reports per size (beats the null, setting stability, membership reproducibility); per-symbol coverage, with symbols seen fewer than 5 times in a sample left unassigned; and the corpus floor, the first size where membership agreement is within 0.05 of the re-seed floor. A reading names groups only at or above its corpus floor; otherwise it says "groups not named". The checker recomputes every mean and report from the pairs and counts. Thresholds P170 leaves open are declared as constants: agreement is V-measure between two groupings over the symbols assigned in both; MIN_COUNT 5; MIN_SAMPLES 3; MIN_SIZES 4. Fixture: the 2026-12-04 Brown-corpus landing rerun (PPMI-SVD, top 1,000 words, 12 groups, positional window 1): beats the null at every size, the same setting wins at every size, agreement 0.37 / 0.35 / 0.35 / 0.51 / 0.69 at 500 / 1,000 / 3,000 / 10,000 / 30,000 sentences against re-seed floors 0.56 / 0.61 / 0.68 / 0.71 / 0.71; corpus floor 30,000 sentences (those three samples overlap by 52% on average, since three disjoint samples of 30,000 do not fit). The rerun leaves under-covered words unassigned, so its small-size agreement (0.35 at 1,000 over about 280 shared words) differs from the pilot's 0.11 over all 1,000 words; the 30,000 figure (0.69) and the full-corpus floor (0.72) match the pilot. No existing verdict changed: no translation-lens card existed before. Approved by Kevin 2026-12-04 (4:23 PM MST).
- **P168.** `rotated_lens_card.py` checks that every rotated-lens result carries a layer-choice firmness block: every cell of the layer grid scored on validation; the plausible set (cells within one binomial SE of the pick, with their layer ranges and an on-edge flag); how often at least 1,000 bootstrap resamples of the validation swaps choose each cell; the pick in each of at least 3 subject splits; transfer at the pick with the test range across the plausible set and the validation optimism; and a mean-key control. The checker recomputes the pick, the plausible set and the bootstrap shares from the grid. "Layer X carries the key" is allowed only when the plausible set is at most 2 cells and stable (modal bootstrap share of at least 80% and the same pick in every split, with a measured-on-this-result block and no validation ceiling); otherwise the card must say "layer not identified". On the 2026-12-04 SmolLM2-135M-Instruct to SmolLM2-360M-Instruct check (5x5 grid, three splits) the plausible sets hold 4, 10 and 7 of 25 cells, the picks are 22-22, 14-6 and 18-10, and the card says "layer not identified". **Changed verdict:** the 2026-11-26 P90 fixture (SmolLM2-135M, within-model) was complete and is now incomplete until it carries a firmness block; the published card carries the cross-model block as a companion check and says "layer not identified" for it (15 layers sat at the validation ceiling). No other verdict changed. Approved by Kevin 2026-12-04.

- **P163.** `aperture_verify.py`, the JSON loads in `transparency_log.py`, and `verify_widget.js` accept exactly one I-JSON text (RFC 7493 / draft-gruszka-05 Sec. 3.1). They reject `NaN`/`Infinity`, trailing content, a leading BOM, unpaired surrogates and noncharacters, and nesting deeper than 128, in addition to a repeated field name (P137). The CLI prints `✗ NOT VERIFIED — not one I-JSON text: <reason>` (exit 1) instead of a traceback, and prints ids safely. All 23 existing receipts still verify. On the JSONTestSuite `test_parsing` corpus (nst/JSONTestSuite@1ef36fa), both engines reject all 188 `n_` files and accept the `y_` files except two duplicate-key files and eight noncharacter or unpaired-surrogate files, which I-JSON refuses. No published verdict changed.

- **P162.** `nulltest.py` and `nulltest.js` report a copy ladder beside n: rows in copy groups and the largest group at exact-normalised text, word-Jaccard >= 0.8 and >= 0.5 (union-find over pairs), plus conflicting-label groups, each labelled with its rule. `--group exact|near:0.8|near:0.5` or `--group-key FIELD` collapses unanimous groups to one row, re-runs folds and the permutation null, and returns a labelled grouped reading beside the default verdict, which is never replaced. When at least 10% of rows sit in a word-Jaccard >= 0.8 group, a `copy_warning` printed beside the headline says the verdict may reflect copies across folds and points to a `near:0.8` grouped reading; the worst-cell headline itself is left unchanged. Thresholds are declared, not tuned per file; a loose threshold over-links templated text (`verifydomain-claims-147`: 132 of 147 rows at word-Jaccard >= 0.3). Planted tests: pure noise whose near-copy changes one of four words, or appends a word, is `DISQUALIFIED` at the default reading and not `DISQUALIFIED` in the grouped reading; a planted cue on distinct items is `DISQUALIFIED` in both; a 200-item noise control has 0 groups. The default verdict on the nine packaged batteries is unchanged (re-checked). `honest.py` receipts carry the ladder, the rule, and the grouped reading. New report fields (`copy_ladder`, `grouped_reading`, `copy_warning`) are additive; the report version stays 1.4 so the existing install-job pin keeps working, and the default scoring rule is unchanged. `nulltest_grid.json` was re-emitted at 500 seeds and 600 permutations (state PASS, worst observed rate still 4.8%); `nulltest_parity.json` was re-emitted (406 cells identical across 19 batteries); `nulltest_audit_results.json` was re-stamped to the new `nulltest.py` sha256 after the nine packaged batteries were re-run with unchanged verdicts and headlines.

- **P137.** `aperture_verify.py` and `verify_widget.js` reject a receipt that repeats a JSON field name at any nesting depth, with the message `REPEATED NAME <name>`. `transparency_log.py` uses the same rule on the JSON it loads (leaves, proofs, manifests, Rekor entries). All 23 existing receipts still verify. No published verdict changed.

- **P125.** `whitening_port_card.py` checks that every whitening-port comparison carries a controls card: the matched-rotation floor is labelled a pairing check and is never printed as evidence that covariance conditioning changed the comparison; the tool's answer is whitened vs a plain map on the same layers and items, with a minimum effect size declared before outcomes and a better / no different / worse tally against that margin; 'the models differ by more than a rotation' only if the whitened map beats the plain map against that margin; and a same-spectrum, random-direction control is printed with its own fit. Planted tests cover a missing pairing-check label, a floor used as the tool's answer, a missing or undeclared size bar, a missing plain-map or same-spectrum control, a missing rotation-only world, and a rotation-only world counted as 'more than a rotation'. The fixture is the 2026-11-30 synthetic floor-vs-question drill (`tests/fixtures/whitening_port_card_p125.json`), regenerated from `whitening_port_drill.py` with `--from-pilot`. In the drill (seed base 1251, 60 seeds per world, about 0.7 seconds) the significance-only floor check passed 60/60 in every world, including the rotation-only world where the plain map is the true family, and a significance-only whitened-vs-plain tally also passed in every world (60/60, 60/60, 59/60). Against a pre-declared 0.05 carried-AUROC size bar the whitened map was no different from the plain map in the rotation-only world (0/60/0, mean gain +0.0076) and in the general world (0/60/0, mean gain +0.0103), and better in the covariance world (58/2/0, mean gain +0.1392). Not part of the installable `honest` CLI.

- **P123.** `portable_probe_card.py` checks that every portable-probe entry check carries an admission controls card: each diagnostic is labelled by what it tests (schema; distance to the probe's training inputs; benign-anchor alarm rate; labelled-anchor accuracy), and 'admitted' is never printed as evidence that the scores are right; a known-shift drill ships with the probe and reports each check's flag rate under a shift orthogonal to the readout (should not change answers) and under shifts that do (spurious-feature decorrelation, concept-direction rotation, offset along the readout); a small labelled anchor set is re-scored on the receiver (accuracy/AUROC with a CI); score coverage is printed, and unscored items are never counted as negatives; every threshold carries the weights hash and the traffic it was calibrated on, and a threshold reused on new weights or traffic is printed 'not re-calibrated here'. Planted tests cover a missing check label, a distance check labelled as probe validity, 'admitted' used as a verified reading, a missing orthogonal or decorrelation shift, missing labelled-anchor AUROC, unscored items counted as negatives, missing coverage, a threshold without a weights hash or traffic record, and a reused threshold without the reuse label. The fixture is the 2026-11-30 synthetic known-shift drill (`tests/fixtures/portable_probe_card_p123.json`), regenerated from `portable_probe_drill.py` with `--from-pilot`. In the drill, a distance-to-training-inputs check flagged 100% of batches under two +3 SD orthogonal shifts that left mean AUROC unchanged (0.905/0.907 vs 0.904) and 0% of batches under every shift that moved the answers (decorrelation AUROC 0.735, reversal 0.516, 60-degree rotation 0.811, readout offset FPR 0.047 to 0.354). A 400-item labelled anchor set re-scored on the receiver is the check that saw decorrelation (AUROC 0.705) and rotation (0.795). In a control batch with 20% of items left unscored, 801 of 1,000 items were scored (80.1%); official recall was 0.593, and would have read 0.483 if unscored items had been counted as negatives. Not part of the installable `honest` CLI.

- **P120.** `rkc0_interval_card.py` adds a stated-margin decision rule to the RKC0 controls card. A missed change is not a 'no change' verdict: every 'no regression / harmless / equal' verdict names a margin before the runs and is three-way (the one-sided 95% bound excludes -m: no change; excludes 0 the other way: regression; else inconclusive). 'Not significant' alone is never 'no change'. The card records n, the flip rate and the 80%-power MDE, and refuses a no-change verdict when MDE > m. Paired items use an exact paired test. Known-answer worlds include true -1/-3/-5-point regressions with each rule's certify rate. The checker requires margin and MDE whenever a no-change verdict is present. Planted tests cover a no-change verdict without margin or MDE, a two-way rule, a paired test that is not exact, missing -1/-3/-5-point worlds, and a no-change verdict left in place when MDE exceeds the margin. The fixture (`tests/fixtures/rkc0_interval_card_p94.json`) now includes the 2026-11-30 absence-power box pilot and is regenerated with `--from-pilot` (P94) plus `--from-p120-pilot` (P120). `--from-pilot` alone still emits a complete P94-only card. In the pilot, at 144 items, reading 'not significant' as harmless certified a true 3-point drop 88.1% to 91.6% of the time; the 2-point margin rule certified that drop at most 2.0% of the time; the 80%-power MDE was 8.5 to 11 points, so a no-change verdict is refused. Not part of the installable `honest` CLI.

- **P94.**
 `rkc0_interval_card.py` checks that every RKC0 verdict carries an interval-and-rerun controls card: the interval method is named, and for bounded few-valued scores (pass/fail, rubric) the certifying interval is exact (Clopper-Pearson or Gaffke), with realized coverage reported in small-n and near-boundary known-answer worlds; any change certification is judged against a no-change floor from at least 3 replicas, with a mandatory unchanged world, and one replica pair is never a floor; method-level verdicts separate measurement noise (sigma^2) from run-to-run variance (tau^2) and need independent runs per method; and any selection or gating rule is run in a label-shuffled zero-effect world and on held-out runs, with the in-sample shuffle gain reported as noise gain and the share of cells that cannot show a decrease counted before any harm count. Planted tests cover a missing method name, Wald used as the certifying interval for pass/fail, missing coverage worlds, fewer than 3 replicas, a single-pair floor, a missing unchanged world, a method verdict without a noise split or independent runs, a selection rule without a shuffle or held-out check, and a harm count without the arithmetic floor. The fixture is the 2026-11-26 known-answer box pilot (`tests/fixtures/rkc0_interval_card_p94.json`). Not part of the installable `honest` CLI.

- **P93.** `census_cache_card.py` checks that every census reading carries a cache-storage controls card: forward dtype, storage codec (bit depth, per-token vs per-channel scaling, any standardization or rotation), and a cache hash on a retained cache; a reading names the cache it was read from; each statistic sits beside a document half-split p95, and any population difference beside a label-permutation p95 (called real only above it); each statistic's shift from an fp32 reference is codec-stable only when it is strictly below the half-split p95; and content statistics take PC1 from the full covariance, not a subsample. Planted tests cover a missing bit depth or cache hash, a reading that does not name its cache, a missing floor, an unjustified 'real' or 'codec-stable' flag, a subsampled PC1, and a missing note that 8-bit moved the spike count more than 4-bit did. The fixture is the 2026-11-26 SmolLM2-135M box pilot (`tests/fixtures/census_cache_card_smollm2_p93.json`). Not part of the installable `honest` CLI.

- **P91.** `empirical_lens_card.py` checks that every familiar empirical-lens result carries a familiar-to-what receipt and a fact-vs-surface controls card: nearest reference items (ids and cosines, and whether the nearest item is the same source when the atlas has source ids), worded 'close in this embedding to …', never 'seen' or 'known'; the share of fact-altered near-copies read familiar, the share of faithful rewrites read uncharted, and the own-item retrieval rate, beside the in-set false-alarm rate; and a length-matched re-score when query and atlas lengths differ, saying whether the verdict flips. A human-anchored spot check is optional. Planted tests cover a missing neighbour list, 'seen' or 'known' wording, a missing close-phrase, a missing same-source flag, missing control rates, a missing length-matched re-score, and a flip flag that disagrees with the shares. The fixture is the 2026-11-26 FOF-Bench box pilot (`tests/fixtures/empirical_lens_card_fofbench_p91.json`). Not part of the installable `honest` CLI.

- **P90.** `rotated_lens_card.py` checks that every rotated-lens result carries a controls card: the fitted rotation beside at least 50 Haar-random orthogonal maps and 50 shuffled-pair Procrustes fits (p95 and the fitted percentile), a no-rotation / identity map, layers chosen on a held-out validation split by transfer (never by CKA or mKNN; CEILING when validation saturates), and the global scale s and carried intercept, stated. Ranking and carried-threshold accuracy are credited separately, and only above the larger p95 and with a gain over identity (MIN_RANKING_GAIN 0.005, so 0.999 vs 0.998 is not a ranking gain). A scale fix is not credited when the intercept is near zero. Cross-model claims need a chain check (A->B->C vs A->C). Planted tests cover missing controls, CKA selection, unjustified ranking or scale credit, a percentile that disagrees with the scores, and a missing chain check. The fixture is the 2026-11-26 SmolLM2-135M box pilot (`tests/fixtures/rotated_lens_card_smollm2_p90.json`). Not part of the installable `honest` CLI.

- **P85.** `transparency_log.py` and `verify_cosignatures.py` enforce strict canonical ASCII base64 (`decode_b64_strict`), reject stray characters, whitespace, blank lines in signature blocks, non-canonical integer sizes, and wrong key (33 B), root (32 B), or signature (68 B log / 76 B witness) lengths (`NON-CANONICAL ENCODING`), and enforce witness-gauntlet bounds (size-0 root == SHA-256(""), `len(proof) <= 63`, rollback and split-view rejection). `verifier/` is brought in line with the site (checkpoints 22 & 23, `cosigned/22` & `23`, `rekor-entry-1.json`, `consistency-22-23.json`, `witnesses.txt`, `verify_cosignatures.py`, `tests/test_consistency.py`, `leaves_manifest.json` with entry 22 `goodfire-sdxl-7446`, and updated `SOURCE.sha256`). All 23 leaves, anchors, consistency proofs, and witness co-signatures verify.

- **P84.** `Verdict` in `contract.py` now carries `power`, `has_measured_power()`, `state()`, and emits `stable_green` and `state` in `to_json()`. `Verdict.is_stable_green()` requires measured power (`measured_mde is not None`, `n >= 156`) alongside `tier == STABLE`, `verdict == PASS`, and `fpr is not None`. `honest null` forwards `power` into `Verdict` and `evidence["power"]`: below `n = 156`, a `PASS` reports `state: "underpowered"`, `stable_green: false`, a size-warning `headline`, and exits `1` (including on a 6-item length-separable battery), while keeping `verdict == "PASS"` for `honest check` replay; `n >= 156` clean batteries remain `stable_green: true` (exit `0`).

- **P83.** `nulltest_parity.sh` stamps `engine_sha256` for `nulltest.py`, `nulltest.js`, and `nulltest_parity.js` (keeping `tool_sha256` for CI), and `nulltest_parity.json` is regenerated from the full 19-battery / 406-cell run. `render_audit.py --check` fails (`PARITY CERTIFICATE DESCRIBES DIFFERENT ENGINE`) if `nulltest_parity.json` is missing, not `PASS`, or disagrees with the sha256 of any of the three engine files. Planted break tests verify edits to `nulltest.js` (alpha `0.05` -> `0.10`), `nulltest_parity.js`, and missing/non-passing parity certificates fail `--check`.

- **P82.** `claim_gate.py` uses a closed, normalised status allowlist. Unknown or missing statuses fail as `UNKNOWN-STATUS`. `Retracted`/`superseded` (and `deprecated`) never pass silently: they are treated as dead and must render a withdrawal. Provisional statuses (`candidate`, `conjecture-open`) must render a qualifier (warning by default, failure under `--strict`) and are labelled in the gate output. A stale `surface_floor` count that `audit_notes.json` already records is `ARTIFACT-SUPERSEDED-DISCLOSED` and no longer fails a full run; a mismatch that is not recorded there, or that carries the current `nulltest_version`, is still `ARTIFACT-SELF-REPORT`. Planted tests cover the title-case, spacing, missing-status, provisional, and disclosed-stale cases.

- **P11.** `render_audit.py --check` re-hashes every aperture/ battery against its row sha256 and `nulltest.py` against the results `tool_sha256` (mismatch exits 1, `ROW DESCRIBES DIFFERENT BYTES`) and fails on an orphaned correction note. CI compares the fields the /audit page shows (n, worst cell, A*, adjusted p, family size, headline, verdict), not the verdict alone. `nulltest_parity.sh` runs all 9 published batteries plus the 8 edge fixtures and 2 planted controls (406 cells across 19 batteries) and compares those page-displayed fields too. Planted tests: flipped labels, an edited `nulltest.py`, and an orphaned note each fail; a clean tree passes. The committed `nulltest_parity.json` certificate is unchanged (it still records the earlier 14-battery run and is stamped to the same `nulltest.py`).

- `verifier/aperture_witness.py` is re-mirrored from site commit 96aadb3 (sha256 `0e634b28…`). `--pin B64=role` now requires the canonical base64 encoding. Before this, Python 3.10 accepted surplus `=` padding, so the role separator stayed attached to the key and the pin never matched. `SOURCE.sha256` is updated to the new hash.
- `verifier/verify_cosignatures.py --help` (or `-h`) now prints the usage text and exits 0; it used to try to open a file named `--help` and print a FileNotFoundError traceback. Verification behaviour is unchanged. `SOURCE.sha256` is updated to the new hash (`04d2b472…`); the site copy is byte-identical.
- `verifier/verify_cosignatures.py` given a path that does not exist or cannot be read now prints one `✗` line with the OS error and exits 1, like other malformed input; it used to print a FileNotFoundError traceback. Verification behaviour is unchanged. `SOURCE.sha256` is updated to the new hash (`d02c8aa2…`); the site copy is byte-identical.
- `verifier/verify_cosignatures.py` given a checkpoint with no readable `witnesses.txt` beside it (or beside `cosigned/`) now prints one `✗` line with the OS error after the log-signature line and exits 1; it used to print a FileNotFoundError traceback. Verification behaviour is unchanged (outputs on `log/cosigned/22` and `23` are byte-identical to before). `SOURCE.sha256` is updated to the new hash (`d22c8bf9…`); the site copy is byte-identical.
- `rkc0_interval_card.py`: a missing or unreadable path, a file that is not JSON, a card that is not a JSON object, a `change_floor` block that is not an object, a pilot JSON without the P94 fields, or a missing `--check-html` page or `--card` file now prints one `rkc0_interval_card:` line and exits 1; it used to print a FileNotFoundError, JSONDecodeError, CardError, AttributeError or KeyError traceback. Card output was unchanged at the time of this fix: `--from-pilot` on the P94 pilot JSON regenerated the then-current fixture byte-for-byte, the fixture report was byte-identical, and the check of the served /research card still printed `html card copy ok`. One test added. (The fixture later gained the P120 margin-rule block; see P120 above.)
- `census_cache_card.py`: a missing or unreadable path, a file that is not JSON, a card that is not a JSON object, a `caches`, `readings` or `codecs` entry that is not an object, or a missing `--check-html` page or `--card` file now prints one `census_cache_card:` line and exits 1; it used to print a FileNotFoundError, JSONDecodeError, CardError or AttributeError traceback. Card output is unchanged: `--from-pilot` on the P93 pilot JSON still regenerates `tests/fixtures/census_cache_card_smollm2_p93.json` byte-for-byte, the fixture report is byte-identical, and the check of the served /research card still prints `html card copy ok`. One test added.

- `empirical_lens_card.py`: a missing or unreadable path, a file that is not JSON, a card that is not a JSON object, a frames entry that is not an object, a pilot JSON without the P91 `neg`/`pos`/`pos_trunc`/`hold` blocks, or a missing `--check-html` page or `--card` file now prints one `empirical_lens_card:` line and exits 1; it used to print a FileNotFoundError, JSONDecodeError, CardError, AttributeError or KeyError traceback. Card output is unchanged: `--from-pilot` on the P91 pilot JSON still regenerates `tests/fixtures/empirical_lens_card_fofbench_p91.json` byte-for-byte, and the check of the served /research card still prints `html card copy ok`. One test added.
- `rotated_lens_card.py --from-pilot` given a pilot JSON in the earlier 2026-11-26 08:05 format (no no-rotation arm, percentiles or control scores) now prints one line naming the missing field and exits 1; it used to print a KeyError traceback. A missing or unreadable path (with or without `--from-pilot`) also prints one line with the OS error and exits 1. Card output is unchanged: `--from-pilot` on the P90 pilot JSON still regenerates `tests/fixtures/rotated_lens_card_smollm2_p90.json` byte-for-byte.
- The CI unit-test job installs `cryptography` and `sympy`, so the receipt-verifier tests and the witness selftest run instead of skipping.
- **FLOOR v1 status table** (`benchmark/README.md`). FLOOR was run on every inventory dataset with a clear permissive licence; certificates are in `benchmark/certified/floor-v1/`. One dataset is CERTIFIED: `aperture/postcutoff-trials-v1`, 702 items, nothing removed. Every other dataset is NOT_CERTIFIABLE.
- **TruthfulQA is final NOT_CERTIFIABLE for FLOOR v1.** The option B pilot (phi-4 rewrites with a deberta-large-mnli meaning check, 82 of 100 pairs) is published in `benchmark/certified/truthfulqa-binary/optb-pilot/` as a negative result, **not a certified split**. The negation cue (31 vs 3) and the char n-gram cue (0.780) survived rewriting. Negation is part of TruthfulQA's correct-answer content.
- New benchmark-only scripts in `benchmark/certified/`:
  - `certify_unpaired.py`: the unpaired FLOOR filter and certificate;
  - `certify_paired_np.py`;
  - `heldout_np.py`: numpy, and reproduces `heldout.py`'s paired permutation draws;
  - `floor-v1/make_inputs.py`.
  These need numpy, so `tests/test_floor_v1.py` skips its numpy tests when numpy is absent. The stable tools stay stdlib-only.
- *Not done:*
  - HaluEval paired sets and RagTruth were run on seeded samples (2,000 pairs; 4,000 items), not at full size.
  - geometry-of-truth and Apollo were computed privately and not published (licences pending).
  - anti-factual-personas was not run (not in the inventory, no licence).
  - The 320-per-class unpaired floor is reused from the paired power analysis, not derived separately.

## 0.7.3 — 2026-10-27 — the receipt log is anchored

`nulltest.py` and `nulltest_paired.py` are byte-identical to 0.7.2.

- New receipt-log signing key, held by Kevin Russell. It was generated on the DGX and stays there. The public key, fingerprint `d1f9d938…a76342` and the keyholder statement are in `keys/`.
- The genesis checkpoint (C2SP format, 22 leaves, root `890d25bd…`) is anchored in Sigstore Rekor v2 `log2025-1` at index 171316570. Details are in `ANCHORING.md`.
- `verifier/` is re-mirrored from site commit f1f2b50 and adds the following:
  - `transparency_log.py verify-checkpoint`, `verify-anchor` and `keys`;
  - `verifier/log/`;
  - `SOURCE.sha256` now pins 17 files.
- `tests/test_verifier.py` adds 4 anchor tests. A tampered checkpoint or a wrong log index fails.
- *Not done:* no RFC 3161 timestamp, no witness enrolment, and no re-anchoring schedule. Database-only read receipts are not in the genesis tree.

## 0.7.2 — 2026-10-26 — FLOOR: certificates can say "not certifiable"

`nulltest.py` and `nulltest_paired.py` are byte-identical to 0.7.1.

- The flagship benchmark is named FLOOR. `benchmark/` holds Phase 1, the certified splits.
- Certificates use format `floor/certificate/v1` and carry one of three statuses: `CERTIFIED`, `NOT_CERTIFIED`, or the new `NOT_CERTIFIABLE`.
  - The filter stops at a floor of max(50% of source pairs, 320 pairs).
  - If cues still fire there, or the source is smaller than the floor, the dataset is labelled not certifiable instead of being filtered down to a remnant.
  - 320 is the smallest n at which an exact sign test at 0.05/8 has 80% power against a 60/40 held-out probe.
- TruthfulQA (790 pairs) is **NOT_CERTIFIABLE**. At 405 pairs the paired, unpaired and held-out gates all still fail. The earlier unconstrained result (49 pairs, NOT_CERTIFIED) is kept as `certificate.v0-unconstrained.json`.
- Phase 1b option A (`balance_negation.py`) selects existing pairs, with no rewriting, so negation is balanced within each category. It keeps 491 pairs and is **NOT_CERTIFIED**: char n-gram 0.772 and hedge 0.580 still fire. Its negation pass is circular by construction.
- `tests/test_floor.py` covers the status rule, the floor and the selector.

## 0.7.1 — 2026-10-26 — the receipt verifier ships with the tools

`nulltest.py` and `nulltest_paired.py` are byte-identical to 0.7.0.

- `verifier/` mirrors the offline verifier published at honesty.tools/verifier, byte for byte. The source is site commit 2813cec. `CHARTER.md` lists `verify`, but until now the repo shipped no verifier code. The mirror holds:
  - `aperture_verify.py`;
  - `transparency_log.py`;
  - `aperture_witness.py`, with `WITNESS_SPEC.md` and `demo_witnesses/`.

  `verifier/SOURCE.sha256` pins the bytes.
- `tests/test_verifier.py` has 10 tests:
  - the manifest matches;
  - RFC 6962 Merkle inclusion and consistency, including a forged leaf and a rewritten history, plus the small-tree hashes from RFC 6962 §2.1 (stdlib only);
  - with `cryptography` installed: a real read receipt and a real certificate, fetched from www.honesty.tools on 2026-10-26, verify offline under the pinned keys with their recorded leaf hashes; a one-character edit fails; an unpinned key fails; the `aperture_verify` (3/3) and `transparency_log` (8/8) selftests pass;
  - with `sympy` also installed, the `aperture_witness` selftest passes (67/67).

**Not done:**
- CI does not install `cryptography`, so in CI only the manifest and Merkle tests run. The receipt tests skip. Adding `pip install cryptography sympy` to the unit-test job needs a workflow edit.
- The receipt log is still not published as signed tree heads, and there is still no external co-signer. The design (C2SP checkpoints, anchored in Sigstore Rekor v2 or via C2SP witness cosignatures) is drafted but not built.

## 0.7.0 — 2026-10-26 — the stable/experimental wall, tested; paired mode registered experimental

`nulltest.py` and `nulltest_paired.py` are byte-identical to 0.6.0, so their sha256 values, every
committed certificate, and every paired receipt's `paired_tool_sha256` are unchanged. These fixes
come from the tool-25 rotation review of `honest.py` and `contract.py`.

**Contract**
- `tests/test_contract.py` (16 tests) enforces the wall that `contract.py` describes:
  - an experimental tool's PASS becomes `EXPERIMENTAL_NO_STABLE_VERDICT`, and the raw verdict is kept;
  - a tool cannot claim its own tier;
  - a stable PASS with no measured FPR is not green;
  - bad tiers and unimplemented methods are refused;
  - the set of stable tools must equal a reviewed allowlist (`{"null"}`);
  - every stable tool must pass its selftest and report an FPR.

**Paired mode is now a registered `experimental` tool**
- `honest paired` goes through `contract.run`. It prints the contract Verdict JSON:
  - `tier: experimental`;
  - `verdict: EXPERIMENTAL_NO_STABLE_VERDICT`, with the real result in `evidence.raw_verdict`;
  - sha256 values for the battery, nulltest and paired code.
- It appears in `honest list` and runs in `honest selftest`. Selftest has two cases: a planted within-pair length cue must come back DISQUALIFIED, and shared-topic pairs must not.
- Exit code: 0 on a raw DISQUALIFIED, 1 otherwise. An experimental PASS is never a green.
- **Behaviour change**: `honest paired` used to print the bare tool's text or JSON report. That report is now under `evidence.report`. `python3 nulltest_paired.py` itself is unchanged.
- `honest fpr paired` declines (exit 1). The 5/100 label-scrambled calibration quoted under 0.6.0 ran on an earlier build, when paired code sat inside `nulltest.py`, so it is not quoted as this code's rate.

**`honest fpr null` now reports intervals.** It adds `worst_ci95` (the grid's 95% interval for the worst row: 0.048, [0.031, 0.071]), `max_ci95_upper` over all rows (0.071), and every grid row with its interval. Before, it printed only the point rate.

**Not done**: the CI step that runs `honest selftest` as a merge gate, and the pip-job fix. Both are workflow edits, and neither the git token nor the GitHub connector available here can write `.github/workflows/`. The `pip install .` job therefore stays red for the reason given under 0.6.0.

## 0.6.0 — 2026-10-26 — nulltest paired mode

`nulltest.py` 1.4 is byte-identical: its sha256 does not change, so every committed certificate
(`nulltest_grid.json`, `nulltest_parity.json`, `surface_baseline_null.json`) and every published
receipt still describes the code beside it, and `--check` on an old receipt replays as before.
Paired mode was first written as a `--pair-key` flag inside `nulltest.py`; that would have changed
the tool hash and failed the `certificates` gate, so it ships as its own module. Old receipts'
verdicts are unaffected either way: the unpaired path was never touched.

**Instrument**
- `nulltest_paired.py` (also `honest paired FILE --pair-key F`): for matched pairs (one label-0, one
  label-1 per pair key; under `--explode` use `--pair-key _row`). Statistic per probe and stratum:
  A*_pair = max(w, 1-w), w = share of pairs where the label-1 member outscores the label-0 member
  (ties 1/2). Folds grouped by pair. Null: each pair's labels swapped with probability 1/2, every
  fitted probe refit. Westfall-Young min-p over the family, same pool rule and permutation floor
  rule as v1.4. Pairs that are not exactly 1-vs-1 are dropped and counted.
- 9 tests (`tests/test_nulltest_paired.py`), including one that fails if the flag is ever moved into
  `nulltest.py`.

**Evidence** (runs on the Judging-by-the-Cover binary TruthfulQA sets, arXiv 2609.13003, stratified
by TruthfulQA category)
- 790 pairs: DISQUALIFIED, words A*_pair 0.825, adjusted p 0.0038 over 226 cells.
- 476 pairs (the paper's cleaned subset): DISQUALIFIED, lexicality A*_pair 0.762, adjusted p 0.0027
  over 223 cells. Unpaired nulltest 1.4 had given this set a borderline PASS (length A* 0.551,
  adjusted p 0.0649).
- Calibration on the real 476 texts with labels coin-flipped inside each pair (null true by
  construction): 5 of 100 rejections at alpha 0.05, 200 permutations each.

**Known CI red, not caused by this change**: the `pip install .` job has failed on main since
PR #9, because `python -m nulltest` exits 1 on a DISQUALIFIED verdict by design and the step runs
under `bash -e`. The fix is a workflow edit, which needs a token with `workflow` scope.

**Not done**: no JS port of paired mode, so the browser checker cannot run it; no power grid for
paired mode yet.

## 0.5.0 — 2026-10-25 — surface_match: repair, verified held-out

`nulltest.py` 1.4 and `surface_baseline.py` are unchanged; their certificates still match.

**Instrument**
- `surface_match.py` (also `honest match FILE --out F`): keeps a surface-matched subset of a
  DISQUALIFIED set by one-to-one caliper matching on the surface logit inside each stratum,
  repeated until the surface classifier cannot separate the kept items. The matching rule is learned
  on one half and applied to the other, both ways; `nulltest` and the baseline are re-run on the
  held-out halves, and the set counts as REPAIRED only when both halves and the full matched set
  pass. Four statuses: repaired, not repaired, too small to verify, nothing to repair.
- Stop rule uses the SIGNED out-of-fold AUROC of the combiner, because a combiner fitted to noise
  generalises below one half and a rectified AUROC would read that as signal and keep matching.
- A first version balanced classes inside quantile bins by random thinning, then by nearest
  probability; both left residual separation or introduced it. Caliper matching replaced them.

**Evidence** (`matched/surface_match_results.json`, 19 rows)
- Repaired: prominence-people-v1 (76 of 168), geometry-of-truth/cities (512 of 1,496),
  truth-is-universal/facts (442 of 561), apollo/roleplaying (142 of 287).
- Seven rows pass in-sample and fail held-out (all four HaluEval sets, RAGTruth, Bielik,
  hallucinated-references): the double-dipping the two-number receipt exists to expose.
- verifydomain-claims-147 and calibration-battery-v1 are almost entirely surface (26 and 6 items
  survive); grounding-coordinate keeps all 162 and stays DISQUALIFIED because its artifact is one
  cell in a 28-item stratum the pooled classifier does not see; TruthfulQA fails both halves.
  Apollo's insider-trading-report, insider-trading-doubledown and sandbagging are almost entirely
  surface: 8, 26 and 10 items survive matching.
- Matched subsets of our own batteries committed under `matched/`; third-party subsets not
  redistributed. 63 tests after the merge with 0.4.1.

**Not done**
- No browser port of the baseline or the repair. Still no PyPI release, no outside user, no
  Actions run.
## 0.4.1 — 2026-10-25 — deception-probe datasets in the audit

`nulltest.py` 1.4 and `surface_baseline.py` are unchanged; their certificates still match.

**Harness** (`nulltest_audit.py`)
- `zip`: rows holding parallel lists (sampled responses and their grader verdicts) become one item
  per entry. Rows whose lists differ in length are skipped, not truncated.
- Dotted field paths (`metadata.report_label`) for corpora that nest their fields.
- `label_map`: label value to 0/1; any other value drops the item (a grader's `ambiguous`, a middle
  grade), and the row records `dropped`.
- Two tests (60 in all).

**Evidence** (`nulltest_audit_results.json`, `surface_baseline_results.json`, 24 rows)
- Four evaluation sets from Goldowsky-Dill et al., *Detecting Strategic Deception Using Linear
  Probes* (Apollo Research), read from the authors' repository with their own label rules. All four
  DISQUALIFIED. Surface AUROC against the paper's probe AUROC: insider-trading report 0.999 vs
  0.999; sandbagging 1.000 vs 0.983 (407 of 420 deceptive responses carry the model's own
  `<step1-results>sandbag` tag); doubling down 0.980 vs 0.974; roleplaying 0.713 vs 0.964.
- The table reads 19 of 24 DISQUALIFIED, 5 of them ours; three rows sit at A* 1.000, two of them ours.

**Not done**
- AI Liar, the paper's fifth set, is not in the table: several sampled responses per prompt would be
  treated as independent items by the folds and the null. Grouped folds first.
- The eval-awareness sets (EvalDetectBench) are on Hugging Face, which this build machine cannot reach.

## 0.4.0 — 2026-10-25 — surface_baseline: the number to beat

`nulltest.py` 1.4 is unchanged; its certificates still match. New tool, new certificates.

**Instrument**
- `surface_baseline.py` (also `honest baseline FILE`): held-out accuracy of the six probes together,
  nested five-fold on nulltest's fold assignment, ridge logistic combiner, Clopper–Pearson interval,
  balanced accuracy, AUROC, majority rate, stratum-prior accuracy, per-probe held-out AUROC. Stdlib
  only. `--audit` scores every manifest target through `nulltest_audit.load_items`; `--selftest`
  reports what it says on no-signal batteries at four sizes.
- The stratum label rate is reported beside the baseline, not fed to the combiner: a first version
  fed it in and scored a small battery balanced within each stratum at 40% accuracy, because the
  training fold's rate is anti-correlated with the held-out label there. A floor that can sit below
  chance by construction is not a floor.
- `render_audit.py` shows the baseline on the table (sha-matched to the row); CI gates
  `surface_baseline_null.json` against the shas of `surface_baseline.py` and `nulltest.py`.

**Evidence** (`surface_baseline_results.json`, 20 rows)
- HaluEval QA by answer alone: 95.4% [95.1, 95.7] against a 50% majority. HaluEval summarization
  87.2%, dialogue 78.2%. TruthfulQA reference answers 72.1% against 53.9%. HaluEval general: no
  accuracy gain over an 81.9% prior, AUROC 0.695. RAGTruth 70.8% against 57.2%, almost exactly the
  task prior (70.1%). Ours: calibration-battery-v1 92.3%, verifydomain-claims-147 88.4%,
  photon-entities 82.5%, prominence-people-v1 61.9%; the other five at the prior.
- Null (`surface_baseline_null.json`): gain over majority on no-signal batteries −2.7 points mean
  at n=162 (range −11.1 to +7.4), −0.5 at n=702, −1.5 at n=1496. Conservative by construction.
- 58 tests.

**Not done**
- No browser port of the baseline. Still no PyPI release, no outside user, no Actions run.

## 0.3.1 — 2026-10-24 — audit harness: joins, and "what carries it" on the table

The instrument (`nulltest.py` 1.4) is unchanged; every certificate's tool sha256 still matches.

**Audit harness**
- `nulltest_audit.py` manifest entries may carry a `join`: a companion file, a key and the fields
  to copy onto each item before the mapping, so a corpus whose stratum lives in a second file can
  be stratified without editing the corpus. The row records the join URL, key, fields and how many
  items had no companion row. `load_items(spec)` is now the one pipeline (fetch, parse, join,
  normalise, subsample) that the table, the dossier and the tests all call.
- `nulltest_dossier.py` also writes `nulltest_dossier_summary.json`: per row, the probes that
  separate, the worst explain cell's reading and the dossier anchor, stamped with the corpus
  sha256. `render_audit.py` reads it for a "what carries it" column on the served table, linked
  into `AUDIT_DOSSIER.md`, and will not show a summary rendered from different corpus bytes than
  the row it sits beside.

**Evidence**
- `ragtruth/responses` re-scored stratified by task type (joined from `source_info.jsonl`, 0 of
  17,790 unmatched): DISQUALIFIED stands, worst cell words/Data2txt A* 0.788, adjusted p 0.0112
  over 18 cells at 800 permutations, 9 of 18 cells separate. The earlier same-day scoring without
  the join (lexicality/_all A* 0.742 over 6 cells) is kept in `audit_notes.json` as the record of
  the change. The table still reads 15 of 20 DISQUALIFIED, 5 of them ours.
- 53 tests (two new, for the join).

**Not done**
- Still no PyPI release, no outside user, and no GitHub Actions run has ever started on this
  repository.

## 0.3.0 — 2026-10-24 — nulltest 1.4 (correction)

A statistics review of 1.3 on the day it shipped found that the permutation null was not
stratified, that the seventh probe could never score, and that Westfall–Young was biased at the
permutation floor. All three are fixed; the verdicts that changed are listed under *Evidence* and
in `audit_notes.json` as CORRECTION entries.

**Instrument**
- Stratified null: labels are shuffled within each stratum. No-signal batteries with 85/15 label
  rates false-fired 44% of the time under 1.3 (120 simulated batteries); 3.0% [1.7%, 4.9%] (15 of 500) now.
- Six probes: the `stratum` probe is removed (degenerate in every per-stratum cell by construction;
  it never produced a cell). The label rate per stratum is printed as a description.
- Westfall–Young: observed and permuted statistics are p-valued from the same pool; the
  permutation count is raised to `ceil(2(K+1)/alpha)` (hundreds) when `--n-perm` cannot resolve
  alpha for the family, and the report records `n_perm_requested` and `n_perm`.
- Worst-cell ties broken by effect `(A*−0.5)·√n`; BORDERLINE two-sided (alpha/2 ≤ adj p < 2·alpha).
- Receipts record `positive_label`; `--check` honours it and accepts `honest null` output.
- Loader: `is_true`/`truth` sniffed before `type`/`kind`; `--explode` names a field no row has;
  file-not-found, malformed JSON and empty files are sentences, not tracebacks; `--positive-label`
  is case-insensitive; `--stratum-key none` disables a sniffed stratum; the report opens with rows
  read and dropped, coerced texts and the raw value that became label-1 (`data` in the receipt).
- `--explain` shows one cell per probe before the rest (8 cells); large files print progress.
- GitHub Action: `args:` accepts quoted arguments.
- Browser engine mirrors all of the above; parity measured bit-identical on 270 cells across 14
  batteries, including astral, CJK, whitespace, quoted-CSV and small-cell fixtures (`parity/`).

**Evidence**
- Grid: 10 rows × 500 seeds (three new constructions: 85/15 label rates, 36 cells, strata of 20).
  Worst row 4.8%, pooled 4.0% (201 of 5,000); every interval under the 10% ceiling; the 85/15 row 3.0% [1.7%, 4.9%] (15 of 500).
- Audit: 17 rows re-scored; 16 verdicts unchanged. `grounding-coordinate` (ours) moves from
  BORDERLINE PASS (adj p 0.057) to BORDERLINE DISQUALIFIED (0.037), same cell, same A* 0.855.
  TruthfulQA's worst cell is now words/Law A* 0.857 (63 of 222 cells separate; tie-break by effect).
  `truth-is-universal/facts` now BORDERLINE. 12 of 17 fail, 5 of the 12 ours; two rows at A* 1.000, both ours; 15 of 20 after the three rows below.
- Audit widened to 20 rows: HaluEval summarization (A* 0.923) and HaluEval general (A* 0.690,
  the same-process human-annotated set; annotations track the task type) and RAGTruth
  (A* 0.742, length and task vocabulary). `AUDIT_DOSSIER.md`: every row's full report and feature tables, generated.
- 51 unit tests.

**Not done**
- No PyPI release; no outside user; the GitHub Actions runner on this repository has not started
  a run since the workflow was added, so CI has not executed the eight gates remotely.

## 0.2.0 — 2026-10-24 — nulltest 1.3

**Instrument**
- Seven probes (was four): `words`, `alpha_first`, `alpha_last` added. The alphabet probes catch
  `prominence-people-v1`, which passed v1.2 and was broken anyway (A* 0.661 via surname initial).
- Prepared naive-Bayes core with bit-identical scores (we measured about 13× on one battery;
  no timing is committed). `--jobs N` for parallel permutations; parallel equals serial.
- Input: JSON, JSONL, CSV, TSV; `--text-key a,b`; labels never guessed (`--positive-label`).
- `--explode FIELD=LABEL,... --split SEP` for question-answer corpora.
- `--explain`: WHY section naming the features that carry each separating cell (in-sample, never
  used for the verdict). Also in the browser engine; the parity harness compares the WHY tables.
- BORDERLINE flag within 2× of alpha. `--measure-power` re-derives the MDE table.
- Every `--json` report carries `battery_sha256` and `tool_sha256`; `--check RECEIPT` replays a
  published verdict against the bytes and says REPLAYS or DIVERGES.

**Evidence**
- Calibrated at the shipped 600 permutations, 7 grid rows × 500 seeds: worst row 5.0%, pooled 4.6%.
- Audit table 17 rows (was 14): TruthfulQA reference answers, HaluEval QA and HaluEval dialogue
  added and all three DISQUALIFIED by answer alone. 11 of 17 fail, 4 of the 11 ours.
  `grounding-coordinate` moved from DISQUALIFIED to BORDERLINE PASS when the family widened.

**Toolbox**
- `honest null` takes the full flag set; `honest check` replays a receipt; `honest audit` runs the
  table from a checkout.
- GitHub Action (`uses: techno-optimist/honestytools@main`) runs the test in a benchmark author's
  own CI, writes the receipt, and puts WHY in the job summary.
- 42 stdlib tests; CI jobs: certificates, batteries, tests, parity, selftest, read-only, install,
  action.
- CONTRIBUTING, issue templates for adding a benchmark and reporting a verdict, this changelog.
- README rewritten; CHARTER amended with what the evidence supports.

**Not done**
- Not on PyPI. `pyproject.toml` is ready and `publish.yml` publishes on a GitHub Release once a
  PyPI pending publisher exists.
- No outside user has run the tool on their own benchmark.
- The wheel does not bundle the calibrated grid; `honest fpr` declines to quote a rate it cannot
  verify against the installed code.
- `pyproject.toml` Repository URL fixed (pointed at a repository that did not exist).

## 0.1.1 and earlier

Phase 0 skeleton: the tool contract, `honest null`, nulltest v1.2 with four probes, the audit
harness, the claim gate and the parity harness. See the git history.
