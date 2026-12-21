#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
validate_pkg_v2.py  --  validator of the 2-group pkg produced by build_pkg_v2.py.

Checks, on the BUILT pkg and against the ORIGINAL (streaming from the v14 ZIP):
  1. Header: TAG 'TIFF'@0x54; aes_key_idx@0x40 == 0; rsa_key_idx@0x44 == 0.
  2. group_count == 2, expected names (NAVIHVOS, NAVILRFS) in order.
  3. Version of BOTH groups == 'TG7CMM132-980' (13 chars, charset [-0-9A-Z] without I/O/Q).
  4. EXACT size rule: header_size + sum(sizes) == file size,
     and offsets STRICTLY contiguous from header_size (no gaps).
  5. HASHLISTEX per group verified 100%: header (16,count,160,0x8000) and,
     for each record, CRC-32 recomputed over the final content == stored CRC.
     Also: absence of self-reference if the group's original did not have one.
  6. Entries byte-identical to the original except hmvup.sh (md5 per entry). hmvup.sh
     must DIFFER from the original and MATCH hmvup_v8.sh.
  7. Linux_rfs.img: md5 compared against the known index md5 (v14_meta.json);
     if not found in the index, it is compared against the md5 of the re-streamed original.

Run with  python3 -I  (reads the ZIP, untrusted data).

