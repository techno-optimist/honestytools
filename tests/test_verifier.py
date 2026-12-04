# SPDX-License-Identifier: Apache-2.0
"""verifier/ mirror: the bytes match SOURCE.sha256; the RFC 6962 log primitives work (stdlib only);
with `cryptography` installed, the two real fixtures verify offline, a one-byte edit fails, an
unpinned key fails, the shipped selftests pass, and the signed genesis checkpoint and its Rekor
anchor verify under the key published in keys/."""
import copy, hashlib, importlib, json, os, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VDIR = os.path.join(ROOT, "verifier")
FIX = os.path.join(ROOT, "tests", "fixtures", "verifier")
try:
    import cryptography  # noqa: F401
    HAVE_CRYPTO = True
except Exception:
    HAVE_CRYPTO = False
try:
    import sympy  # noqa: F401
    HAVE_SYMPY = True
except Exception:
    HAVE_SYMPY = False

# leaf hashes recorded when the fixtures were fetched from www.honesty.tools on 2026-10-26
LEAVES = {"read_db8f162c66c3.json": "823b89a90ed6b734d7b7962019c063b9bd6942f7e54db69f92de8b81fadbce2f",
          "cert_ad55072b6a30.json": "27b52ff512f562a1580cd085e9bc890aa33a70a812f3fe47be9247b764d3e1fb"}


def _imp(name):
    if VDIR not in sys.path:
        sys.path.insert(0, VDIR)
    return importlib.import_module(name)


def _run(*args):
    return subprocess.run([sys.executable] + list(args), cwd=VDIR, capture_output=True, text=True, timeout=300)


class Manifest(unittest.TestCase):
    def test_bytes_match_source_manifest(self):
        with open(os.path.join(VDIR, "SOURCE.sha256")) as f:
            lines = [l.split() for l in f if l.strip()]
        self.assertGreaterEqual(len(lines), 3)
        for digest, name in lines:
            with open(os.path.join(VDIR, name), "rb") as g:
                self.assertEqual(hashlib.sha256(g.read()).hexdigest(), digest, name)


class MerkleLog(unittest.TestCase):
    def setUp(self):
        self.t = _imp("transparency_log")
        self.leaves = [hashlib.sha256(b"leaf-%d" % i).digest() for i in range(13)]

    def test_inclusion_all_and_forged(self):
        t, L = self.t, self.leaves
        root = t.merkle_root(L)
        for i in range(len(L)):
            self.assertTrue(t.verify_inclusion(L[i], i, len(L), t.inclusion_proof(i, L), root))
        self.assertFalse(t.verify_inclusion(b"x" * 32, 4, len(L), t.inclusion_proof(4, L), root))

    def test_consistency_and_rewrite(self):
        t, L = self.t, self.leaves
        root = t.merkle_root(L)
        for m in range(1, len(L)):
            self.assertTrue(t.verify_consistency(m, len(L), t.consistency_proof(m, L), t.merkle_root(L[:m]), root))
        rewritten = L[:3] + [b"y" * 32] + L[4:]
        self.assertFalse(t.verify_consistency(6, len(L), t.consistency_proof(6, L), t.merkle_root(L[:6]),
                                              t.merkle_root(rewritten)))

    def test_rfc6962_small_tree(self):
        # RFC 6962 2.1: MTH({}) = SHA-256(), MTH({d0}) = SHA-256(0x00 || d0), MTH(D[2]) = SHA-256(0x01 || l || r)
        t = self.t
        h = lambda b: hashlib.sha256(b).digest()
        self.assertEqual(t.merkle_root([]), h(b""))
        self.assertEqual(t.merkle_root([b"a"]), h(b"\x00a"))
        self.assertEqual(t.merkle_root([b"a", b"b"]), h(b"\x01" + h(b"\x00a") + h(b"\x00b")))


