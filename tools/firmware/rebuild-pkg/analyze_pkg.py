#!/usr/bin/env python3
"""analyze_pkg.py — parse an ALLUPD-NAVI.pkg and report structure + HU gates.

Usage:
  python3 analyze_pkg.py --pkg /path/ALLUPD-NAVI.pkg [--json out.json] [--crc]

Structure mode (default) reads only the header region: fast even on multi-GB
packages. With --crc every entry payload is streamed and its real CRC-32
compared against the group's HASHLISTEX record (sentinel 0xffffffff entries are
reported as SENTINEL; entries without a record are NO_RECORD — the HASHLISTEX
files themselves are expected to be NO_RECORD).

Output: human summary + optional JSON (pkg_analysis.json compatible shape:
file, size, header_size, gates, groups/entries with sizes, offsets, CRC records
and optional real CRCs). Stdlib only. The package itself is never modified.
"""
import argparse
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pkgfmt import (HDR_SIZE_OFF, HDR_AES_KEY_OFF, HDR_RSA_KEY_OFF, HLX_NAME,
                    HLX_SENTINEL, hu_parse_gates, is_key_revoke_name,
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


def main():
    ap = argparse.ArgumentParser(description="parse an ALLUPD-NAVI.pkg: structure, HU gates, CRCs")
    ap.add_argument("--pkg", required=True, help="input ALLUPD-NAVI.pkg path")
    ap.add_argument("--json", help="write the analysis as JSON to this path")
    ap.add_argument("--crc", action="store_true",
                    help="stream every entry and compare real CRC-32 vs HASHLISTEX")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.pkg):
        sys.exit("error: no such file: %s" % args.pkg)
    file_size = os.path.getsize(args.pkg)

    with open(args.pkg, "rb") as f:
        probe = f.read(4)
        if len(probe) < 4:
            sys.exit("error: file too small (%d B)" % file_size)
        header_size = struct.unpack_from(">I", probe, 0)[0]
        if header_size < 0x60 or header_size > 64 * 1024 * 1024:
            sys.exit("error: implausible header_size %d" % header_size)
        f.seek(0)
        hdr = f.read(header_size)

    try:
        header_size, groups = parse_header_region(hdr)
    except ValueError as e:
        sys.exit("error: header parse failed: %s" % e)

    ok, reason = hu_parse_gates(header_size, file_size)

    aes = struct.unpack_from(">I", hdr, HDR_AES_KEY_OFF)[0]
    rsa = struct.unpack_from(">I", hdr, HDR_RSA_KEY_OFF)[0]

    sign_files = []
    key_revoke = []
    data_end = 0
    out_groups = []
    with open(args.pkg, "rb") as f:
        for g in groups:
            hlxBlob = None
            hlxCrcs = {}
            for e in g.entries:
                if e.name == HLX_NAME:
                    f.seek(e.offset)
                    hlxBlob = f.read(e.size)
            if hlxBlob is not None:
                try:
                    _hdrinfo, recs = parse_hashlistex(hlxBlob)
                    hlxCrcs = dict(recs)
                except ValueError as ex:
                    print("warning: group '%s' HASHLISTEX unparsable: %s"
                          % (g.name, ex), file=sys.stderr)
            g_out = {"name": g.name, "version": g.version, "offset": g.goff,
                     "has_hashlistex": hlxBlob is not None, "entries": []}
            for e in g.entries:
                data_end = max(data_end, e.offset + e.size)
                if e.name.endswith(".sign"):
                    sign_files.append(e.name)
                if is_key_revoke_name(e.name):
                    key_revoke.append(e.name)
                rec_crc = hlxCrcs.get(e.name)
                ent = {"name": e.name, "type": e.etype, "size": e.size,
                       "offset": e.offset,
                       "crc_record": ("%08x" % rec_crc) if rec_crc is not None else None}
                if args.crc:
                    real = stream_crc32(f, e.offset, e.size)
                    ent["crc_actual"] = "%08x" % real
                    if rec_crc is None:
                        ent["status"] = "NO_RECORD"
                    elif rec_crc == HLX_SENTINEL:
                        ent["status"] = "SENTINEL"
                    elif real == rec_crc:
                        ent["status"] = "OK"
                    else:
                        ent["status"] = "MISMATCH"
                g_out["entries"].append(ent)
            g_out["hashlistex_records"] = sorted(hlxCrcs.keys())
            out_groups.append(g_out)

    trailing = file_size - data_end
    result = {
        "file": args.pkg,
        "size": file_size,
        "header_size": header_size,
        "aes_key_idx": aes,
        "rsa_key_idx": rsa,
        "gates": {"ok": ok, "reason": reason},
        "groups": out_groups,
        "sign_files": sign_files,
        "key_revoke_entries": key_revoke,
        "data_span_end": data_end,
        "trailing_bytes": trailing,
    }

    if not args.quiet:
        print("file: %s (%d B)" % (args.pkg, file_size))
        print("header_size: %d (0x%x)  groups: %d  aes=%d rsa=%d"
              % (header_size, header_size, len(groups), aes, rsa))
        print("HU parse gates (§6.2): %s" % ("PASS" if ok else "FAIL — " + reason))
        for g in out_groups:
            print("  group '%s' version='%s' entries=%d hashlistex=%s"
                  % (g["name"], g["version"], len(g["entries"]),
                     "yes (%d records)" % len(g["hashlistex_records"])
                     if g["has_hashlistex"] else "no"))
            for e in g["entries"]:
                extra = ""
                if args.crc:
                    extra = "  crc_rec=%s crc_real=%s -> %s" % (
                        e["crc_record"], e.get("crc_actual"), e["status"])
                print("    %-28s size=%-12d offset=%-12d%s"
                      % (e["name"], e["size"], e["offset"], extra))
        print("sign files: %d %s" % (len(sign_files), sign_files if len(sign_files) <= 6 else ""))
        if key_revoke:
            print("KEY_REVOKE entries: %s" % key_revoke)
        print("data span ends at %d; file size %d; trailing %d B"
              % (data_end, file_size, trailing))
        if trailing:
            print("warning: %d trailing byte(s) after the last entry — rebuild "
                  "preserves them verbatim at the end" % trailing)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fjson:
            json.dump(result, fjson, indent=1)
        if not args.quiet:
            print("JSON written: %s" % args.json)

    sys.exit(0)


if __name__ == "__main__":
    main()