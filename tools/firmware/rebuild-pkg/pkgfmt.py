#!/usr/bin/env python3
"""pkgfmt.py — shared primitives for the ALLUPD-NAVI.pkg rebuild pipeline.

Format reference: docs/architecture/2026-12-12-hu-software-modification-guide-denso-cp1.md
(§3 package format, §5 KEY_REVOKE, §6.2 HU parse gates). Offsets and constants
mirror the proven parser in tools/firmware/dump-pkg/build_pkg_v2.py.

Big-endian container, tag 'TIFF'. Layout: group descriptors and entry tables
live inside the header region [0, header_size); entry payload data is
contiguous in table order (group order, then entry order) starting at
header_size. Stdlib only.
"""
import struct

TAG = b"TIFF"
HDR_SIZE_OFF = 0x00             # u32BE header region size
HDR_AES_KEY_OFF = 0x40          # u32BE aes_key_idx (expect 0)
HDR_RSA_KEY_OFF = 0x44          # u32BE rsa_key_idx (expect 0 on unsigned builds)
HDR_TAG_OFF = 0x54              # 'TIFF'
HDR_GROUPCOUNT_OFF = 0x58       # u32BE
HDR_GROUPOFFSETS_OFF = 0x5C     # u32BE[group_count]: absolute descriptor offsets inside the header region

# Group descriptor (GD_HEADER_LEN bytes + 152 B per entry record):
GD_NAME_LEN, GD_NAME_BYTES, GD_NAME_CAP = 0x00, 0x04, 32    # counted string
GD_VER_LEN, GD_VER_BYTES, GD_VER_CAP = 0x24, 0x28, 32       # counted string
GD_ENTRYCOUNT = 0x48            # u32BE
GD_ENTRY_BASE = 0x4C            # first entry record
GD_HEADER_LEN = 0x4C

# Entry record (152 B):
ENTRY_SIZE = 152
E_NAME_LEN, E_NAME_BYTES, E_NAME_CAP = 0x00, 0x04, 128     # counted string
E_TYPE = 0x84                # u32BE
E_SIZE = 0x88                # u64BE
E_OFFSET = 0x90              # u64BE

# HASHLISTEX.DAT: 16 B header (>4H: hsz, count, recsz, flags; the 8 reserved
# bytes are zero) then 160 B records: 128 B NUL-padded name + CRC-32 be32 @128
# + padding. Records start at file offset `hsz` (the first header field).
HLX_HDR = struct.Struct(">4H8x")
HLX_NAME = "HASHLISTEX.DAT"
HLX_REC = 160
HLX_CRC_OFF = 128
HLX_SENTINEL = 0xFFFFFFFF     # bzImage: signature-verified, CRC field is a sentinel

# soft_vup mvup_fileope_check_key_revocation_file (§5): the detector is a
# file-name matcher, pattern KEY_REVOKE********.DAT — len 22, prefix
# KEY_REVOKE, chars 18..21 == ".DAT", first char != '.'. Absence is tolerated.
KEY_REVOKE_PREFIX = "KEY_REVOKE"


def must_keep_identical(name):
    """Entries that must stay byte-identical in a rebuild: RSA-signed files and
    the signature-verified kernel cannot be re-signed without the private key
    (recipe step 1, guide §4)."""
    return (name == "bzImage" or name.endswith(".sign")
            or name.startswith("linux.config_"))


def is_key_revoke_name(name):
    """True if the name matches the HU's KEY_REVOKE detection pattern (§5)."""
    return (len(name) == 22 and not name.startswith(".")
            and name.startswith(KEY_REVOKE_PREFIX) and name[18:22] == ".DAT")


def hu_parse_gates(header_size, file_size):
    """The HU's package-parse gates (rpanz_fileope_read_updatepackage, §6.2):
    header_size must be (1) != 0, (2) >= 116, (3) < package file size.
    Failure -> Rpanz_analyze_package_media returns 0xfffffffe ->
    «No se pudo cargar el software» ("Could not load the software").
    Returns (ok, reason)."""
    if header_size == 0:
        return False, "gate1: header_size == 0"
    if header_size < 116:
        return False, "gate2: header_size %d < 116" % header_size
    if header_size >= file_size:
        return False, "gate3: header_size %d >= file_size %d" % (header_size, file_size)
    return True, "ok"


def read_cstr(buf, base, cap):
    """Counted string: u32BE length at `base`, bytes at base+4 (latin-1)."""
    ln = struct.unpack_from(">I", buf, base)[0]
    if ln > cap:
        raise ValueError("counted-string len %d > cap %d @0x%x" % (ln, cap, base))
    return buf[base + 4:base + 4 + ln].decode("latin-1")


def write_group_version(hdr, goff, version):
    """Rewrite a group's version counted-string in the header buffer, in place.

    Mirrors the counted-string layout read by `read_cstr` / written by the
    fixture builder: u32BE length at goff+GD_VER_LEN, bytes at goff+GD_VER_BYTES,
    zero-fill to GD_VER_CAP. The version slot is a fixed GD_VER_CAP-byte region
    (it ends exactly at GD_ENTRYCOUNT), so rewriting it never changes the header
    size or any entry offset. Raises ValueError if `version` does not fit in
    GD_VER_CAP bytes. Used by rebuild_pkg.py --version."""
    vb = version.encode("latin-1")
    if len(vb) > GD_VER_CAP:
        raise ValueError("version %r is %d bytes, cap is %d"
                         % (version, len(vb), GD_VER_CAP))
    struct.pack_into(">I", hdr, goff + GD_VER_LEN, len(vb))
    hdr[goff + GD_VER_BYTES:goff + GD_VER_BYTES + GD_VER_CAP] = \
        vb + b"\x00" * (GD_VER_CAP - len(vb))