@unittest.skipUnless(HAVE_CRYPTO, "needs `cryptography` (pip install cryptography)")
class Receipts(unittest.TestCase):
    def setUp(self):
        self.v = _imp("aperture_verify")

    def _obj(self, name):
        return self.v._load(os.path.join(FIX, name))

    def test_fixtures_verify_offline(self):
        for name, leaf in LEAVES.items():
            rep = self.v.verify_receipt(self._obj(name))
            self.assertTrue(rep["ok"], name)
            self.assertEqual(rep["leaf"], leaf, name)
            self.assertIn(rep["key"], self.v.PINNED_KEYS)

    def test_one_byte_edit_fails(self):
        for name in LEAVES:
            o = copy.deepcopy(self._obj(name))
            k = next(k for k, val in o.items() if isinstance(val, str) and k not in ("id",))
            o[k] = o[k] + " "
            with self.assertRaises(self.v.VerifyError):
                self.v.verify_receipt(o)

    def test_unpinned_key_fails(self):
        o = self._obj("read_db8f162c66c3.json")
        with self.assertRaises(self.v.VerifyError):
            self.v.verify_receipt(o, pinned={"AAAA": "not-the-key"})

    def test_cli_verify_exit_codes(self):
        self.assertEqual(_run("aperture_verify.py", "verify", os.path.join(FIX, "read_db8f162c66c3.json")).returncode, 0)

    def test_selftests(self):
        for f in ("aperture_verify.py", "transparency_log.py"):
            r = _run(f, "selftest")
            self.assertEqual(r.returncode, 0, f + r.stdout[-400:] + r.stderr[-400:])

    @unittest.skipUnless(HAVE_SYMPY, "aperture_witness math cell needs sympy (56/58 without it)")
    def test_witness_selftest(self):
        r = _run("aperture_witness.py", "selftest")
        self.assertEqual(r.returncode, 0, r.stdout[-800:])


@unittest.skipUnless(HAVE_CRYPTO, "needs `cryptography` (pip install cryptography)")
class Anchor(unittest.TestCase):
    """The genesis checkpoint verifies under the pinned receipt-log key, its leaves rebuild the root,
    the Rekor v2 entry anchors it, and the key in keys/ is the one the verifier pins."""
    def setUp(self):
        self.t = _imp("transparency_log")
        self.note = open(os.path.join(VDIR, "log", "checkpoints", "22")).read()
        self.entry = json.load(open(os.path.join(VDIR, "log", "rekor-entry-0.json")))

    def test_keys_dir_matches_pin(self):
        vk = open(os.path.join(ROOT, "keys", "receipt-log.vkey")).read().strip()
        self.assertEqual(list(self.t.PINNED_LOG_VKEYS), [vk])
        pub = json.load(open(os.path.join(ROOT, "keys", "receipt-log.pub.json")))
        self.assertEqual(pub["vkey"], vk)
        _, _, raw = self.t.parse_vkey(vk)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), pub["fingerprint_sha256_raw"])

    def test_checkpoint_and_leaves(self):
        cp = self.t.verify_checkpoint(self.note)
        self.assertEqual((cp["tree_size"], cp["root"]),
                         (22, "890d25bd770f265415256a5fda48013a25ff78fc543711e2785376ad05c8ae71"))
        r = _run("transparency_log.py", "verify-checkpoint", "log/checkpoints/22", "log/leaves.jsonl")
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-400:])

    def test_rekor_anchor(self):
        rep = self.t.verify_rekor_anchor(self.note, self.entry)
        self.assertEqual(rep["rekor"]["log_index"], 171316570)

    def test_tampered_checkpoint_fails(self):
        bad = self.note.replace("\n22\n", "\n23\n", 1)
        self.assertNotEqual(bad, self.note)
        with self.assertRaises(Exception):
            self.t.verify_checkpoint(bad)
        e = copy.deepcopy(self.entry)
        e["logIndex"] = str(int(e["logIndex"]) + 1)
        with self.assertRaises(Exception):
            self.t.verify_rekor_anchor(self.note, e)


    def test_checkpoint_23_consistency_and_all_23_leaves(self):
        c23 = open(os.path.join(VDIR, "log", "checkpoints", "23")).read()
        cp = self.t.verify_checkpoint(c23)
        self.assertEqual((cp["tree_size"], cp["root"]),
                         (23, "97d2ecae83e6e9b2c06fb0f87110b277f5e8a216c07658d988222c57b8c5d72b"))
        self.assertEqual(c23, open(os.path.join(VDIR, "log", "checkpoint")).read())
        r = _run("transparency_log.py", "verify-checkpoint", "log/checkpoint", "log/leaves.jsonl")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        e1 = json.load(open(os.path.join(VDIR, "log", "rekor-entry-1.json")))
        self.assertEqual(self.t.verify_rekor_anchor(c23, e1)["rekor"]["log_index"], 171750012)
        proof = json.load(open(os.path.join(VDIR, "log", "proofs", "consistency-22-23.json")))
        self.assertTrue(self.t.verify_consistency_file(self.note, c23, proof)["ok"])
        manifest = json.load(open(os.path.join(VDIR, "log", "leaves_manifest.json")))
        leaves = self.t.TransparencyLog(os.path.join(VDIR, "log", "leaves.jsonl")).leaves
        self.assertEqual(len(leaves), 23)
        self.assertEqual(len(manifest["entries"]), 23)
        self.assertEqual(manifest["entries"][22]["id"], "goodfire-sdxl-7446")

    def test_cosignatures_22_and_23_and_strict_gauntlet(self):
        import base64, shutil, tempfile
        r22 = _run("verify_cosignatures.py", "log/cosigned/22")
        self.assertEqual(r22.returncode, 0, r22.stdout + r22.stderr)
        r23 = _run("verify_cosignatures.py", "log/cosigned/23")
        self.assertEqual(r23.returncode, 0, r23.stdout + r23.stderr)
        self.assertIn("rgdd.se/poc-witness co-signed", r23.stdout)
        self.assertIn("markovianprotocol.com/witness co-signed", r23.stdout)
        rc = _run("tests/test_consistency.py")
        self.assertEqual(rc.returncode, 0, rc.stdout + rc.stderr)

        # Also verify verify_cosignatures.py rejects non-canonical b64 and stray chars
        orig = open(os.path.join(VDIR, "log", "cosigned", "23"), encoding="utf-8").read()
        body, sigs = orig.split("\n\n", 1)
        lines = sigs.splitlines()
        alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "log", "cosigned"))
            os.makedirs(os.path.join(d, "log", "checkpoints"))
            shutil.copy(os.path.join(VDIR, "log", "witnesses.txt"), os.path.join(d, "log", "witnesses.txt"))
            shutil.copy(os.path.join(VDIR, "log", "checkpoints", "23"), os.path.join(d, "log", "checkpoints", "23"))
            for idx in range(3):
                parts = lines[idx].split(" ")
                pad = len(parts[2]) - len(parts[2].rstrip("="))
                pos = len(parts[2]) - pad - 1
                nc = parts[2][:pos] + alpha[alpha.index(parts[2][pos]) ^ 1] + parts[2][pos + 1:]
                for tag, bad_sig in (("nc", nc), ("stray", "#!" + parts[2][:8] + "*" + parts[2][8:])):
                    mut = list(lines)
                    mut[idx] = " ".join(parts[:2] + [bad_sig])
                    fp = os.path.join(d, "log", "cosigned", f"23_{idx}_{tag}")
                    with open(fp, "w", encoding="utf-8") as fh:
                        fh.write(body + "\n\n" + "\n".join(mut) + "\n")
                    rr = _run("verify_cosignatures.py", fp)
                    self.assertEqual(rr.returncode, 1, (idx, tag, rr.stdout, rr.stderr))



