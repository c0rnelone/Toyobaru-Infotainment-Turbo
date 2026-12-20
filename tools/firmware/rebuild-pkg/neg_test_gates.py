#!/usr/bin/env python3
"""neg_test_gates.py — negative controls for the HU package-parse gates.

Replicates the three rejections of rpanz_fileope_read_updatepackage (guide
§6.2) on synthetic packages, plus the KEY_REVOKE name-matcher semantics
(§5). Runs fully offline on a generated fixture — no firmware corpus needed.

Usage:
  python3 neg_test_gates.py [--keep]

Exit 0 when every case behaves as documented, 1 otherwise.
"""
import argparse
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixture import build_fixture
from pkgfmt import HDR_SIZE_OFF, hu_parse_gates, is_key_revoke_name

CASES = []


def check(name, expected, actual):
    CASES.append((name, expected, actual))


def patch_header_size(path, value):
    with open(path, "rb+") as f:
        f.seek(HDR_SIZE_OFF)
        f.write(struct.pack(">I", value))


def main():
    ap = argparse.ArgumentParser(description="negative controls for the HU package-parse gates")
    ap.add_argument("--keep", action="store_true", help="keep the temp dir")
    args = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="rebuild-neg-")
    try:
        # --- the three HU parse gates (§6.2) -----------------------------------
        base = os.path.join(tmp, "fixture.pkg")
        facts = build_fixture(base)
        fsize = os.path.getsize(base)

        # case 1: header_size == 0 -> REJECTED (gate 1)
        p = os.path.join(tmp, "hs0.pkg")
        with open(base, "rb") as fi, open(p, "wb") as fo:
            fo.write(fi.read())
        patch_header_size(p, 0)
        ok, reason = hu_parse_gates(struct.unpack_from(">I", open(p, "rb").read(4), 0)[0],
                                    os.path.getsize(p))
        check("header_size=0 rejected (gate1)", False, ok)
        check("gate1 reason", True, reason.startswith("gate1"))

        # case 2: header_size = 100 (< 116) -> REJECTED (gate 2)
        p = os.path.join(tmp, "hs100.pkg")
        with open(base, "rb") as fi, open(p, "wb") as fo:
            fo.write(fi.read())
        patch_header_size(p, 100)
        hs = struct.unpack_from(">I", open(p, "rb").read(4), 0)[0]
        ok, reason = hu_parse_gates(hs, os.path.getsize(p))
        check("header_size=100 rejected (gate2)", False, ok)
        check("gate2 reason", True, reason.startswith("gate2"))

        # case 3: header_size >= file size -> REJECTED (gate 3)
        p = os.path.join(tmp, "hsbig.pkg")
        with open(base, "rb") as fi, open(p, "wb") as fo:
            fo.write(fi.read())
        patch_header_size(p, os.path.getsize(p))
        hs = struct.unpack_from(">I", open(p, "rb").read(4), 0)[0]
        ok, reason = hu_parse_gates(hs, os.path.getsize(p))
        check("header_size>=file_size rejected (gate3)", False, ok)
        check("gate3 reason", True, reason.startswith("gate3"))

        # case 4: valid control -> ACCEPTED
        ok, reason = hu_parse_gates(facts["header_size"], fsize)
        check("valid fixture accepted", True, ok)
        check("valid reason", "ok", reason)

        # --- KEY_REVOKE name matcher (§5) ---------------------------------------
        check("KEY_REVOKE00000000.DAT detected", True, is_key_revoke_name("KEY_REVOKE00000000.DAT"))
        check("KEY_REVOKEabcdefgh.DAT detected", True, is_key_revoke_name("KEY_REVOKEabcdefgh.DAT"))
        check("len 21 not detected", False, is_key_revoke_name("KEY_REVOKE0000000.DAT"))
        check("len 23 not detected", False, is_key_revoke_name("KEY_REVOKE000000001.DAT"))
        check("wrong prefix not detected", False, is_key_revoke_name("XKEY_REVOKE0000000.DAT"))
        check("suffix not .DAT not detected", False, is_key_revoke_name("KEY_REVOKE00000000.DATX"))
        check("dot-first not detected", False, is_key_revoke_name(".KEY_REVOKE00001.DAT"))
    finally:
        if not args.keep:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)

    failed = 0
    for name, expected, actual in CASES:
        mark = "ok" if actual == expected else "FAIL"
        if actual != expected:
            failed += 1
        print("  [%s] %s (expected %r, got %r)" % (mark, name, expected, actual))
    total = len(CASES)
    print("=== %d ok, %d failures ===" % (total - failed, failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()