#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_pkg_v2.py  --  Rebuilds ALLUPD-NAVI.pkg with TWO groups (NAVIHVOS + NAVILRFS).

Context / authorization:***
    USB interoperability procedure for the Denso CP1 head unit of the car
    (owner's personal vehicle), using the manufacturer's official USB update
    mechanism and file formats observable in material we possess. No
    exploits, no signature bypass (the original v14 container carries no trailing
    signature: rsa_key_idx @0x44 == 0; verified and preserved).

What it does:
    - Opens the source pkg *by streaming* from the v14 update ZIP
      (entry MSOC/TG1CMM/ALLUPD-NAVI.pkg), WITHOUT re-downloading anything and WITHOUT extracting
      it whole to disk (seek by offsets re-parsed from the header).
    - Copies byte-identically the entries of TWO groups from the original:
          group NAVIHVOS  (the same entries as v0, except hmvup.sh)
          group NAVILRFS  (Linux_rfs.img + the group's HASHLISTEX.DAT)
      The entry list is not hardcoded: it is copied verbatim from the original (names,
      types, order, sizes) to guarantee byte identity.
    - Replaces the content of hmvup.sh (34 B in the original) with hmvup_v8.sh.
    - Recomputes HASHLISTEX.DAT of EACH group replicating EXACTLY the pattern of
      that group's original (same record count, same order, same names and
      same padding of each record), substituting only the CRC-32 with the one recomputed
      over the final content. No self-reference unless the original had one.
    - Re-maps the offsets so they are strictly contiguous with no gaps:
          header_size + sum(sizes) == total file size  (exact).
    - Sets the version of BOTH groups to 'TG7CMM132-980' (13 chars, charset [-0-9A-Z]).
    - Preserves byte-for-byte the original's fixed header [0x00..0x5C) (TAG 'TIFF'@0x54,
      aes_key_idx@0x40==0, rsa_key_idx@0x44==0, platform 'NAVI', release, etc.),
      changing only group_count@0x58 := 2, the group_offsets@0x5C and header_size@0x00.
    - Leaves the stick tree: REPRO_MNG.csv (identical to v0) + MSOC/TG7CMM/ALLUPD-NAVI.pkg.

Execution rules: it is local python; building ~3.7 GB is allowed. No network access.
Run with  python3 -I  (the ZIP is untrusted data; do not import from its folder).

