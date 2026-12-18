#!/usr/bin/env python3
"""verify_pkg.py — offline validation of a rebuilt ALLUPD-NAVI.pkg.

Usage:
  python3 verify_pkg.py --pkg NEW.pkg [--orig OLD.pkg] [--orig-json ANALYSIS.json]
                        [--crc] [--quiet]

Checks (hard failures exit 1; warnings never fail):
  - HU parse gates on header_size (§6.2: != 0, >= 116, < file size)
  - 'TIFF' tag, aes/rsa key indices reported
  - structure parses; entry offsets/sizes inside the file; data region does
    not overlap and starts at/after header_size
  - HASHLISTEX format: record size 160, flags 0x8000, reserved bytes zero,
    records start at the hsz field, size consistent
  - --crc: real CRC-32 per entry vs HASHLISTEX record
    (OK / SENTINEL / MISMATCH / NO_RECORD)
  - --orig / --orig-json: diff vs the original (entries added/removed, sizes
    and record CRCs changed)

Stdlib only. The package is never modified.
"""
import argparse
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pkgfmt import (HDR_AES_KEY_OFF, HDR_RSA_KEY_OFF, HLX_HDR, HLX_NAME,
                    HLX_REC, HLX_SENTINEL, hu_parse_gates,
                    parse_header_region, parse_hashlistex)

CHUNK = 1 << 20


def stream_crc32(f, offset, size):
    f.seek(offset)
    crc = 0
    left = size
    while left > 0:
        chunk = f.read(min(CHUNK, left))
        if not chunk:
            raise IOError("short read at offset %d" % f.tell())
        crc = zlib.crc32(chunk, crc)
        left -= len(chunk)
    return crc & 0xFFFFFFFF


def load_structure(path):
    """Returns (file_size, header_size, groups, fails, warns)."""
    fails, warns = [], []
    file_size = os.path.getsize(path)
    with open(path, "rb") as f:
        probe = f.read(4)
        if len(probe) < 4:
            return file_size, None, None, ["file too small (%d B)" % file_size], warns
        header_size = struct.unpack_from(">I", probe, 0)[0]
        if header_size < 0x60 or header_size > 64 * 1024 * 1024:
            return (file_size, header_size, None,
                    ["implausible header_size %d" % header_size], warns)
        f.seek(0)
        hdr = f.read(header_size)
    ok, reason = hu_parse_gates(header_size, file_size)
    if not ok:
        fails.append("HU gates: " + reason)
    try:
        header_size, groups = parse_header_region(hdr)
    except ValueError as e:
        return file_size, header_size, None, fails + ["header parse: %s" % e], warns
    aes = struct.unpack_from(">I", hdr, HDR_AES_KEY_OFF)[0]
    rsa = struct.unpack_from(">I", hdr, HDR_RSA_KEY_OFF)[0]
    if aes:
        warns.append("aes_key_idx = %d (expected 0)" % aes)
    if rsa:
        warns.append("rsa_key_idx = %d (expected 0 on unsigned builds)" % rsa)
    return file_size, header_size, groups, fails, warns


def collect_entry_map(path):
    """{(group_name, entry_name): (size, crc_record_hex_or_None)} for a valid
    package. Returns (map, fails)."""
    _fs, _hs, groups, fails, _w = load_structure(path)
    if groups is None:
        return None, fails
    hlxCrcs = {}
    with open(path, "rb") as f:
        for g in groups:
            for e in g.entries:
                if e.name == HLX_NAME:
                    f.seek(e.offset)
                    blob = f.read(e.size)
                    try:
                        _h, recs = parse_hashlistex(blob)
                        for rn, rc in recs:
                            hlxCrcs[(g.name, rn)] = rc
                    except ValueError:
                        pass
    m = {}
    for g in groups:
        for e in g.entries:
            rc = hlxCrcs.get((g.name, e.name))
            m[(g.name, e.name)] = (e.size, ("%08x" % rc) if rc is not None else None)
    return m, fails


