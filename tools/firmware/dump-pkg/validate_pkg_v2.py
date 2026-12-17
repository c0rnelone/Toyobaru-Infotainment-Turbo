#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
validate_pkg_v2.py  --  validador del pkg de 2 grupos producido por build_pkg_v2.py.

Comprueba, sobre el pkg CONSTRUIDO y contra el ORIGINAL (streaming desde el ZIP v14):
  1. Cabecera: TAG 'TIFF'@0x54; aes_key_idx@0x40 == 0; rsa_key_idx@0x44 == 0.
  2. group_count == 2, nombres esperados (NAVIHVOS, NAVILRFS) en orden.
  3. Version de AMBOS grupos == 'TG7CMM132-980' (13 chars, charset [-0-9A-Z] sin I/O/Q).
  4. Regla de tamano EXACTA: header_size + suma(sizes) == tamano del fichero,
     y offsets ESTRICTAMENTE contiguos desde header_size (sin huecos).
  5. HASHLISTEX por grupo verificado al 100%: cabecera (16,count,160,0x8000) y,
     por cada registro, CRC-32 recomputado sobre el contenido final == CRC almacenado.
     Ademas: ausencia de auto-referencia si el original del grupo no la tenia.
  6. Entradas byte-identicas al original salvo hmvup.sh (md5 por entrada). hmvup.sh
     debe DIFERIR del original y COINCIDIR con hmvup_v2.sh.
  7. Linux_rfs.img: md5 comparado contra el md5 conocido del index (v14_meta.json);
     si no se encuentra en el index, se compara contra el md5 del original re-stremeado.

Ejecutar con  python3 -I  (lee el ZIP, dato no confiable).

NOTA DE ENTORNO: no se pudo ejecutar en la sesion sandbox donde se escribio
(bloqueo de lectura del ZIP y de ejecucion de python). Ejecutalo en el equipo real;
su salida se guarda en validate_run.log.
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

HLX_HDR = struct.Struct(">4H")  # OJO: el header real ocupa 16 B (8 de >4H + 8 reservados); usar hsz del fichero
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


# -------- fuente del pkg dentro del ZIP (seek si STORED, forward si DEFLATE) ----
class ZipPkgSource:
    def __init__(self, zip_path, entry_name):
        self.zf = zipfile.ZipFile(zip_path, "r")
        try:
            self.info = self.zf.getinfo(entry_name)
        except KeyError:
            raise SystemExit("Entrada %r no esta en %s" % (entry_name, zip_path))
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


