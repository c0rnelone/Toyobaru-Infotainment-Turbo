#!/usr/bin/env python3
"""rebuild_pkg.py — repack an ALLUPD-NAVI.pkg with per-entry modifications.

Usage:
  python3 rebuild_pkg.py --pkg IN.pkg --out OUT.pkg [--mod NAME=FILE]...
                         [--group GROUPNAME] [--version VERSION] [--quiet]

Implements the documented recipe (guide §4 "Rebuild recipe"):
  1. The header is kept byte-identical except the per-entry `size` (u64BE
     @+0x88) and `offset` (u64BE @+0x90) fields, which are re-packed for the
     new layout. Group descriptors, order and header_size are preserved.
     With --version, each group's version counted-string is additionally
     rewritten in place (fixed 32-byte slot; header_size stays unchanged).
  2. Entry data is rewritten contiguous in table order (group order, then
     entry order) starting at header_size. Unmodified entries are streamed
     verbatim from the input; modifications replace one entry's payload.
  3. Each group's HASHLISTEX.DAT is regenerated from the original: header and
     records verbatim, CRC-32 field replaced only for modified entries
     (sentinel/orphan records keep their original value, with a warning).
  4. KEY_REVOKE is not added; whatever the original had is preserved as-is
     (absence is tolerated — guide §5).
  5. Entries that must stay byte-identical (bzImage, *.sign, linux.config_*)
     are REFUSED as modification targets — they cannot be re-signed.
Trailing bytes after the last entry (if any) are preserved at the end.

Stdlib only. The input is never modified. CRC-32 here is integrity, not
authentication (guide §3.4) — see CONTRIBUTING §7 / docs safety rules.
"""
import argparse
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pkgfmt import (E_SIZE, E_OFFSET, GD_ENTRY_BASE, HLX_NAME,
                    must_keep_identical, parse_header_region,
                    rebuild_hashlistex, write_group_version)

CHUNK = 1 << 20


def log(msg, quiet):
    if not quiet:
        print(msg)