class Entry:
    __slots__ = ("name", "etype", "size", "offset", "raw", "goff", "idx")

    def __init__(self, name, etype, size, offset, raw, goff, idx):
        self.name = name
        self.etype = etype
        self.size = size
        self.offset = offset
        self.raw = raw        # original 152 B record (preserves undocumented fields)
        self.goff = goff      # descriptor offset of the owning group
        self.idx = idx        # index of the entry within its group


class Group:
    __slots__ = ("name", "version", "entries", "desc_hdr", "goff")

    def __init__(self, name, version, entries, desc_hdr, goff):
        self.name = name
        self.version = version
        self.entries = entries
        self.desc_hdr = desc_hdr   # original GD_HEADER_LEN bytes (verbatim base)
        self.goff = goff


def parse_header_region(hdr):
    """Parse the header region (first header_size bytes of a package file).
    Returns (header_size, [Group, ...])."""
    if len(hdr) < HDR_GROUPOFFSETS_OFF + 4:
        raise ValueError("header region too short (%d B)" % len(hdr))
    header_size = struct.unpack_from(">I", hdr, HDR_SIZE_OFF)[0]
    if hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4] != TAG:
        raise ValueError("TAG 'TIFF' not at 0x54 (found %r)"
                         % hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4])
    gcount = struct.unpack_from(">I", hdr, HDR_GROUPCOUNT_OFF)[0]
    if gcount > 64:
        raise ValueError("group_count %d implausible" % gcount)
    goffs = struct.unpack_from(">%dI" % gcount, hdr, HDR_GROUPOFFSETS_OFF)
    groups = []
    for gi, goff in enumerate(goffs):
        if goff + GD_HEADER_LEN > len(hdr):
            raise ValueError("group %d descriptor outside header region" % gi)
        name = read_cstr(hdr, goff + GD_NAME_LEN, GD_NAME_CAP)
        version = read_cstr(hdr, goff + GD_VER_LEN, GD_VER_CAP)
        ecount = struct.unpack_from(">I", hdr, goff + GD_ENTRYCOUNT)[0]
        entries = []
        for ei in range(ecount):
            base = goff + GD_ENTRY_BASE + ei * ENTRY_SIZE
            if base + ENTRY_SIZE > len(hdr):
                raise ValueError("group %d entry %d outside header region" % (gi, ei))
            raw = hdr[base:base + ENTRY_SIZE]
            ename = read_cstr(hdr, base + E_NAME_LEN, E_NAME_CAP)
            etype = struct.unpack_from(">I", hdr, base + E_TYPE)[0]
            esize = struct.unpack_from(">Q", hdr, base + E_SIZE)[0]
            eoff = struct.unpack_from(">Q", hdr, base + E_OFFSET)[0]
            entries.append(Entry(ename, etype, esize, eoff, raw, goff, ei))
        groups.append(Group(name, version, entries, hdr[goff:goff + GD_HEADER_LEN], goff))
    return header_size, groups


def parse_hashlistex(blob):
    """Parse a HASHLISTEX.DAT blob.
    Returns ((hsz, count, recsz, flags), records) where records is a list of
    (name, crc32) pairs read from the original records."""
    if len(blob) < HLX_HDR.size:
        raise ValueError("HASHLISTEX too short (%d B)" % len(blob))
    hsz, count, recsz, flag = HLX_HDR.unpack_from(blob, 0)
    if recsz != HLX_REC:
        raise ValueError("HASHLISTEX record size %d != 160" % recsz)
    recs = []
    off = hsz
    for i in range(count):
        rec = blob[off:off + HLX_REC]
        if len(rec) < HLX_REC:
            raise ValueError("HASHLISTEX record %d truncated" % i)
        name = rec[:HLX_CRC_OFF].split(b"\x00", 1)[0].decode("latin-1")
        crc = struct.unpack_from(">I", rec, HLX_CRC_OFF)[0]
        recs.append((name, crc))
        off += HLX_REC
    return (hsz, count, recsz, flag), recs


def rebuild_hashlistex(blob, crc_by_name, group_name, entry_names=None, warn=None):
    """Rebuild a HASHLISTEX blob from the original: everything verbatim except
    the CRC-32 field of records whose name appears in `crc_by_name` (the
    modified entries). Records not in `crc_by_name` keep their original CRC —
    that is the intended behavior for unmodified entries (including the
    0xffffffff bzImage sentinel). A warning is produced only for true orphans:
    record names that are in neither `crc_by_name` nor `entry_names`.
    Size is unchanged by construction. Returns the rebuilt blob (bytes)."""
    (hsz, count, recsz, flag), recs = parse_hashlistex(blob)
    out = bytearray(blob)
    for i, (name, _crc) in enumerate(recs):
        if name in crc_by_name:
            struct.pack_into(">I", out, hsz + i * HLX_REC + HLX_CRC_OFF,
                             crc_by_name[name] & 0xFFFFFFFF)
        elif warn is not None and (entry_names is None or name not in entry_names):
            warn("HASHLISTEX '%s': record '%s' has no matching entry - "
                 "keeping original CRC" % (group_name, name))
    if len(out) != len(blob):
        raise ValueError("HASHLISTEX '%s' rebuild changed size (%d -> %d)"
                         % (group_name, len(blob), len(out)))
    return bytes(out)