# -------- parseo comun --------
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
        raise SystemExit("TAG 'TIFF' ausente @0x54")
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
    """Busca el md5 de `filename` en v14_meta.json (estructura desconocida -> heuristica)."""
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
            # caso tipico: {"name": "...", "md5": "..."} o {"Linux_rfs.img": {"md5": ...}}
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
    ap.add_argument("--zip", default="/home/ian/fw-intake/gr86_rb_update_2025_GR86_HU_A_14.zip")
    ap.add_argument("--entry", default="MSOC/TG1CMM/ALLUPD-NAVI.pkg")
    ap.add_argument("--hmvup", default=os.path.join(here, "hmvup_v2.sh"))
    ap.add_argument("--meta", default="/home/ian/fw-intake/gr86/v14_meta.json")
    args = ap.parse_args()

    r = Reporter()
    print("validate_pkg_v2: pkg=%s" % args.pkg)

    if not os.path.exists(args.pkg):
        r.fail("el pkg construido no existe: %s" % args.pkg)
        print("\nRESULTADO: FAIL (%d/%d checks)" % (r.checks - r.failures, r.checks))
        sys.exit(2)

    filesize = os.path.getsize(args.pkg)
    header_size, hdr = read_new_header(args.pkg)
    gcount, goffs, groups = parse_header_bytes(hdr)

    # 1. cabecera
    r.expect(hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4] == TAG, "TAG 'TIFF' @0x54")
    aes = struct.unpack_from(">I", hdr, HDR_AES_KEY_OFF)[0]
    rsa = struct.unpack_from(">I", hdr, HDR_RSA_KEY_OFF)[0]
    r.expect(aes == 0, "aes_key_idx@0x40 == 0 (=%d)" % aes)
    r.expect(rsa == 0, "rsa_key_idx@0x44 == 0 (=%d) [sin firma al final]" % rsa)

    # 2. group_count y nombres
    r.expect(gcount == 2, "group_count == 2 (=%d)" % gcount)
    names = [g.name for g in groups]
    r.expect(names == EXPECT_GROUPS, "grupos == %s (=%s)" % (EXPECT_GROUPS, names))

    # 3. versiones
    for g in groups:
        okv = (g.version == TARGET_VERSION and len(g.version) == 13
               and all(c in VERSION_CHARSET for c in g.version))
        r.expect(okv, "version de '%s' == '%s' valida (='%s')"
                 % (g.name, TARGET_VERSION, g.version))

    # 4. regla de tamano exacta + contiguidad
    total = header_size + sum(e.size for g in groups for e in g.entries)
    r.expect(total == filesize, "header_size+sizes == filesize (%d == %d)" % (total, filesize))
    expect_off = header_size
    contig = True
    for g in groups:
        for e in g.entries:
            if e.offset != expect_off:
                contig = False
                print("        hueco/desorden en %s/%s: offset=%d esperado=%d"
                      % (g.name, e.name, e.offset, expect_off))
            expect_off += e.size
    r.expect(contig, "offsets estrictamente contiguos desde header_size")
    r.expect(expect_off == filesize, "ultimo offset+size == filesize (%d==%d)" % (expect_off, filesize))

    # abrir original
    src = ZipPkgSource(args.zip, args.entry)
    try:
        ohs = struct.unpack(">I", src.read_exact(0, 4))[0]
        ohdr = src.read_exact(0, ohs)
        _, _, ogroups = parse_header_bytes(ohdr)
        omap = {g.name: {e.name: e for e in g.entries} for g in ogroups}

        # hmvup_v2.sh md5 de referencia
        with open(args.hmvup, "rb") as fh:
            hmvup_ref = fh.read()
        hmvup_md5 = hashlib.md5(hmvup_ref).hexdigest()

        # 6. byte-identidad por entrada (+ hmvup especial) ; recogemos crc/md5 nuevos
        new_crc = {}   # (gname, ename) -> crc32 del contenido nuevo
        for g in groups:
            for e in g.entries:
                nmd5, ncrc = md5_crc_file_range(args.pkg, e.offset, e.size)
                new_crc[(g.name, e.name)] = ncrc
                if e.name == "HASHLISTEX.DAT":
                    continue  # se valida en el bloque 5
                oe = omap.get(g.name, {}).get(e.name)
                if e.name == "hmvup.sh":
                    r.expect(nmd5 == hmvup_md5,
                             "hmvup.sh == hmvup_v2.sh (md5 %s)" % nmd5[:12])
                    if oe is not None:
                        omd5, _ = src.md5_crc(oe.offset, oe.size)
                        r.expect(nmd5 != omd5, "hmvup.sh DIFIERE del original (34 B)")
                    continue
                if oe is None:
                    r.fail("entrada '%s/%s' no existe en el original" % (g.name, e.name))
                    continue
                r.expect(e.size == oe.size,
                         "%s/%s size == original (%d)" % (g.name, e.name, e.size))
                omd5, _ = src.md5_crc(oe.offset, oe.size)
                r.expect(nmd5 == omd5,
                         "%s/%s byte-identica al original" % (g.name, e.name))

        # 5. HASHLISTEX por grupo
        for g in groups:
            hlx_e = next((e for e in g.entries if e.name == "HASHLISTEX.DAT"), None)
            if hlx_e is None:
                print("        grupo '%s' sin HASHLISTEX.DAT (ok si el original tampoco)" % g.name)
                oe = omap.get(g.name, {}).get("HASHLISTEX.DAT")
                r.expect(oe is None, "grupo '%s' sin HASHLISTEX (igual que original)" % g.name)
                continue
            blob = md5_crc_file_range  # placeholder; leemos los bytes directamente
            with open(args.pkg, "rb") as f:
                f.seek(hlx_e.offset)
                blob = f.read(hlx_e.size)
            a, count, recsz, flag = HLX_HDR.unpack_from(blob, 0)
            r.expect((a, recsz, flag) == (16, 160, 0x8000),
                     "HASHLISTEX '%s' cabecera (16,%d,160,0x8000)" % (g.name, count))
            r.expect(len(blob) == a + count * HLX_REC,
                     "HASHLISTEX '%s' tamano coherente con count=%d" % (g.name, count))
            # referencia: nombres del HASHLISTEX ORIGINAL del grupo (para auto-ref)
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
            off = a  # hsz del propio fichero (16)
            for i in range(count):
                rec = blob[off: off + HLX_REC]
                off += HLX_REC
                rname = rec[:HLX_CRC_OFF].split(b"\x00", 1)[0].decode("latin-1")
                rcrc = struct.unpack_from(">I", rec, HLX_CRC_OFF)[0]
                if rname == "HASHLISTEX.DAT":
                    new_selfref = True
                key = (g.name, rname)
                if key not in new_crc:
                    print("        HASHLISTEX '%s' referencia '%s' ausente del grupo"
                          % (g.name, rname))
                    allok = False
                    continue
                if new_crc[key] != rcrc:
                    print("        CRC mismatch %s/%s: hashlistex=0x%08x real=0x%08x"
                          % (g.name, rname, rcrc, new_crc[key]))
                    allok = False
            r.expect(allok, "HASHLISTEX '%s': todos los CRC-32 correctos (%d regs)"
                     % (g.name, count))
            r.expect(new_selfref == orig_selfref,
                     "HASHLISTEX '%s': auto-referencia == original (%s)"
                     % (g.name, orig_selfref))

        # 7. Linux_rfs.img md5 contra index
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
                             "Linux_rfs.img md5 == original re-stremeado (%s) "
                             "[meta no disponible]" % omd5[:12])
                else:
                    r.fail("no hay referencia de md5 para Linux_rfs.img")
        else:
            r.fail("NAVILRFS/Linux_rfs.img no encontrado")
    finally:
        src.close()

    print("\nRESULTADO: %s (%d/%d checks OK)"
          % ("PASS" if r.failures == 0 else "FAIL", r.checks - r.failures, r.checks))
    sys.exit(0 if r.failures == 0 else 1)


if __name__ == "__main__":
    main()