def main():
    ap = argparse.ArgumentParser(description="repack an ALLUPD-NAVI.pkg with per-entry modifications")
    ap.add_argument("--pkg", required=True, help="input ALLUPD-NAVI.pkg")
    ap.add_argument("--out", required=True, help="output .pkg path")
    ap.add_argument("--mod", action="append", default=[],
                    help="NAME=FILE replacement (repeatable)")
    ap.add_argument("--group", help="restrict --mod and --version to this group "
                                    "name (needed when a name exists in >1 group)")
    ap.add_argument("--version",
                    help="rewrite the version field of every group to this "
                         "string (e.g. TG7CMM140-680). In-place counted-string "
                         "rewrite: the version slot is a fixed 32-byte region, "
                         "so the header size and all entry offsets are "
                         "unchanged. Combine with --group to set one group only.")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.pkg):
        sys.exit("error: no such file: %s" % args.pkg)
    if os.path.exists(args.out) and os.path.abspath(args.out) == os.path.abspath(args.pkg):
        sys.exit("error: --out must differ from --pkg")
    in_size = os.path.getsize(args.pkg)

    with open(args.pkg, "rb") as f:
        header_size = struct.unpack_from(">I", f.read(4), 0)[0]
        if header_size < 0x60 or header_size > 64 * 1024 * 1024:
            sys.exit("error: implausible header_size %d" % header_size)
        f.seek(0)
        hdr = f.read(header_size)
    try:
        header_size, groups = parse_header_region(hdr)
    except ValueError as e:
        sys.exit("error: header parse failed: %s" % e)

    # --- resolve modifications ------------------------------------------------
    mods = {}  # (group_name, entry_name) -> file path
    for spec in args.mod:
        if "=" not in spec:
            sys.exit("error: --mod wants NAME=FILE, got %r" % spec)
        name, path = spec.split("=", 1)
        if not os.path.isfile(path):
            sys.exit("error: mod file not found: %s" % path)
        if must_keep_identical(name):
            sys.exit("error: refusing to modify '%s' — signature-verified / "
                     "RSA-signed entries must stay byte-identical (recipe step 1)"
                     % name)
        if name == HLX_NAME:
            sys.exit("error: '%s' is regenerated automatically; modify data "
                     "entries instead" % name)
        hits = [(g.name, g) for g in groups
                for e in g.entries if e.name == name]
        if not hits:
            sys.exit("error: no entry named '%s' in the package" % name)
        if args.group:
            hits = [(gn, g) for gn, g in hits if gn == args.group]
            if not hits:
                sys.exit("error: no entry '%s' in group '%s'" % (name, args.group))
        if len(hits) > 1:
            sys.exit("error: '%s' exists in groups %s — pass --group"
                     % (name, [gn for gn, _ in hits]))
        mods[(hits[0][0], name)] = path

    # --- per-group plans ------------------------------------------------------
    # Read original HASHLISTEX blobs and compute new CRCs for modified entries.
    hlxBlobs = {}
    with open(args.pkg, "rb") as f:
        for g in groups:
            for e in g.entries:
                if e.name == HLX_NAME:
                    f.seek(e.offset)
                    hlxBlobs[g.name] = f.read(e.size)

    new_crcs = {}   # group -> {entry_name: crc}
    for (gname, ename), path in mods.items():
        with open(path, "rb") as f:
            data = f.read()
        new_crcs.setdefault(gname, {})[ename] = zlib.crc32(data) & 0xFFFFFFFF

    hlxCrcs_by_group = {}
    for gname, blob in hlxBlobs.items():
        crc_map = dict(new_crcs.get(gname, {}))
        # existing record CRCs are kept verbatim by rebuild_hashlistex except
        # for the names in crc_map; pass an empty dict for groups w/o mods.
        def _warn(msg):
            log("warning: " + msg, args.quiet)
        hlxCrcs_by_group[gname] = (blob, crc_map)

    # --- layout: contiguous in table order from header_size -------------------
    hdr = bytearray(hdr)

    # --- optional: rewrite the per-group version field(s) in the header ------
    # The version slot is a fixed-size region, so this never changes header_size
    # or entry offsets; it is applied to the header buffer before the layout pass.
    if args.version:
        target = groups
        if args.group:
            target = [g for g in groups if g.name == args.group]
            if not target:
                sys.exit("error: --group '%s' matches no group" % args.group)
        old_vers = [(g.name, g.version) for g in target]
        try:
            for g in target:
                write_group_version(hdr, g.goff, args.version)
        except ValueError as e:
            sys.exit("error: %s" % e)
        for name, old in old_vers:
            log("  version %s: %r -> %r" % (name, old, args.version), args.quiet)

    plan = []  # (entry, source) source = ("mod", path) | ("orig",) | ("hlx", bytes)
    cursor = header_size
    for g in groups:
        for e in g.entries:
            key = (g.name, e.name)
            if key in mods:
                size = os.path.getsize(mods[key])
                source = ("mod", mods[key])
            elif e.name == HLX_NAME and g.name in hlxBlobs:
                blob, crc_map = hlxCrcs_by_group[g.name]

                def _warn(msg):
                    log("warning: " + msg, args.quiet)
                entry_names = {x.name for x in g.entries}
                blob = rebuild_hashlistex(blob, crc_map, g.name,
                                          entry_names=entry_names, warn=_warn)
                size = len(blob)
                source = ("hlx", blob)
            else:
                size = e.size
                source = ("orig",)
            struct.pack_into(">Q", hdr, e.goff + GD_ENTRY_BASE + e.idx * 152 + E_SIZE, size)
            struct.pack_into(">Q", hdr, e.goff + GD_ENTRY_BASE + e.idx * 152 + E_OFFSET, cursor)
            plan.append((e, source))
            cursor += size

    # trailing bytes after the last entry of the original (if any) are preserved
    trailing = b""
    orig_data_end = max((e.offset + e.size for g in groups for e in g.entries),
                        default=header_size)
    if in_size > orig_data_end:
        with open(args.pkg, "rb") as f:
            f.seek(orig_data_end)
            trailing = f.read(in_size - orig_data_end)
        log("warning: preserving %d trailing byte(s) at the end" % len(trailing),
            args.quiet)

    # --- write output ----------------------------------------------------------
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "wb") as out, open(args.pkg, "rb") as f:
        out.write(hdr)
        for e, source in plan:
            if source[0] == "mod":
                with open(source[1], "rb") as mf:
                    while True:
                        chunk = mf.read(CHUNK)
                        if not chunk:
                            break
                        out.write(chunk)
            elif source[0] == "hlx":
                out.write(source[1])
            else:
                f.seek(e.offset)
                left = e.size
                while left > 0:
                    chunk = f.read(min(CHUNK, left))
                    if not chunk:
                        sys.exit("error: short read on entry '%s'" % e.name)
                    out.write(chunk)
                    left -= len(chunk)
        if trailing:
            out.write(trailing)

    out_size = os.path.getsize(args.out)
    log("rebuild: %d -> %d B (delta %+d)" % (in_size, out_size, out_size - in_size),
        args.quiet)
    for (gname, ename), path in sorted(mods.items()):
        with open(path, "rb") as f:
            newc = zlib.crc32(f.read()) & 0xFFFFFFFF
        old = None
        for g in groups:
            if g.name == gname:
                for e in g.entries:
                    if e.name == ename:
                        old = e.size
        log("  modified %s/%s: size %s -> %d, new CRC %08x"
            % (gname, ename, old, os.path.getsize(path), newc), args.quiet)
    log("HASHLISTEX regenerated for groups: %s"
        % (sorted(hlxBlobs.keys()) or "none"), args.quiet)
    sys.exit(0)


if __name__ == "__main__":
    main()