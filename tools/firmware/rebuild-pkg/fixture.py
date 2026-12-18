#!/usr/bin/env python3
"""fixture.py — synthetic ALLUPD-NAVI.pkg builder for offline tests.

Builds a small multi-group package with the documented layout (guide §3) so
the rebuild pipeline can be exercised without the (large, non-redistributable)
firmware corpus. Deterministic payload data, real CRC-32 values, plus one
signature-sentinel record (bzImage, CRC field = 0xffffffff) and one ghost
record (name without a matching entry) for coverage.

Fixture layout:
  GROUPA  alpha.bin(100)  beta.bin(200)  HASHLISTEX.DAT(records: alpha, beta)
  GROUPB  gamma.bin(50)   bzImage(16)    HASHLISTEX.DAT(records: gamma,
          bzImage=SENTINEL, ghost.bin=orphan)
  GROUPC  delta.bin(30)   fake.sign(8)   (no HASHLISTEX — tests absence)
"""
import os
import struct
import zlib

from pkgfmt import (TAG, HDR_SIZE_OFF, HDR_AES_KEY_OFF, HDR_RSA_KEY_OFF,
                    HDR_TAG_OFF, HDR_GROUPCOUNT_OFF, HDR_GROUPOFFSETS_OFF,
                    GD_NAME_LEN, GD_NAME_BYTES, GD_NAME_CAP,
                    GD_VER_LEN, GD_VER_BYTES, GD_VER_CAP,
                    GD_ENTRYCOUNT, GD_ENTRY_BASE, GD_HEADER_LEN,
                    ENTRY_SIZE, E_NAME_LEN, E_NAME_BYTES, E_NAME_CAP,
                    E_TYPE, E_SIZE, E_OFFSET,
                    HLX_HDR, HLX_NAME, HLX_REC, HLX_CRC_OFF, HLX_SENTINEL)

ETYPE = 1  # entry type value; the pipeline never gates on it