ENVIRONMENT NOTE: it could not be run in the sandbox session where it was written
(ZIP read and python execution were blocked). Run it on the real machine;
its output is saved in validate_run.log.
"""

import argparse
import hashlib
import json
import os
import re
import struct
import sys
import zipfile
import zlib

TAG = b"TIFF"
HDR_SIZE_OFF = 0x00
HDR_AES_KEY_OFF = 0x40
HDR_RSA_KEY_OFF = 0x44
HDR_TAG_OFF = 0x54
HDR_GROUPCOUNT_OFF = 0x58
HDR_GROUPOFFSETS_OFF = 0x5C

GD_NAME_LEN = 0x00
GD_VER_LEN = 0x24
GD_ENTRYCOUNT = 0x48
GD_ENTRY_BASE = 0x4C
ENTRY_SIZE = 152
E_NAME_LEN = 0x00
E_TYPE = 0x84
E_SIZE = 0x88
E_OFFSET = 0x90
NAME_CAP_GROUP = 32
NAME_CAP_ENTRY = 128
VER_CAP = 32

HLX_HDR = struct.Struct(">4H")  # NOTE: the real header occupies 16 B (8 from >4H + 8 reserved); use the file's hsz
HLX_REC = 160
HLX_CRC_OFF = 128

TARGET_VERSION = "TG7CMM132-980"
VERSION_CHARSET = set("-0123456789ABCDEFGHJKLMNPRSTUVWXYZ")
EXPECT_GROUPS = ["NAVIHVOS", "NAVILRFS"]
CHUNK = 1 << 20


class Reporter:
    def __init__(self):
        self.failures = 0
        self.checks = 0

    def ok(self, msg):
        self.checks += 1
        print("  PASS  " + msg)

    def fail(self, msg):
        self.checks += 1
        self.failures += 1
        print("  FAIL  " + msg)

    def expect(self, cond, msg):
        if cond:
            self.ok(msg)
        else:
            self.fail(msg)
        return cond


# -------- pkg source inside the ZIP (seek if STORED, forward if DEFLATE) ----
class ZipPkgSource:
    def __init__(self, zip_path, entry_name):
        self.zf = zipfile.ZipFile(zip_path, "r")
        try:
            self.info = self.zf.getinfo(entry_name)
        except KeyError:
            raise SystemExit("Entry %r is not in %s" % (entry_name, zip_path))
        self.size = self.info.file_size
        self.stored = (self.info.compress_type == zipfile.ZIP_STORED)
        if self.stored:
            self.raw = open(zip_path, "rb")
            self.raw.seek(self.info.header_offset)
            lh = self.raw.read(30)
            n, m = struct.unpack("<HH", lh[26:30])
            self.data_start = self.info.header_offset + 30 + n + m
            self.f = None
        else:
            self.raw = None
            self.f = self.zf.open(self.info, "r")
        self.pos = 0

    def seek(self, off):
        if off == self.pos:
            return
        if self.stored:
            self.raw.seek(self.data_start + off)
            self.pos = off
            return
        if off < self.pos:
            self.f.close()
            self.f = self.zf.open(self.info, "r")
            self.pos = 0
        skip = off - self.pos
        while skip > 0:
            c = self.f.read(min(skip, CHUNK))
            if not c:
                raise EOFError
            skip -= len(c)
            self.pos += len(c)

    def _read(self, n):
        b = self.raw.read(n) if self.stored else self.f.read(n)
        self.pos += len(b)
        return b

    def read_exact(self, off, n):
        self.seek(off)
        out = bytearray()
        while len(out) < n:
            c = self._read(n - len(out))
            if not c:
                raise EOFError
            out += c
        return bytes(out)

    def md5_crc(self, off, n):
        self.seek(off)
        m = hashlib.md5()
        c = 0
        left = n
        while left > 0:
            b = self._read(min(left, CHUNK))
            if not b:
                raise EOFError
            m.update(b)
            c = zlib.crc32(b, c)
            left -= len(b)
        return m.hexdigest(), (c & 0xFFFFFFFF)

    def close(self):
        try:
            if self.f:
                self.f.close()
            if self.raw:
                self.raw.close()
        finally:
            self.zf.close()


# -------- common parsing --------
def read_cstr(buf, base, cap):
    ln = struct.unpack_from(">I", buf, base)[0]
    if ln > cap:
        raise ValueError("cstr len %d>cap %d" % (ln, cap))
    return buf[base + 4: base + 4 + ln].decode("latin-1")


class Entry:
    def __init__(self, name, etype, size, offset):
        self.name = name
        self.etype = etype
        self.size = size
        self.offset = offset


class Group:
    def __init__(self, name, version, entries):
        self.name = name
        self.version = version
        self.entries = entries


def parse_header_bytes(hdr):
    if hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4] != TAG:
        raise SystemExit("TAG 'TIFF' missing @0x54")
    gcount = struct.unpack_from(">I", hdr, HDR_GROUPCOUNT_OFF)[0]
    goffs = list(struct.unpack_from(">%dI" % gcount, hdr, HDR_GROUPOFFSETS_OFF))
    groups = []
    for goff in goffs:
        name = read_cstr(hdr, goff + GD_NAME_LEN, NAME_CAP_GROUP)
        version = read_cstr(hdr, goff + GD_VER_LEN, VER_CAP)
        ecount = struct.unpack_from(">I", hdr, goff + GD_ENTRYCOUNT)[0]
        entries = []
        for ei in range(ecount):
            base = goff + GD_ENTRY_BASE + ei * ENTRY_SIZE
            ename = read_cstr(hdr, base + E_NAME_LEN, NAME_CAP_ENTRY)
            etype = struct.unpack_from(">I", hdr, base + E_TYPE)[0]
            esize = struct.unpack_from(">Q", hdr, base + E_SIZE)[0]
            eoff = struct.unpack_from(">Q", hdr, base + E_OFFSET)[0]
            entries.append(Entry(ename, etype, esize, eoff))
        groups.append(Group(name, version, entries))
    return gcount, goffs, groups


def read_new_header(path):
    with open(path, "rb") as f:
        hs = struct.unpack(">I", f.read(4))[0]
        f.seek(0)
        hdr = f.read(hs)
    return hs, hdr


def md5_crc_file_range(path, off, size):
    m = hashlib.md5()
    c = 0
    with open(path, "rb") as f:
        f.seek(off)
        left = size
        while left > 0:
            b = f.read(min(left, CHUNK))
            if not b:
                raise EOFError
            m.update(b)
            c = zlib.crc32(b, c)
            left -= len(b)
    return m.hexdigest(), (c & 0xFFFFFFFF)


def find_known_md5(meta_path, filename):
    """Looks up the md5 of `filename` in v14_meta.json (unknown structure -> heuristic)."""
    if not meta_path or not os.path.exists(meta_path):
        return None
    try:
        with open(meta_path, "r") as f:
            data = json.load(f)
    except Exception:
        return None
    hexre = re.compile(r"^[0-9a-fA-F]{32}$")
    found = []

    def walk(node, ctx):
        if isinstance(node, dict):
            # typical case: {"name": "...", "md5": "..."} or {"Linux_rfs.img": {"md5": ...}}
            name = node.get("name") or node.get("file") or node.get("path")
            md5v = node.get("md5") or node.get("MD5") or node.get("md5sum")
            if md5v and ((name and filename in str(name)) or (filename in ctx)) and ("TG1CMM" in ctx or "TG1CMM" in str(name)):
                if isinstance(md5v, str) and hexre.match(md5v):
                    found.append(md5v.lower())
            for k, v in node.items():
                walk(v, ctx + " " + str(k))
        elif isinstance(node, list):
            for v in node:
                walk(v, ctx)
        elif isinstance(node, str):
            if filename in ctx and hexre.match(node):
                found.append(node.lower())

    walk(data, "")
    return found[0] if found else None


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--pkg", default=os.path.join(here, "stick", "MSOC", "TG7CMM", "ALLUPD-NAVI.pkg"))
    ap.add_argument("--zip", required=True)
    ap.add_argument("--entry", default="MSOC/TG1CMM/ALLUPD-NAVI.pkg")
    ap.add_argument("--hmvup", default=os.path.join(here, "hmvup_v8.sh"))
    ap.add_argument("--meta", required=True)
    args = ap.parse_args()

    r = Reporter()
    print("validate_pkg_v2: pkg=%s" % args.pkg)

    if not os.path.exists(args.pkg):
        r.fail("the built pkg does not exist: %s" % args.pkg)
        print("\nRESULT: FAIL (%d/%d checks)" % (r.checks - r.failures, r.checks))
        sys.exit(2)

    filesize = os.path.getsize(args.pkg)
    header_size, hdr = read_new_header(args.pkg)
    gcount, goffs, groups = parse_header_bytes(hdr)

    # 1. header
    r.expect(hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4] == TAG, "TAG 'TIFF' @0x54")
    aes = struct.unpack_from(">I", hdr, HDR_AES_KEY_OFF)[0]
    rsa = struct.unpack_from(">I", hdr, HDR_RSA_KEY_OFF)[0]
    r.expect(aes == 0, "aes_key_idx@0x40 == 0 (=%d)" % aes)
    r.expect(rsa == 0, "rsa_key_idx@0x44 == 0 (=%d) [no trailing signature]" % rsa)

    # 2. group_count and names
    r.expect(gcount == 2, "group_count == 2 (=%d)" % gcount)
    names = [g.name for g in groups]
    r.expect(names == EXPECT_GROUPS, "groups == %s (=%s)" % (EXPECT_GROUPS, names))

    # 3. versions
    for g in groups:
        okv = (g.version == TARGET_VERSION and len(g.version) == 13
               and all(c in VERSION_CHARSET for c in g.version))
        r.expect(okv, "version of '%s' == valid '%s' (='%s')"
                 % (g.name, TARGET_VERSION, g.version))

    # 4. exact size rule + contiguity
    total = header_size + sum(e.size for g in groups for e in g.entries)
    r.expect(total == filesize, "header_size+sizes == filesize (%d == %d)" % (total, filesize))
    expect_off = header_size
    contig = True
    for g in groups:
        for e in g.entries:
            if e.offset != expect_off:
                contig = False
                print("        gap/out-of-order in %s/%s: offset=%d expected=%d"
                      % (g.name, e.name, e.offset, expect_off))
            expect_off += e.size
    r.expect(contig, "offsets strictly contiguous from header_size")
    r.expect(expect_off == filesize, "last offset+size == filesize (%d==%d)" % (expect_off, filesize))

    # open original
    src = ZipPkgSource(args.zip, args.entry)
    try:
        ohs = struct.unpack(">I", src.read_exact(0, 4))[0]
        ohdr = src.read_exact(0, ohs)
        _, _, ogroups = parse_header_bytes(ohdr)
        omap = {g.name: {e.name: e for e in g.entries} for g in ogroups}

        # hmvup_v8.sh reference md5
        with open(args.hmvup, "rb") as fh:
            hmvup_ref = fh.read()
        hmvup_md5 = hashlib.md5(hmvup_ref).hexdigest()

        # 6. byte-identity per entry (+ hmvup special) ; we collect the new crc/md5
        new_crc = {}   # (gname, ename) -> crc32 of the new content
        for g in groups:
            for e in g.entries:
                nmd5, ncrc = md5_crc_file_range(args.pkg, e.offset, e.size)
                new_crc[(g.name, e.name)] = ncrc
                if e.name == "HASHLISTEX.DAT":
                    continue  # validated in block 5
                oe = omap.get(g.name, {}).get(e.name)
                if e.name == "hmvup.sh":
                    r.expect(nmd5 == hmvup_md5,
                             "hmvup.sh == hmvup_v8.sh (md5 %s)" % nmd5[:12])
                    if oe is not None:
                        omd5, _ = src.md5_crc(oe.offset, oe.size)
                        r.expect(nmd5 != omd5, "hmvup.sh DIFFERS from the original (34 B)")
                    continue
                if oe is None:
                    r.fail("entry '%s/%s' does not exist in the original" % (g.name, e.name))
                    continue
                r.expect(e.size == oe.size,
                         "%s/%s size == original (%d)" % (g.name, e.name, e.size))
                omd5, _ = src.md5_crc(oe.offset, oe.size)
                r.expect(nmd5 == omd5,
                         "%s/%s byte-identical to the original" % (g.name, e.name))

        # 5. HASHLISTEX per group
        for g in groups:
            hlx_e = next((e for e in g.entries if e.name == "HASHLISTEX.DAT"), None)
            if hlx_e is None:
                print("        group '%s' without HASHLISTEX.DAT (ok if the original also lacks it)" % g.name)
                oe = omap.get(g.name, {}).get("HASHLISTEX.DAT")
                r.expect(oe is None, "group '%s' without HASHLISTEX (same as original)" % g.name)
                continue
            blob = md5_crc_file_range  # placeholder; we read the bytes directly
            with open(args.pkg, "rb") as f:
                f.seek(hlx_e.offset)
                blob = f.read(hlx_e.size)
            a, count, recsz, flag = HLX_HDR.unpack_from(blob, 0)
            r.expect((a, recsz, flag) == (16, 160, 0x8000),
                     "HASHLISTEX '%s' header (16,%d,160,0x8000)" % (g.name, count))
            r.expect(len(blob) == a + count * HLX_REC,
                     "HASHLISTEX '%s' size consistent with count=%d" % (g.name, count))
            # reference: names of the group's ORIGINAL HASHLISTEX (for self-ref)
            oe = omap.get(g.name, {}).get("HASHLISTEX.DAT")
            orig_names = []
            if oe is not None:
                ob = src.read_exact(oe.offset, oe.size)
                _, ocount, _, _ = HLX_HDR.unpack_from(ob, 0)
                for i in range(ocount):
                    rec = ob[a + i * HLX_REC: a + (i + 1) * HLX_REC]
                    orig_names.append(rec[:HLX_CRC_OFF].split(b"\x00", 1)[0].decode("latin-1"))
            orig_selfref = "HASHLISTEX.DAT" in orig_names
            new_selfref = False
            allok = True
            off = a  # hsz of the file itself (16)
            for i in range(count):
                rec = blob[off: off + HLX_REC]
                off += HLX_REC
                rname = rec[:HLX_CRC_OFF].split(b"\x00", 1)[0].decode("latin-1")
                rcrc = struct.unpack_from(">I", rec, HLX_CRC_OFF)[0]
                if rname == "HASHLISTEX.DAT":
                    new_selfref = True
                key = (g.name, rname)
                if key not in new_crc:
                    print("        HASHLISTEX '%s' references '%s' missing from the group"
                          % (g.name, rname))
                    allok = False
                    continue
                if new_crc[key] != rcrc:
                    print("        CRC mismatch %s/%s: hashlistex=0x%08x real=0x%08x"
                          % (g.name, rname, rcrc, new_crc[key]))
                    allok = False
            r.expect(allok, "HASHLISTEX '%s': all CRC-32 correct (%d regs)"
                     % (g.name, count))
            r.expect(new_selfref == orig_selfref,
                     "HASHLISTEX '%s': self-reference == original (%s)"
                     % (g.name, orig_selfref))

        # 7. Linux_rfs.img md5 against index
        lg = next((g for g in groups if g.name == "NAVILRFS"), None)
        le = next((e for e in lg.entries if e.name == "Linux_rfs.img"), None) if lg else None
        if le is not None:
            new_md5, _ = md5_crc_file_range(args.pkg, le.offset, le.size)
            known = find_known_md5(args.meta, "Linux_rfs.img")
            if known:
                r.expect(new_md5 == known,
                         "Linux_rfs.img md5 == index v14_meta.json (%s)" % known[:12])
            else:
                oe = omap.get("NAVILRFS", {}).get("Linux_rfs.img")
                if oe is not None:
                    omd5, _ = src.md5_crc(oe.offset, oe.size)
                    r.expect(new_md5 == omd5,
                             "Linux_rfs.img md5 == re-streamed original (%s) "
                             "[meta unavailable]" % omd5[:12])
                else:
                    r.fail("no md5 reference for Linux_rfs.img")
        else:
            r.fail("NAVILRFS/Linux_rfs.img not found")
    finally:
        src.close()

    print("\nRESULT: %s (%d/%d checks OK)"
          % ("PASS" if r.failures == 0 else "FAIL", r.checks - r.failures, r.checks))
    sys.exit(0 if r.failures == 0 else 1)


if __name__ == "__main__":
    main()