def main():
    ap = argparse.ArgumentParser(description="offline validation of a rebuilt package")
    ap.add_argument("--pkg", required=True)
    ap.add_argument("--orig", help="original package for a structural diff")
    ap.add_argument("--orig-json", help="analyze_pkg.py JSON of the original")
    ap.add_argument("--crc", action="store_true",
                    help="stream every entry and compare vs HASHLISTEX records")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.pkg):
        sys.exit("error: no such file: %s" % args.pkg)

    def log(msg):
        if not args.quiet:
            print(msg)

    file_size, header_size, groups, fails, warns = load_structure(args.pkg)
    log("file: %s (%d B)  header_size: %s" % (args.pkg, file_size, header_size))
    for w in warns:
        log("warning: %s" % w)
    if groups is None:
        for f_ in fails:
            log("FAIL: %s" % f_)
        sys.exit(1)

    # --- bounds + overlap ------------------------------------------------------
    spans = []
    for g in groups:
        for e in g.entries:
            if e.offset + e.size > file_size:
                fails.append("entry '%s' (%s) exceeds file end: offset %d + size %d > %d"
                             % (e.name, g.name, e.offset, e.size, file_size))
            spans.append((e.offset, e.offset + e.size, "%s/%s" % (g.name, e.name)))
    spans.sort()
    if spans:
        if spans[0][0] < header_size:
            fails.append("data starts at %d < header_size %d" % (spans[0][0], header_size))
        for i in range(1, len(spans)):
            if spans[i][0] < spans[i - 1][1]:
                fails.append("overlap: '%s' starts inside previous entry" % spans[i][2])
        data_end = max(s[1] for s in spans)
        if file_size > data_end:
            warns.append("%d trailing byte(s) after the last entry" % (file_size - data_end))
            log("warning: %d trailing byte(s) after the last entry" % (file_size - data_end))

    # --- HASHLISTEX format + CRCs ----------------------------------------------
    hlxCrcs = {}
    status_counts = {"OK": 0, "SENTINEL": 0, "MISMATCH": 0, "NO_RECORD": 0}
    with open(args.pkg, "rb") as f:
        for g in groups:
            hlxBlob = None
            for e in g.entries:
                if e.name == HLX_NAME:
                    if e.offset + e.size > file_size:
                        fails.append("group '%s' HASHLISTEX exceeds file end" % g.name)
                        continue
                    f.seek(e.offset)
                    hlxBlob = f.read(e.size)
            if hlxBlob is None:
                continue
            try:
                (hsz, count, recsz, flag), recs = parse_hashlistex(hlxBlob)
            except ValueError as ex:
                fails.append("group '%s' HASHLISTEX: %s" % (g.name, ex))
                continue
            if recsz != HLX_REC:
                fails.append("group '%s' HASHLISTEX recsz %d != 160" % (g.name, recsz))
            if flag != 0x8000:
                warns.append("group '%s' HASHLISTEX flags 0x%04x != 0x8000" % (g.name, flag))
            if hsz > HLX_HDR.size and \
                    hlxBlob[HLX_HDR.size:hsz] != b"\x00" * (hsz - HLX_HDR.size):
                warns.append("group '%s' HASHLISTEX reserved bytes not zero" % g.name)
            if len(hlxBlob) != hsz + count * HLX_REC:
                fails.append("group '%s' HASHLISTEX size %d != hsz %d + count %d * %d"
                             % (g.name, len(hlxBlob), hsz, count, HLX_REC))
            entry_names = {e.name for e in g.entries}
            for rname, rcrc in recs:
                hlxCrcs[(g.name, rname)] = rcrc
                if rname not in entry_names:
                    log("warning: group '%s' HASHLISTEX record '%s' has no entry "
                        "(kept as-is)" % (g.name, rname))
            if args.crc:
                for e in g.entries:
                    real = stream_crc32(f, e.offset, e.size)
                    rcrc = hlxCrcs.get((g.name, e.name))
                    if rcrc is None:
                        st = "NO_RECORD"
                    elif rcrc == HLX_SENTINEL:
                        st = "SENTINEL"
                    elif real == rcrc:
                        st = "OK"
                    else:
                        st = "MISMATCH"
                        fails.append("CRC mismatch %s/%s: record %08x != actual %08x"
                                     % (g.name, e.name, rcrc, real))
                    status_counts[st] += 1
                    if not args.quiet and st in ("MISMATCH", "SENTINEL"):
                        log("  %s/%s: %s" % (g.name, e.name, st))

    # --- diff vs original -------------------------------------------------------
    changed = []
    cur_map = {}
    for g in groups:
        for e in g.entries:
            rc = hlxCrcs.get((g.name, e.name))
            cur_map[(g.name, e.name)] = (e.size, ("%08x" % rc) if rc is not None else None)
    orig_map = None
    if args.orig:
        if not os.path.isfile(args.orig):
            sys.exit("error: --orig no such file: %s" % args.orig)
        orig_map, orig_fails = collect_entry_map(args.orig)
        if orig_map is None:
            sys.exit("error: --orig fails validation: %s" % orig_fails)
    elif args.orig_json:
        if not os.path.isfile(args.orig_json):
            sys.exit("error: --orig-json no such file: %s" % args.orig_json)
        with open(args.orig_json, encoding="utf-8") as fjson:
            data = json.load(fjson)
        orig_map = {}
        for g in data.get("groups", []):
            for e in g.get("entries", []):
                orig_map[(g["name"], e["name"])] = (e["size"], e.get("crc_record"))
    if orig_map is not None:
        for key in sorted(set(orig_map) | set(cur_map)):
            o, c = orig_map.get(key), cur_map.get(key)
            if o is None and c is not None:
                changed.append("ADDED   %s/%s size=%d" % (key[0], key[1], c[0]))
            elif c is None and o is not None:
                changed.append("REMOVED %s/%s (was size=%d)" % (key[0], key[1], o[0]))
            elif o is not None and c is not None and o != c:
                changed.append("CHANGED %s/%s: size %s->%s, crc_record %s->%s"
                               % (key[0], key[1], o[0], c[0], o[1], c[1]))

    if args.crc:
        log("CRC status: %d OK / %d SENTINEL / %d MISMATCH / %d NO_RECORD"
            % (status_counts["OK"], status_counts["SENTINEL"],
               status_counts["MISMATCH"], status_counts["NO_RECORD"]))
    if changed:
        log("diff vs original (%d change(s)):" % len(changed))
        for c in changed:
            log("  " + c)
    for f_ in fails:
        log("FAIL: %s" % f_)
    if fails:
        log("RESULT: FAIL (%d)" % len(fails))
        sys.exit(1)
    log("RESULT: PASS")
    sys.exit(0)


if __name__ == "__main__":
    main()