def _data(seed, n):
    """Deterministic pseudo-random payload of n bytes."""
    out = bytearray()
    while len(out) < n:
        seed = (seed * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
        out += struct.pack(">Q", seed)
    return bytes(out[:n])


def _cstr(value, cap):
    vb = value.encode("latin-1")
    if len(vb) > cap:
        raise ValueError("string too long for cap")
    return struct.pack(">I", len(vb)) + vb + b"\x00" * (cap - len(vb))


def build_fixture(path):
    """Build the fixture package at `path`. Returns a dict of expected facts
    (sizes, CRCs, header_size) the tests assert against."""
    # (group_name, version, [(entry_name, size_or_None, seed), ...])
    # size None -> content computed below (HASHLISTEX blobs are built last).
    spec = [
        ("GROUPA", "FIXTA001-000", [
            ("alpha.bin", 100, 11), ("beta.bin", 200, 22), (HLX_NAME, None, None)]),
        ("GROUPB", "FIXTB001-000", [
            ("gamma.bin", 50, 33), ("bzImage", 16, 44), (HLX_NAME, None, None)]),
        ("GROUPC", "FIXTC001-000", [
            ("delta.bin", 30, 55), ("fake.sign", 8, 66)]),
    ]
    payloads = {}
    for gname, _ver, entries in spec:
        for ename, size, seed in entries:
            if size is not None:
                payloads[(gname, ename)] = _data(seed, size)

    # HASHLISTEX contents: GROUPA -> alpha+beta real CRCs; GROUPB -> gamma real,
    # bzImage sentinel, ghost orphan; GROUPC -> none.
    hlxBlob = {}
    hsz = HLX_HDR.size  # 16
    for gname, records in (
            ("GROUPA", [("alpha.bin", zlib.crc32(payloads[("GROUPA", "alpha.bin")]
                                                ) & 0xFFFFFFFF),
                        ("beta.bin", zlib.crc32(payloads[("GROUPA", "beta.bin")])
                             & 0xFFFFFFFF)]),
            ("GROUPB", [("gamma.bin", zlib.crc32(payloads[("GROUPB", "gamma.bin")])
                             & 0xFFFFFFFF),
                        ("bzImage", HLX_SENTINEL),
                        ("ghost.bin", zlib.crc32(b"ghost") & 0xFFFFFFFF)])):
        blob = bytearray(HLX_HDR.pack(hsz, len(records), HLX_REC, 0x8000))
        for rname, rcrc in records:
            rec = bytearray(HLX_REC)
            nb = rname.encode("latin-1")
            rec[:len(nb)] = nb
            struct.pack_into(">I", rec, HLX_CRC_OFF, rcrc)
            blob += rec
        hlxBlob[gname] = bytes(blob)
        payloads[(gname, HLX_NAME)] = hlxBlob[gname]

    # Header region layout: fixed base [0, 0x5C) + group offset table +
    # descriptors (GD_HEADER_LEN + 152 B per entry).
    gcount = len(spec)
    base_fixed = HDR_GROUPOFFSETS_OFF + 4 * gcount
    goffs = []
    cursor = base_fixed
    for _gname, _ver, entries in spec:
        goffs.append(cursor)
        cursor += GD_HEADER_LEN + ENTRY_SIZE * len(entries)
    header_size = cursor

    hdr = bytearray(header_size)
    struct.pack_into(">I", hdr, HDR_SIZE_OFF, header_size)
    struct.pack_into(">I", hdr, HDR_AES_KEY_OFF, 0)
    struct.pack_into(">I", hdr, HDR_RSA_KEY_OFF, 0)
    hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4] = TAG
    struct.pack_into(">I", hdr, HDR_GROUPCOUNT_OFF, gcount)
    struct.pack_into(">%dI" % gcount, hdr, HDR_GROUPOFFSETS_OFF, *goffs)
    for gi, (gname, version, entries) in enumerate(spec):
        goff = goffs[gi]
        hdr[goff + GD_NAME_LEN:goff + GD_NAME_LEN + 4 + GD_NAME_CAP] = \
            _cstr(gname, GD_NAME_CAP)
        hdr[goff + GD_VER_LEN:goff + GD_VER_LEN + 4 + GD_VER_CAP] = \
            _cstr(version, GD_VER_CAP)
        struct.pack_into(">I", hdr, goff + GD_ENTRYCOUNT, len(entries))
        for ei, (ename, _size, _seed) in enumerate(entries):
            b = goff + GD_ENTRY_BASE + ei * ENTRY_SIZE
            hdr[b:b + 4 + E_NAME_CAP] = _cstr(ename, E_NAME_CAP)
            struct.pack_into(">I", hdr, b + E_TYPE, ETYPE)
            # size/offset are patched once the data layout is known below.

    # Data region: contiguous in table order starting at header_size.
    data = bytearray()
    offsets = {}
    for gname, _ver, entries in spec:
        for ename, _size, _seed in entries:
            offsets[(gname, ename)] = header_size + len(data)
            data += payloads[(gname, ename)]
    for gi, (gname, _ver, entries) in enumerate(spec):
        goff = goffs[gi]
        for ei, (ename, _size, _seed) in enumerate(entries):
            b = goff + GD_ENTRY_BASE + ei * ENTRY_SIZE
            struct.pack_into(">Q", hdr, b + E_SIZE, len(payloads[(gname, ename)]))
            struct.pack_into(">Q", hdr, b + E_OFFSET, offsets[(gname, ename)])

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(hdr)
        f.write(data)

    return {
        "path": path,
        "header_size": header_size,
        "groups": [g for g, _v, _e in spec],
        "entry_sizes": {"%s/%s" % (g, e): len(payloads[(g, e)])
                        for g, _v, es in spec for e, _s, _d in es},
        "offsets": offsets,
        "crcs": {"alpha.bin": zlib.crc32(payloads[("GROUPA", "alpha.bin")]) & 0xFFFFFFFF,
                 "beta.bin": zlib.crc32(payloads[("GROUPA", "beta.bin")]) & 0xFFFFFFFF,
                 "gamma.bin": zlib.crc32(payloads[("GROUPB", "gamma.bin")]) & 0xFFFFFFFF,
                 "delta.bin": zlib.crc32(payloads[("GROUPC", "delta.bin")]) & 0xFFFFFFFF},
        "hlx_sizes": {g: len(b) for g, b in hlxBlob.items()},
    }