ENVIRONMENT NOTE: this builder could NOT be run in the sandbox session where it was written
(read access to the source ZIP and python execution were blocked). Run it on
the real machine; see README_v2.md and validate_run.log.
"""

import argparse
import os
import struct
import sys
import zipfile
import zlib
import hashlib
import shutil

# ----------------------------------------------------------------------------
# Format constants (TIFF-like container, big-endian).
# ----------------------------------------------------------------------------
TAG = b"TIFF"
HDR_SIZE_OFF        = 0x00   # u32BE: total size of the header region (metadata)
HDR_AES_KEY_OFF     = 0x40   # u32BE: aes_key_idx  (must be 0)
HDR_RSA_KEY_OFF     = 0x44   # u32BE: rsa_key_idx  (must be 0 -> no trailing signature)
HDR_TAG_OFF         = 0x54   # 'TIFF'
HDR_GROUPCOUNT_OFF  = 0x58   # u32BE
HDR_GROUPOFFSETS_OFF= 0x5C   # u32BE[group_count]  (absolute offset of each descriptor)
HDR_FIXED_LEN       = 0x5C   # copied verbatim [0x00..0x5C); group_offsets start here

# Group descriptor:
GD_NAME_LEN   = 0x00   # u32BE
GD_NAME_BYTES = 0x04   # cap 32  -> ends at 0x24
GD_NAME_CAP   = 32
GD_VER_LEN    = 0x24   # u32BE
GD_VER_BYTES  = 0x28   # cap 32  -> ends at 0x48
GD_VER_CAP    = 32
GD_ENTRYCOUNT = 0x48   # u32BE   -> ends at 0x4C
GD_ENTRY_BASE = 0x4C   # first entry
GD_HEADER_LEN = 0x4C

# Entry (152 B):
ENTRY_SIZE   = 152     # 0x98
E_NAME_LEN   = 0x00    # u32BE
E_NAME_BYTES = 0x04    # cap 128 -> ends at 0x84
E_NAME_CAP   = 128
E_TYPE       = 0x84    # u32BE   -> ends at 0x88
E_SIZE       = 0x88    # u64BE   -> ends at 0x90
E_OFFSET     = 0x90    # u64BE   -> ends at 0x98

# HASHLISTEX.DAT:
HLX_HDR = struct.Struct(">4H8x")  # 16 real B: 4H + 8 reserved zeroed: the real header occupies 16 B (8 from >4H + 8 reserved); use the file's hsz          # (16, count, 160, 0x8000)
HLX_REC = 160
HLX_CRC_OFF = 128                       # CRC-32 be32 at [128:132]; padding at [132:160]

# Target version of BOTH groups:
TARGET_VERSION = "TG7CMM132-980"
VERSION_CHARSET = set("-0123456789ABCDEFGHJKLMNPRSTUVWXYZ")  # [-0-9A-Z] without I/O/Q

CHUNK = 1 << 20  # 1 MiB

# Expected sizes (soft checks; they do not abort if the original differs, they only warn).
EXPECT = {
    "bzImage": 6485424,
    "hvImage_abl_emmc.img": 33554432,
    "Linux_rfs.img": 3670016000,
}


def log(msg):
    sys.stdout.write(msg + "\n")
    sys.stdout.flush()


def validate_version(v):
    if len(v) != 13:
        raise ValueError("version '%s' does not have 13 chars (%d)" % (v, len(v)))
    bad = [c for c in v if c not in VERSION_CHARSET]
    if bad:
        raise ValueError("version '%s' has chars outside [-0-9A-Z] without I/O/Q: %r" % (v, bad))


# ----------------------------------------------------------------------------
# Pkg source inside the ZIP: real seek if STORED, forward-only if DEFLATE.
# ----------------------------------------------------------------------------
class PkgSource:
    def __init__(self, zip_path, entry_name):
        self.zip_path = zip_path
        self.entry_name = entry_name
        self.zf = zipfile.ZipFile(zip_path, "r")
        try:
            self.info = self.zf.getinfo(entry_name)
        except KeyError:
            names = [n for n in self.zf.namelist() if n.lower().endswith(".pkg")]
            raise SystemExit("Entry %r not found in %s. Available .pkg: %r"
                             % (entry_name, zip_path, names))
        self.size = self.info.file_size
        self.stored = (self.info.compress_type == zipfile.ZIP_STORED)
        if self.stored:
            # Real random access over the ZIP file (fast, no decompression).
            self.raw = open(zip_path, "rb")
            self.data_start = self._data_offset()
            self.f = None
        else:
            # Forward-only; we reopen to "rewind".
            self.raw = None
            self.f = self.zf.open(self.info, "r")
        self.pos = 0

    def _data_offset(self):
        self.raw.seek(self.info.header_offset)
        lh = self.raw.read(30)
        if lh[:4] != b"PK\x03\x04":
            raise SystemExit("Invalid ZIP local header for %r" % self.entry_name)
        n, m = struct.unpack("<HH", lh[26:30])
        return self.info.header_offset + 30 + n + m

    def seek(self, off):
        if off == self.pos:
            return
        if self.stored:
            self.raw.seek(self.data_start + off)
            self.pos = off
            return
        if off < self.pos:
            # rewind: reopen stream (slow, but the passes go in ascending order)
            self.f.close()
            self.f = self.zf.open(self.info, "r")
            self.pos = 0
        skip = off - self.pos
        while skip > 0:
            c = self.f.read(min(skip, CHUNK))
            if not c:
                raise EOFError("skip beyond the end of the pkg")
            skip -= len(c)
            self.pos += len(c)

    def _read(self, n):
        if self.stored:
            b = self.raw.read(n)
        else:
            b = self.f.read(n)
        self.pos += len(b)
        return b

    def read_exact(self, off, n):
        self.seek(off)
        out = bytearray()
        while len(out) < n:
            c = self._read(n - len(out))
            if not c:
                raise EOFError("EOF reading %d B @%d" % (n, off))
            out += c
        return bytes(out)

    def stream(self, off, n, sink):
        """Sends n bytes from off to sink(chunk)."""
        self.seek(off)
        left = n
        while left > 0:
            c = self._read(min(left, CHUNK))
            if not c:
                raise EOFError("EOF streaming %d B @%d" % (n, off))
            sink(c)
            left -= len(c)

    def close(self):
        try:
            if self.f:
                self.f.close()
        except Exception:
            pass
        try:
            if self.raw:
                self.raw.close()
        except Exception:
            pass
        self.zf.close()


# ----------------------------------------------------------------------------
# Parsing of counted-strings and of the original's header / groups / entries.
# ----------------------------------------------------------------------------
def read_cstr(buf, base, cap):
    ln = struct.unpack_from(">I", buf, base)[0]
    if ln > cap:
        raise ValueError("counted-string len %d > cap %d @0x%x" % (ln, cap, base))
    return buf[base + 4: base + 4 + ln].decode("latin-1"), ln


class Entry:
    __slots__ = ("name", "etype", "size", "offset", "raw")
    def __init__(self, name, etype, size, offset, raw):
        self.name = name
        self.etype = etype
        self.size = size
        self.offset = offset
        self.raw = raw  # bytes of the original 152 B record (to preserve unused fields)


class Group:
    def __init__(self, name, version, entries, desc_hdr=None):
        self.name = name
        self.version = version
        self.entries = entries
        # Bytes [goff : goff+0x4C) of the original descriptor (name/version/entry_count
        # + any undocumented field). Used as the base so nothing is lost.
        self.desc_hdr = desc_hdr


def parse_header(src):
    # header_size first
    first = src.read_exact(0, 0x200 if src.size >= 0x200 else src.size)
    header_size = struct.unpack_from(">I", first, HDR_SIZE_OFF)[0]
    if header_size < HDR_GROUPOFFSETS_OFF + 4 or header_size > 64 * 1024 * 1024:
        raise SystemExit("suspicious header_size: %d" % header_size)
    hdr = src.read_exact(0, header_size)

    if hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4] != TAG:
        raise SystemExit("TAG 'TIFF' not found @0x54 (found %r)"
                         % hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4])
    aes = struct.unpack_from(">I", hdr, HDR_AES_KEY_OFF)[0]
    rsa = struct.unpack_from(">I", hdr, HDR_RSA_KEY_OFF)[0]
    if rsa != 0:
        raise SystemExit("rsa_key_idx@0x44 != 0 in the original (=%d): the v14 original "
                         "should carry no signature; aborting for safety." % rsa)
    if aes != 0:
        log("WARNING: aes_key_idx@0x40 = %d (expected 0)" % aes)

    gcount = struct.unpack_from(">I", hdr, HDR_GROUPCOUNT_OFF)[0]
    goffs = list(struct.unpack_from(">%dI" % gcount, hdr, HDR_GROUPOFFSETS_OFF))
    log("original: header_size=%d group_count=%d group_offsets=%s"
        % (header_size, gcount, [hex(o) for o in goffs]))

    groups = []
    for gi, goff in enumerate(goffs):
        name, _ = read_cstr(hdr, goff + GD_NAME_LEN, GD_NAME_CAP)
        version, _ = read_cstr(hdr, goff + GD_VER_LEN, GD_VER_CAP)
        ecount = struct.unpack_from(">I", hdr, goff + GD_ENTRYCOUNT)[0]
        entries = []
        for ei in range(ecount):
            base = goff + GD_ENTRY_BASE + ei * ENTRY_SIZE
            raw = hdr[base:base + ENTRY_SIZE]
            ename, _ = read_cstr(hdr, base + E_NAME_LEN, E_NAME_CAP)
            etype = struct.unpack_from(">I", hdr, base + E_TYPE)[0]
            esize = struct.unpack_from(">Q", hdr, base + E_SIZE)[0]
            eoff = struct.unpack_from(">Q", hdr, base + E_OFFSET)[0]
            entries.append(Entry(ename, etype, esize, eoff, raw))
        desc_hdr = hdr[goff:goff + GD_HEADER_LEN]
        groups.append(Group(name, version, entries, desc_hdr))
        log("  group[%d] '%s' version='%s' entries=%d" % (gi, name, version, ecount))
    return hdr, header_size, groups


# ----------------------------------------------------------------------------
# HASHLISTEX: parsing of the original pattern + rebuild with new CRCs.
# ----------------------------------------------------------------------------
def parse_hashlistex(blob):
    if len(blob) < HLX_HDR.size:
        raise ValueError("HASHLISTEX too short")
    a, count, recsz, flag = HLX_HDR.unpack_from(blob, 0)
    if recsz != HLX_REC:
        raise ValueError("HASHLISTEX record size %d != 160" % recsz)
    recs = []
    off = a  # hsz of the file itself (16)
    for i in range(count):
        rec = blob[off:off + HLX_REC]
        if len(rec) < HLX_REC:
            raise ValueError("HASHLISTEX record %d truncated" % i)
        name = rec[:HLX_CRC_OFF].split(b"\x00", 1)[0].decode("latin-1")
        recs.append((name, bytearray(rec)))  # we keep the complete original record
        off += HLX_REC
    return (a, count, recsz, flag), recs


def rebuild_hashlistex(blob, crc_by_name, group_name):
    """Replicates the original HASHLISTEX substituting only each record's CRC."""
    (a, count, recsz, flag), recs = parse_hashlistex(blob)
    out = bytearray()
    out += HLX_HDR.pack(a, count, recsz, flag)   # header identical to the original
    for name, rec in recs:
        if name not in crc_by_name:
            raise SystemExit("HASHLISTEX of '%s' references '%s' but I do not have its CRC "
                             "(self-reference or missing entry)" % (group_name, name))
        struct.pack_into(">I", rec, HLX_CRC_OFF, crc_by_name[name] & 0xFFFFFFFF)
        out += rec
    # size identical to the original (record count and size do not change)
    if len(out) != len(blob):
        raise SystemExit("rebuilt HASHLISTEX of '%s' changed size (%d -> %d)"
                         % (group_name, len(blob), len(out)))
    return bytes(out)