class RepeatedNames(unittest.TestCase):
    """P137: a repeated JSON member name is rejected at any nesting depth; originals still load."""

    def setUp(self):
        self.v = _imp("aperture_verify")

    def _dup_text(self, first_key, first_val="ALTERED"):
        raw = open(os.path.join(FIX, "read_db8f162c66c3.json"), encoding="utf-8").read()
        token = json.dumps(first_key)
        idx = raw.find(token)
        self.assertGreaterEqual(idx, 0, "key %r not in fixture text" % first_key)
        return raw[:idx] + token + ":" + json.dumps(first_val) + "," + raw[idx:]

    def test_loads_rejects_top_level_and_nested_fixture(self):
        with self.assertRaises(self.v.VerifyError) as cm:
            self.v.loads(open(os.path.join(FIX, "duplicate_name.json"), encoding="utf-8").read())
        self.assertIn("REPEATED NAME advice", str(cm.exception))
        with self.assertRaises(self.v.VerifyError) as cm:
            self.v.loads(open(os.path.join(FIX, "duplicate_name_nested.json"), encoding="utf-8").read())
        self.assertIn("REPEATED NAME pub", str(cm.exception))

    def test_load_file_and_cli_reject_duplicate_on_real_receipt_text(self):
        # D1: altered first copy of a signed field; last-wins would still have verified.
        text = self._dup_text("advice")
        with self.assertRaises(self.v.VerifyError) as cm:
            self.v.loads(text)
        self.assertIn("REPEATED NAME advice", str(cm.exception))
        path = os.path.join(FIX, "duplicate_name_altered_first.json")
        open(path, "w", encoding="utf-8").write(text)
        try:
            r = _run("aperture_verify.py", "verify", path)
        finally:
            if os.path.exists(path):
                os.remove(path)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("REPEATED NAME advice", r.stdout + r.stderr)
        self.assertIn("NOT VERIFIED", r.stdout)
        self.assertNotIn("unaltered", r.stdout)

    def test_nested_signature_pub_and_whole_signature_block(self):
        raw = open(os.path.join(FIX, "read_db8f162c66c3.json"), encoding="utf-8").read()
        sig_at = raw.find('"signature"')
        pub_at = raw.find('"pub"', sig_at)
        self.assertGreaterEqual(pub_at, 0)
        text_pub = raw[:pub_at] + '"pub":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",' + raw[pub_at:]
        with self.assertRaises(self.v.VerifyError) as cm:
            self.v.loads(text_pub)
        self.assertIn("REPEATED NAME pub", str(cm.exception))
        text_sig = raw[:sig_at] + '"signature":{"alg":"ed25519","pub":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=","sig":"A"},' + raw[sig_at:]
        with self.assertRaises(self.v.VerifyError) as cm:
            self.v.loads(text_sig)
        self.assertIn("REPEATED NAME signature", str(cm.exception))

    def test_original_fixtures_still_load_and_verify(self):
        if not HAVE_CRYPTO:
            self.skipTest("needs cryptography")
        for name, leaf in LEAVES.items():
            raw = open(os.path.join(FIX, name), encoding="utf-8").read()
            self.v.loads(raw)  # envelope may wrap the receipt; parse must not raise
            obj = self.v._load(os.path.join(FIX, name))
            rep = self.v.verify_receipt(obj)
            self.assertTrue(rep["ok"], name)
            self.assertEqual(rep["leaf"], leaf, name)

    def test_transparency_log_rejects_repeated_name_in_json(self):
        tl = _imp("transparency_log")
        with self.assertRaises(ValueError) as cm:
            tl._loads('{"leaf":"00","leaf":"11"}')
        self.assertIn("REPEATED NAME leaf", str(cm.exception))

    @unittest.skipUnless(__import__("shutil").which("node"), "needs node")
    def test_widget_parseKeepNums_rejects_duplicate_and_accepts_fixture(self):
        widget = os.path.join(ROOT, "verify_widget.js")
        src = open(widget, encoding="utf-8").read()
        start = src.index("function hasIllegalUnicode" if "function hasIllegalUnicode" in src else "function parseKeepNums")
        end = src.index("function canon")
        core = src[start:end]
        js = (
            "const fs = require('fs');\n"
            + core
            + "\nconst cases = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
            + "const out = [];\n"
            + "for (const c of cases) {\n"
            + "  try { parseKeepNums(c.text); out.push({ok: true, reason: null}); }\n"
            + "  catch (e) { out.push({ok: false, reason: (e && e.message) ? e.message : String(e)}); }\n"
            + "}\n"
            + "process.stdout.write(JSON.stringify(out));\n"
        )
        cases = [
            {"text": open(os.path.join(FIX, "read_db8f162c66c3.json"), encoding="utf-8").read()},
            {"text": open(os.path.join(FIX, "duplicate_name.json"), encoding="utf-8").read()},
            {"text": open(os.path.join(FIX, "duplicate_name_nested.json"), encoding="utf-8").read()},
            {"text": self._dup_text("advice")},
        ]
        r = subprocess.run(["node", "-e", js], input=json.dumps(cases), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertTrue(out[0]["ok"], out[0])
        self.assertFalse(out[1]["ok"])
        self.assertIn("REPEATED NAME advice", out[1]["reason"])
        self.assertFalse(out[2]["ok"])
        self.assertIn("REPEATED NAME pub", out[2]["reason"])
        self.assertFalse(out[3]["ok"])
        self.assertIn("REPEATED NAME advice", out[3]["reason"])



class OneText(unittest.TestCase):
    """P163: both engines accept exactly one I-JSON text; NaN and trailing content are refused."""

    def setUp(self):
        self.v = _imp("aperture_verify")

    def _receipts(self):
        out = []
        for name in ("read_db8f162c66c3.json", "cert_ad55072b6a30.json"):
            out.append((name, self.v._load(os.path.join(FIX, name))))
        return out

    def _first_signed_scalar(self, rec):
        for k in sorted(rec):
            if k not in ("id", "signature") and isinstance(rec[k], (str, int, float)) and not isinstance(rec[k], bool):
                return k
        self.fail("no signed scalar")

    def _mutations(self, rec):
        t = json.dumps(rec, ensure_ascii=False)
        alt = dict(rec)
        alt[self._first_signed_scalar(rec)] = "ALTERED"
        sig = dict(rec["signature"])
        sig["nan_note"] = float("nan")
        t4 = dict(rec)
        t4["signature"] = sig
        return {
            "C0": t,
            "T1": t + "\n" + json.dumps(alt, ensure_ascii=False),
            "T2": t + " x",
            "T3": t[:-1] + ';"note":"ALTERED"}',
            "T4": json.dumps(t4, ensure_ascii=False),
            "T5": json.dumps({**rec, "id": "\ud800" + str(rec.get("id", ""))}),
            "T6": "\ufeff" + t,
        }

    def _widget(self, texts):
        widget = os.path.join(ROOT, "verify_widget.js")
        src = open(widget, encoding="utf-8").read()
        start = src.index("function hasIllegalUnicode") if "function hasIllegalUnicode" in src else src.index("function parseKeepNums")
        end = src.index("function canon")
        core = src[start:end]
        js = (
            "const fs = require('fs');\n"
            + core
            + "\nconst cases = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
            + "const out = [];\n"
            + "for (const c of cases) {\n"
            + "  try { parseKeepNums(c); out.push({ok: true, reason: null}); }\n"
            + "  catch (e) { out.push({ok: false, reason: (e && e.message) ? e.message : String(e)}); }\n"
            + "}\n"
            + "process.stdout.write(JSON.stringify(out));\n"
        )
        r = subprocess.run(["node", "-e", js], input=json.dumps(texts), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_originals_still_verify_and_mutations_are_rejected(self):
        for name, rec in self._receipts():
            ms = self._mutations(rec)
            obj = self.v.loads(ms["C0"])
            if HAVE_CRYPTO:
                self.assertTrue(self.v.verify_receipt(obj)["ok"], name)
            for tag in ("T1", "T2", "T3", "T4", "T5", "T6"):
                with self.assertRaises(self.v.VerifyError) as cm:
                    self.v.loads(ms[tag])
                msg = str(cm.exception)
                self.assertIn("not one I-JSON text", msg, (name, tag, msg))

    def test_cli_prints_not_verified_without_a_traceback(self):
        rec = self._receipts()[0][1]
        ms = self._mutations(rec)
        for tag, text in ms.items():
            path = os.path.join(FIX, "p163_%s.json" % tag)
            with open(path, "w", encoding="utf-8", errors="surrogatepass") as fh:
                fh.write(text)
            try:
                r = _run("aperture_verify.py", "verify", path)
            finally:
                if os.path.exists(path):
                    os.remove(path)
            blob = r.stdout + r.stderr
            if tag == "C0":
                self.assertEqual(r.returncode, 0, blob)
                self.assertIn("VERIFIED", r.stdout)
                self.assertNotIn("NOT VERIFIED", r.stdout)
            else:
                self.assertEqual(r.returncode, 1, blob)
                self.assertIn("NOT VERIFIED", r.stdout)
                self.assertIn("not one I-JSON text", blob)
                self.assertNotIn("Traceback", blob)

    def test_transparency_log_uses_the_same_input_rule(self):
        tl = _imp("transparency_log")
        rec = self._receipts()[0][1]
        ms = self._mutations(rec)
        tl._loads(ms["C0"])
        for tag in ("T1", "T2", "T3", "T4", "T5", "T6"):
            with self.assertRaises(ValueError) as cm:
                tl._loads(ms[tag])
            self.assertIn("not one I-JSON text", str(cm.exception), tag)

    def test_standalone_nan_and_trailing_text(self):
        with self.assertRaises(self.v.VerifyError) as cm:
            self.v.loads('{"a": 1, "b": NaN}')
        self.assertIn("NaN", str(cm.exception))
        with self.assertRaises(self.v.VerifyError) as cm:
            self.v.loads('{"a": 1, "b": Infinity}')
        self.assertIn("Infinity", str(cm.exception))
        with self.assertRaises(self.v.VerifyError) as cm:
            self.v.loads('{"a": 1}{"b": 2}')
        self.assertIn("trailing content", str(cm.exception))
        deep = "[" * 129 + "0" + "]" * 129
        with self.assertRaises(self.v.VerifyError) as cm:
            self.v.loads(deep)
        self.assertIn("nesting deeper than 128", str(cm.exception))

    @unittest.skipUnless(__import__("shutil").which("node"), "needs node")
    def test_widget_rejects_the_same_mutations_and_accepts_the_original(self):
        rec = self._receipts()[0][1]
        ms = self._mutations(rec)
        order = ["C0", "T1", "T2", "T3", "T4", "T5", "T6"]
        out = self._widget([ms[k] for k in order])
        self.assertTrue(out[0]["ok"], out[0])
        for tag, row in zip(order[1:], out[1:]):
            self.assertFalse(row["ok"], (tag, row))
            self.assertIn("not one I-JSON text", row["reason"], (tag, row))

    def test_jsontestsuite_n_rejected_and_y_accepted_except_duplicate_keys(self):
        zpath = os.path.join(os.path.dirname(FIX), "json_test_suite_parsing.zip")
        self.assertTrue(os.path.exists(zpath), zpath)
        import zipfile, io
        y_ok = y_fail = n_ok = n_fail = 0
        y_fail_names, n_ok_names = [], []
        with zipfile.ZipFile(zpath) as z:
            for info in z.infolist():
                name = os.path.basename(info.filename)
                if info.is_dir() or not (name.startswith("y_") or name.startswith("n_")):
                    continue
                raw = z.read(info)
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    # a y_ file that is not UTF-8 is not one I-JSON text under this rule
                    if name.startswith("y_"):
                        y_fail += 1
                        y_fail_names.append(name + " (not utf-8)")
                    else:
                        n_fail += 1
                    continue
                try:
                    self.v.loads(text)
                    accepted = True
                except (self.v.VerifyError, UnicodeDecodeError, RecursionError, ValueError):
                    accepted = False
                if name.startswith("y_"):
                    if accepted:
                        y_ok += 1
                    else:
                        y_fail += 1
                        y_fail_names.append(name)
                else:
                    if accepted:
                        n_ok += 1
                        n_ok_names.append(name)
                    else:
                        n_fail += 1
        # I-JSON / P137 / P163: RFC 8259 y_ files that are not one I-JSON text — two
        # duplicate-key files, plus noncharacters and unpaired surrogates.
        expected_y_fail = [
            "y_object_duplicated_key.json",
            "y_object_duplicated_key_and_value.json",
            "y_string_escaped_noncharacter.json",
            "y_string_last_surrogates_1_and_2.json",
            "y_string_nonCharacterInUTF-8_U+10FFFF.json",
            "y_string_nonCharacterInUTF-8_U+FFFF.json",
            "y_string_unicode_U+10FFFE_nonchar.json",
            "y_string_unicode_U+1FFFE_nonchar.json",
            "y_string_unicode_U+FDD0_nonchar.json",
            "y_string_unicode_U+FFFE_nonchar.json",
        ]
        self.assertEqual(sorted(y_fail_names), expected_y_fail)
        self.assertEqual(n_ok, 0, n_ok_names)
        self.assertEqual(n_fail, 188)

    @unittest.skipUnless(__import__("shutil").which("node"), "needs node")
    def test_widget_jsontestsuite_matches_python_on_n_and_y(self):
        zpath = os.path.join(os.path.dirname(FIX), "json_test_suite_parsing.zip")
        import zipfile
        cases, names = [], []
        with zipfile.ZipFile(zpath) as z:
            for info in z.infolist():
                name = os.path.basename(info.filename)
                if info.is_dir() or not (name.startswith("y_") or name.startswith("n_")):
                    continue
                raw = z.read(info)
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    continue
                cases.append(text)
                names.append(name)
        out = self._widget(cases)
        y_fail, n_ok, n_ok_names, y_fail_names = [], [], [], []
        for name, row in zip(names, out):
            if name.startswith("y_"):
                if not row["ok"]:
                    y_fail_names.append(name)
            else:
                if row["ok"]:
                    n_ok_names.append(name)
        expected_y_fail = [
            "y_object_duplicated_key.json",
            "y_object_duplicated_key_and_value.json",
            "y_string_escaped_noncharacter.json",
            "y_string_last_surrogates_1_and_2.json",
            "y_string_nonCharacterInUTF-8_U+10FFFF.json",
            "y_string_nonCharacterInUTF-8_U+FFFF.json",
            "y_string_unicode_U+10FFFE_nonchar.json",
            "y_string_unicode_U+1FFFE_nonchar.json",
            "y_string_unicode_U+FDD0_nonchar.json",
            "y_string_unicode_U+FFFE_nonchar.json",
        ]
        self.assertEqual(sorted(y_fail_names), expected_y_fail)
        self.assertEqual(n_ok_names, [])


if __name__ == "__main__":
    unittest.main()