# ----------------------------------------------------------------------------
# Construction of a new group descriptor (version + re-mapped offsets).
# ----------------------------------------------------------------------------
def build_group_descriptor(name, version, entries, base_hdr):
    n = len(entries)
    buf = bytearray(GD_HEADER_LEN + n * ENTRY_SIZE)
    # Start from the original descriptor (preserves undocumented group fields).
    if base_hdr is not None and len(base_hdr) == GD_HEADER_LEN:
        buf[0:GD_HEADER_LEN] = base_hdr
    nb = name.encode("latin-1")
    vb = version.encode("latin-1")
    if len(nb) > GD_NAME_CAP or len(vb) > GD_VER_CAP:
        raise ValueError("name/version exceeds cap")
    # Clear the name and version cap regions before rewriting.
    buf[GD_NAME_BYTES:GD_NAME_BYTES + GD_NAME_CAP] = b"\x00" * GD_NAME_CAP
    buf[GD_VER_BYTES:GD_VER_BYTES + GD_VER_CAP] = b"\x00" * GD_VER_CAP
    struct.pack_into(">I", buf, GD_NAME_LEN, len(nb))
    buf[GD_NAME_BYTES:GD_NAME_BYTES + len(nb)] = nb
    struct.pack_into(">I", buf, GD_VER_LEN, len(vb))
    buf[GD_VER_BYTES:GD_VER_BYTES + len(vb)] = vb
    struct.pack_into(">I", buf, GD_ENTRYCOUNT, n)
    for i, e in enumerate(entries):
        base = GD_ENTRY_BASE + i * ENTRY_SIZE
        # We start from the ORIGINAL 152 B record (preserves any undocumented field)
        buf[base:base + ENTRY_SIZE] = e.raw
        # and rewrite name/type/size/offset with the final values.
        enb = e.name.encode("latin-1")
        struct.pack_into(">I", buf, base + E_NAME_LEN, len(enb))
        buf[base + E_NAME_BYTES: base + E_NAME_BYTES + E_NAME_CAP] = enb.ljust(E_NAME_CAP, b"\x00")
        struct.pack_into(">I", buf, base + E_TYPE, e.etype)
        struct.pack_into(">Q", buf, base + E_SIZE, e.size)
        struct.pack_into(">Q", buf, base + E_OFFSET, e.offset)
    return bytes(buf)


# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------
def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Rebuilds ALLUPD-NAVI.pkg with 2 groups.")
    ap.add_argument("--zip", required=True,
                    help="v14 update ZIP (source, read-only).")
    ap.add_argument("--entry", default="MSOC/TG1CMM/ALLUPD-NAVI.pkg",
                    help="Original pkg entry inside the ZIP.")
    ap.add_argument("--hmvup", default=os.path.join(here, "hmvup_v8.sh"),
                    help="hmvup_v8.sh script that replaces the original hmvup.sh.")
    ap.add_argument("--repro", required=True,
                    help="v0 REPRO_MNG.csv (copied identically).")
    ap.add_argument("--out-stick", default=os.path.join(here, "stick"),
                    help="Root directory of the output stick.")
    ap.add_argument("--groups", default="NAVIHVOS,NAVILRFS",
                    help="Names of the groups to include, in order.")
    args = ap.parse_args()

    validate_version(TARGET_VERSION)

    want = [g.strip() for g in args.groups.split(",") if g.strip()]
    out_pkg = os.path.join(args.out_stick, "MSOC", "TG7CMM", "ALLUPD-NAVI.pkg")
    os.makedirs(os.path.dirname(out_pkg), exist_ok=True)

    with open(args.hmvup, "rb") as fh:
        hmvup_bytes = fh.read()
    log("hmvup_v8.sh: %d B (original hmvup.sh = 34 B)" % len(hmvup_bytes))

    src = PkgSource(args.zip, args.entry)
    try:
        hdr, orig_header_size, groups = parse_header(src)
        gmap = {g.name: g for g in groups}
        for name in want:
            if name not in gmap:
                raise SystemExit("Required group '%s' is not in the original (%s)"
                                 % (name, list(gmap)))

        sel = [gmap[name] for name in want]

        # --- Read the original HASHLISTEX of each group (in ascending offset order) ---
        hlx_blob = {}   # group_name -> bytes of the original HASHLISTEX
        hlx_entry = {}  # group_name -> HASHLISTEX Entry
        to_read = []
        for g in sel:
            for e in g.entries:
                if e.name == "HASHLISTEX.DAT":
                    to_read.append((e.offset, g.name, e))
        for off, gname, e in sorted(to_read):
            hlx_blob[gname] = src.read_exact(e.offset, e.size)
            hlx_entry[gname] = e
            log("HASHLISTEX of '%s': %d B @0x%x" % (gname, e.size, e.offset))

        # --- Determine final content + CRC of each entry ---
        # "Generated" entries (not copied from the original): hmvup.sh, HASHLISTEX.DAT.
        # For the rest the content is byte-identical to the original.
        # First CRC of everything copied plus hmvup; then we build the HASHLISTEX.
        crc_by_group = {g.name: {} for g in sel}

        # CRC of hmvup (new content)
        hmvup_crc = zlib.crc32(hmvup_bytes) & 0xFFFFFFFF

        # We walk the copied entries in ascending original-offset order (forward-only ok).
        copy_targets = []  # (orig_offset, group_name, entry)
        linux_rfs_md5 = None
        for g in sel:
            for e in g.entries:
                if e.name in ("HASHLISTEX.DAT",):
                    continue
                if e.name == "hmvup.sh":
                    crc_by_group[g.name][e.name] = hmvup_crc
                    continue
                copy_targets.append((e.offset, g.name, e))

        for off, gname, e in sorted(copy_targets):
            md5 = hashlib.md5() if e.name == "Linux_rfs.img" else None
            state = {"crc": zlib.crc32(b"")}
            if md5 is None:
                def sink(c, st=state):
                    st["crc"] = zlib.crc32(c, st["crc"])
            else:
                def sink(c, st=state, m=md5):
                    st["crc"] = zlib.crc32(c, st["crc"])
                    m.update(c)
            src.stream(e.offset, e.size, sink)
            crc_by_group[gname][e.name] = state["crc"] & 0xFFFFFFFF
            if md5 is not None:
                linux_rfs_md5 = md5.hexdigest()
                log("Linux_rfs.img md5 = %s (size=%d)" % (linux_rfs_md5, e.size))
            if e.name in EXPECT and e.size != EXPECT[e.name]:
                log("WARNING: %s size=%d != expected %d" % (e.name, e.size, EXPECT[e.name]))

        # --- Build new HASHLISTEX per group ---
        new_hlx = {}
        for g in sel:
            if g.name in hlx_blob:
                new_hlx[g.name] = rebuild_hashlistex(hlx_blob[g.name],
                                                     crc_by_group[g.name], g.name)

        # --- Prepare new entries (final sizes) and contiguous layout ---
        # Final size per entry: original except hmvup.sh (new len) and HASHLISTEX (same).
        # Build descriptors to know header_size, then assign offsets.
        # 1) clone entries with final sizes (offset is assigned later).
        final_groups = []
        for g in sel:
            fes = []
            for e in g.entries:
                size = e.size
                if e.name == "hmvup.sh":
                    size = len(hmvup_bytes)
                fes.append(Entry(e.name, e.etype, size, 0, e.raw))
            final_groups.append(Group(g.name, TARGET_VERSION, fes, g.desc_hdr))

        # 2) header: [0x00..0x5C) original + group_offsets[2] + desc0 + desc1
        gcount = len(final_groups)
        fixed = bytearray(hdr[0:HDR_FIXED_LEN])
        struct.pack_into(">I", fixed, HDR_GROUPCOUNT_OFF, gcount)

        goffs_region_len = 4 * gcount
        desc_start = HDR_FIXED_LEN + goffs_region_len
        # build descriptors with provisional offsets (0); recompute once header_size is known
        descs = [build_group_descriptor(g.name, g.version, g.entries, g.desc_hdr)
                 for g in final_groups]
        group_offsets = []
        cur = desc_start
        for d in descs:
            group_offsets.append(cur)
            cur += len(d)
        header_size = cur  # end of the last descriptor = first data offset

        # 3) assign contiguous data offsets in table order (group0 then group1)
        data_off = header_size
        for g in final_groups:
            for e in g.entries:
                e.offset = data_off
                data_off += e.size
        total_size = data_off

        # 4) rebuild descriptors with the definitive offsets
        descs = [build_group_descriptor(g.name, g.version, g.entries, g.desc_hdr)
                 for g in final_groups]

        # 5) assemble the final header
        header = bytearray(header_size)
        header[0:HDR_FIXED_LEN] = fixed
        for i, off in enumerate(group_offsets):
            struct.pack_into(">I", header, HDR_GROUPOFFSETS_OFF + 4 * i, off)
        p = desc_start
        for d in descs:
            header[p:p + len(d)] = d
            p += len(d)
        struct.pack_into(">I", header, HDR_SIZE_OFF, header_size)

        # hard-rule checks before writing
        assert header_size + sum(e.size for g in final_groups for e in g.entries) == total_size
        # strict contiguity
        expect = header_size
        for g in final_groups:
            for e in g.entries:
                if e.offset != expect:
                    raise SystemExit("non-contiguous offset in %s/%s" % (g.name, e.name))
                expect += e.size
        assert expect == total_size

        log("new: header_size=%d group_count=%d group_offsets=%s total=%d"
            % (header_size, gcount, [hex(o) for o in group_offsets], total_size))

        # --- Write the pkg ---
        with open(out_pkg, "wb") as out:
            out.write(header)
            # copied entries (stream from the original) in ascending ORIGINAL-offset order
            copy_list = []
            gen_list = []
            # map final entry -> original entry (same name within group/order)
            for gi, g in enumerate(final_groups):
                orig = sel[gi]
                for ei, e in enumerate(g.entries):
                    oe = orig.entries[ei]
                    if e.name == "hmvup.sh":
                        gen_list.append((e.offset, hmvup_bytes))
                    elif e.name == "HASHLISTEX.DAT":
                        gen_list.append((e.offset, new_hlx[g.name]))
                    else:
                        copy_list.append((oe.offset, e.offset, e.size))
            # copied: read forward-only by ascending original offset, write by seek
            for oorig, onew, size in sorted(copy_list):
                out.seek(onew)
                def sink(c, o=out):
                    o.write(c)
                src.stream(oorig, size, sink)
            # generated
            for onew, data in gen_list:
                out.seek(onew)
                out.write(data)
            out.flush()
            os.fsync(out.fileno())

        actual = os.path.getsize(out_pkg)
        if actual != total_size:
            raise SystemExit("final size %d != expected %d" % (actual, total_size))
        log("OK wrote %s (%d B)" % (out_pkg, actual))

        # --- Copy REPRO_MNG.csv identically ---
        repro_dst = os.path.join(args.out_stick, "REPRO_MNG.csv")
        shutil.copyfile(args.repro, repro_dst)
        log("REPRO_MNG.csv copied to %s" % repro_dst)

        # --- Summary ---
        log("\n=== SUMMARY ===")
        log("groups: %s" % ", ".join("%s(v=%s,%d entries)"
            % (g.name, g.version, len(g.entries)) for g in final_groups))
        log("hmvup.sh crc32 = 0x%08x (%d B)" % (hmvup_crc, len(hmvup_bytes)))
        if linux_rfs_md5:
            log("Linux_rfs.img md5 = %s" % linux_rfs_md5)
        log("header_size=%d total=%d  (header+sizes exact)" % (header_size, total_size))
    finally:
        src.close()


if __name__ == "__main__":
    main()
