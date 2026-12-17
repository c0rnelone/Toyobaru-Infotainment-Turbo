#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_pkg_v2.py  --  Reconstruye ALLUPD-NAVI.pkg con DOS grupos (NAVIHVOS + NAVILRFS).

Contexto / autorizacion:
    Procedimiento de interoperabilidad USB para la head unit Denso CP1 del coche
    personal del propietario, usando el mecanismo oficial de actualizacion USB del
    fabricante y formatos de fichero observables en material que poseemos. Sin
    exploits, sin bypass de firma (el contenedor original v14 no lleva firma al final:
    rsa_key_idx @0x44 == 0; se verifica y se preserva).

Que hace:
    - Abre el pkg fuente *por streaming* desde el ZIP del update v14
      (entrada MSOC/TG1CMM/ALLUPD-NAVI.pkg), SIN re-descargar nada y SIN extraerlo
      entero a disco (seek por offsets re-parseados de la cabecera).
    - Copia byte-identicamente las entradas de DOS grupos del original:
          grupo NAVIHVOS  (las mismas entradas del v0, salvo hmvup.sh)
          grupo NAVILRFS  (Linux_rfs.img + HASHLISTEX.DAT del grupo)
      No se hardcodea la lista de entradas: se copia tal cual del original (nombres,
      tipos, orden, tamanos) para garantizar identidad de bytes.
    - Sustituye el contenido de hmvup.sh (34 B en el original) por hmvup_v2.sh.
    - Recalcula HASHLISTEX.DAT de CADA grupo replicando EXACTAMENTE el patron del
      original de ese grupo (mismo numero de registros, mismo orden, mismos nombres y
      mismo relleno de cada registro), substituyendo solo el CRC-32 por el recalculado
      sobre el contenido final. No se auto-referencia salvo que el original lo hiciera.
    - Re-maqueta los offsets de forma estrictamente contigua y sin huecos:
          header_size + suma(sizes) == tamano total del fichero  (exacto).
    - Pone la version de AMBOS grupos a 'TG7CMM132-980' (13 chars, charset [-0-9A-Z]).
    - Preserva byte a byte la cabecera fija del original [0x00..0x5C) (TAG 'TIFF'@0x54,
      aes_key_idx@0x40==0, rsa_key_idx@0x44==0, platform 'NAVI', release, etc.),
      cambiando unicamente group_count@0x58 := 2, los group_offsets@0x5C y header_size@0x00.
    - Deja el arbol del stick: REPRO_MNG.csv (identico al v0) + MSOC/TG7CMM/ALLUPD-NAVI.pkg.

Reglas de ejecucion: es python local; construir ~3.7 GB esta permitido. No toca red.
Ejecutar con  python3 -I  (el ZIP es dato no confiable; no importes desde su carpeta).

NOTA DE ENTORNO: este builder NO se pudo ejecutar en la sesion sandbox donde se escribio
(se bloqueo el acceso de lectura al ZIP fuente y la ejecucion de python). Ejecutalo tu en
el equipo real; ver README_v2.md y validate_run.log.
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
# Constantes del formato (contenedor TIFF-like, big-endian).
# ----------------------------------------------------------------------------
TAG = b"TIFF"
HDR_SIZE_OFF        = 0x00   # u32BE: tamano total de la region de cabecera (metadatos)
HDR_AES_KEY_OFF     = 0x40   # u32BE: aes_key_idx  (debe ser 0)
HDR_RSA_KEY_OFF     = 0x44   # u32BE: rsa_key_idx  (debe ser 0 -> sin firma al final)
HDR_TAG_OFF         = 0x54   # 'TIFF'
HDR_GROUPCOUNT_OFF  = 0x58   # u32BE
HDR_GROUPOFFSETS_OFF= 0x5C   # u32BE[group_count]  (offset absoluto de cada descriptor)
HDR_FIXED_LEN       = 0x5C   # se copia verbatim [0x00..0x5C); group_offsets empiezan aqui

# Descriptor de grupo:
GD_NAME_LEN   = 0x00   # u32BE
GD_NAME_BYTES = 0x04   # cap 32  -> termina en 0x24
GD_NAME_CAP   = 32
GD_VER_LEN    = 0x24   # u32BE
GD_VER_BYTES  = 0x28   # cap 32  -> termina en 0x48
GD_VER_CAP    = 32
GD_ENTRYCOUNT = 0x48   # u32BE   -> termina en 0x4C
GD_ENTRY_BASE = 0x4C   # primera entrada
GD_HEADER_LEN = 0x4C

# Entrada (152 B):
ENTRY_SIZE   = 152     # 0x98
E_NAME_LEN   = 0x00    # u32BE
E_NAME_BYTES = 0x04    # cap 128 -> termina en 0x84
E_NAME_CAP   = 128
E_TYPE       = 0x84    # u32BE   -> termina en 0x88
E_SIZE       = 0x88    # u64BE   -> termina en 0x90
E_OFFSET     = 0x90    # u64BE   -> termina en 0x98

# HASHLISTEX.DAT:
HLX_HDR = struct.Struct(">4H8x")  # 16 B reales: 4H + 8 reservados a cero: el header real ocupa 16 B (8 de >4H + 8 reservados); usar hsz del fichero          # (16, count, 160, 0x8000)
HLX_REC = 160
HLX_CRC_OFF = 128                       # CRC-32 be32 en [128:132]; relleno en [132:160]

# Version objetivo de AMBOS grupos:
TARGET_VERSION = "TG7CMM132-980"
VERSION_CHARSET = set("-0123456789ABCDEFGHJKLMNPRSTUVWXYZ")  # [-0-9A-Z] sin I/O/Q

CHUNK = 1 << 20  # 1 MiB

# Tamanos esperados (chequeos blandos; no abortan si el original difiere, solo avisan).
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
        raise ValueError("version '%s' no tiene 13 chars (%d)" % (v, len(v)))
    bad = [c for c in v if c not in VERSION_CHARSET]
    if bad:
        raise ValueError("version '%s' tiene chars fuera de [-0-9A-Z] sin I/O/Q: %r" % (v, bad))


# ----------------------------------------------------------------------------
# Fuente del pkg dentro del ZIP: seek real si esta STORED, forward-only si DEFLATE.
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
            raise SystemExit("Entrada %r no encontrada en %s. .pkg disponibles: %r"
                             % (entry_name, zip_path, names))
        self.size = self.info.file_size
        self.stored = (self.info.compress_type == zipfile.ZIP_STORED)
        if self.stored:
            # Acceso aleatorio real sobre el fichero ZIP (rapido, sin descomprimir).
            self.raw = open(zip_path, "rb")
            self.data_start = self._data_offset()
            self.f = None
        else:
            # Solo forward; reabrimos para "rebobinar".
            self.raw = None
            self.f = self.zf.open(self.info, "r")
        self.pos = 0

    def _data_offset(self):
        self.raw.seek(self.info.header_offset)
        lh = self.raw.read(30)
        if lh[:4] != b"PK\x03\x04":
            raise SystemExit("Local header ZIP invalido para %r" % self.entry_name)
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
            # rebobinado: reabrir stream (lento, pero las pasadas van en orden ascendente)
            self.f.close()
            self.f = self.zf.open(self.info, "r")
            self.pos = 0
        skip = off - self.pos
        while skip > 0:
            c = self.f.read(min(skip, CHUNK))
            if not c:
                raise EOFError("skip mas alla del fin del pkg")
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
                raise EOFError("EOF leyendo %d B @%d" % (n, off))
            out += c
        return bytes(out)

    def stream(self, off, n, sink):
        """Envia n bytes desde off a sink(chunk)."""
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
# Parseo de counted-strings y de la cabecera / grupos / entradas del original.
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
        self.raw = raw  # bytes del registro de 152 B original (para preservar campos no usados)


class Group:
    def __init__(self, name, version, entries, desc_hdr=None):
        self.name = name
        self.version = version
        self.entries = entries
        # Bytes [goff : goff+0x4C) del descriptor original (nombre/version/entry_count
        # + cualquier campo no documentado). Se usa como base para no perder nada.
        self.desc_hdr = desc_hdr


def parse_header(src):
    # header_size primero
    first = src.read_exact(0, 0x200 if src.size >= 0x200 else src.size)
    header_size = struct.unpack_from(">I", first, HDR_SIZE_OFF)[0]
    if header_size < HDR_GROUPOFFSETS_OFF + 4 or header_size > 64 * 1024 * 1024:
        raise SystemExit("header_size sospechoso: %d" % header_size)
    hdr = src.read_exact(0, header_size)

    if hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4] != TAG:
        raise SystemExit("TAG 'TIFF' no encontrado @0x54 (encontrado %r)"
                         % hdr[HDR_TAG_OFF:HDR_TAG_OFF + 4])
    aes = struct.unpack_from(">I", hdr, HDR_AES_KEY_OFF)[0]
    rsa = struct.unpack_from(">I", hdr, HDR_RSA_KEY_OFF)[0]
    if rsa != 0:
        raise SystemExit("rsa_key_idx@0x44 != 0 en el original (=%d): el original v14 "
                         "deberia no llevar firma; abortando por seguridad." % rsa)
    if aes != 0:
        log("AVISO: aes_key_idx@0x40 = %d (se esperaba 0)" % aes)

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
        log("  grupo[%d] '%s' version='%s' entradas=%d" % (gi, name, version, ecount))
    return hdr, header_size, groups


# ----------------------------------------------------------------------------
# HASHLISTEX: parseo del patron original + reconstruccion con CRCs nuevos.
# ----------------------------------------------------------------------------
def parse_hashlistex(blob):
    if len(blob) < HLX_HDR.size:
        raise ValueError("HASHLISTEX demasiado corto")
    a, count, recsz, flag = HLX_HDR.unpack_from(blob, 0)
    if recsz != HLX_REC:
        raise ValueError("HASHLISTEX record size %d != 160" % recsz)
    recs = []
    off = a  # hsz del propio fichero (16)
    for i in range(count):
        rec = blob[off:off + HLX_REC]
        if len(rec) < HLX_REC:
            raise ValueError("HASHLISTEX registro %d truncado" % i)
        name = rec[:HLX_CRC_OFF].split(b"\x00", 1)[0].decode("latin-1")
        recs.append((name, bytearray(rec)))  # guardamos el registro original completo
        off += HLX_REC
    return (a, count, recsz, flag), recs


def rebuild_hashlistex(blob, crc_by_name, group_name):
    """Replica el HASHLISTEX original substituyendo solo el CRC de cada registro."""
    (a, count, recsz, flag), recs = parse_hashlistex(blob)
    out = bytearray()
    out += HLX_HDR.pack(a, count, recsz, flag)   # cabecera identica al original
    for name, rec in recs:
        if name not in crc_by_name:
            raise SystemExit("HASHLISTEX de '%s' referencia '%s' pero no tengo su CRC "
                             "(auto-referencia o entrada ausente)" % (group_name, name))
        struct.pack_into(">I", rec, HLX_CRC_OFF, crc_by_name[name] & 0xFFFFFFFF)
        out += rec
    # tamano identico al original (no cambia el numero ni tamano de registros)
    if len(out) != len(blob):
        raise SystemExit("HASHLISTEX reconstruido de '%s' cambio de tamano (%d -> %d)"
                         % (group_name, len(blob), len(out)))
    return bytes(out)


# ----------------------------------------------------------------------------
# Construccion de un descriptor de grupo nuevo (version + offsets re-maquetados).
# ----------------------------------------------------------------------------
def build_group_descriptor(name, version, entries, base_hdr):
    n = len(entries)
    buf = bytearray(GD_HEADER_LEN + n * ENTRY_SIZE)
    # Partir del descriptor original (preserva campos no documentados del grupo).
    if base_hdr is not None and len(base_hdr) == GD_HEADER_LEN:
        buf[0:GD_HEADER_LEN] = base_hdr
    nb = name.encode("latin-1")
    vb = version.encode("latin-1")
    if len(nb) > GD_NAME_CAP or len(vb) > GD_VER_CAP:
        raise ValueError("nombre/version excede cap")
    # Limpiar las regiones cap de nombre y version antes de reescribir.
    buf[GD_NAME_BYTES:GD_NAME_BYTES + GD_NAME_CAP] = b"\x00" * GD_NAME_CAP
    buf[GD_VER_BYTES:GD_VER_BYTES + GD_VER_CAP] = b"\x00" * GD_VER_CAP
    struct.pack_into(">I", buf, GD_NAME_LEN, len(nb))
    buf[GD_NAME_BYTES:GD_NAME_BYTES + len(nb)] = nb
    struct.pack_into(">I", buf, GD_VER_LEN, len(vb))
    buf[GD_VER_BYTES:GD_VER_BYTES + len(vb)] = vb
    struct.pack_into(">I", buf, GD_ENTRYCOUNT, n)
    for i, e in enumerate(entries):
        base = GD_ENTRY_BASE + i * ENTRY_SIZE
        # Partimos del registro ORIGINAL de 152 B (preserva cualquier campo no documentado)
        buf[base:base + ENTRY_SIZE] = e.raw
        # y re-escribimos nombre/type/size/offset con los valores finales.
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
    ap = argparse.ArgumentParser(description="Reconstruye ALLUPD-NAVI.pkg con 2 grupos.")
    ap.add_argument("--zip", default="/home/ian/fw-intake/gr86_rb_update_2025_GR86_HU_A_14.zip",
                    help="ZIP del update v14 (fuente, solo lectura).")
    ap.add_argument("--entry", default="MSOC/TG1CMM/ALLUPD-NAVI.pkg",
                    help="Entrada del pkg original dentro del ZIP.")
    ap.add_argument("--hmvup", default=os.path.join(here, "hmvup_v2.sh"),
                    help="Script hmvup_v2.sh que sustituye al hmvup.sh original.")
    ap.add_argument("--repro", default="/home/ian/fw-intake/dump-pkg/stick/REPRO_MNG.csv",
                    help="REPRO_MNG.csv del v0 (se copia identico).")
    ap.add_argument("--out-stick", default=os.path.join(here, "stick"),
                    help="Directorio raiz del stick de salida.")
    ap.add_argument("--groups", default="NAVIHVOS,NAVILRFS",
                    help="Nombres de los grupos a incluir, en orden.")
    args = ap.parse_args()

    validate_version(TARGET_VERSION)

    want = [g.strip() for g in args.groups.split(",") if g.strip()]
    out_pkg = os.path.join(args.out_stick, "MSOC", "TG7CMM", "ALLUPD-NAVI.pkg")
    os.makedirs(os.path.dirname(out_pkg), exist_ok=True)

    with open(args.hmvup, "rb") as fh:
        hmvup_bytes = fh.read()
    log("hmvup_v2.sh: %d B (original hmvup.sh = 34 B)" % len(hmvup_bytes))

    src = PkgSource(args.zip, args.entry)
    try:
        hdr, orig_header_size, groups = parse_header(src)
        gmap = {g.name: g for g in groups}
        for name in want:
            if name not in gmap:
                raise SystemExit("Grupo requerido '%s' no esta en el original (%s)"
                                 % (name, list(gmap)))

        sel = [gmap[name] for name in want]

        # --- Leer los HASHLISTEX originales de cada grupo (en orden ascendente de offset) ---
        hlx_blob = {}   # name_grupo -> bytes del HASHLISTEX original
        hlx_entry = {}  # name_grupo -> Entry del HASHLISTEX
        to_read = []
        for g in sel:
            for e in g.entries:
                if e.name == "HASHLISTEX.DAT":
                    to_read.append((e.offset, g.name, e))
        for off, gname, e in sorted(to_read):
            hlx_blob[gname] = src.read_exact(e.offset, e.size)
            hlx_entry[gname] = e
            log("HASHLISTEX de '%s': %d B @0x%x" % (gname, e.size, e.offset))

        # --- Determinar contenido final + CRC de cada entrada ---
        # Entradas "generadas" (no se copian del original): hmvup.sh, HASHLISTEX.DAT.
        # Para el resto el contenido es byte-identico al original.
        # Primero CRC de todo lo copiado y de hmvup; luego construimos los HASHLISTEX.
        crc_by_group = {g.name: {} for g in sel}

        # CRC de hmvup (contenido nuevo)
        hmvup_crc = zlib.crc32(hmvup_bytes) & 0xFFFFFFFF

        # Recorremos entradas copiadas en orden ascendente de offset original (forward-only ok).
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
                log("AVISO: %s size=%d != esperado %d" % (e.name, e.size, EXPECT[e.name]))

        # --- Construir HASHLISTEX nuevos por grupo ---
        new_hlx = {}
        for g in sel:
            if g.name in hlx_blob:
                new_hlx[g.name] = rebuild_hashlistex(hlx_blob[g.name],
                                                     crc_by_group[g.name], g.name)

        # --- Preparar nuevas entradas (tamanos finales) y layout contiguo ---
        # Tamano final por entrada: original salvo hmvup.sh (len nuevo) y HASHLISTEX (igual).
        # Construir descriptores para saber header_size, luego asignar offsets.
        # 1) clonar entradas con tamanos finales (offset se asigna despues).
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
        # construir descriptores con offsets provisionales (0); recalcular tras conocer header_size
        descs = [build_group_descriptor(g.name, g.version, g.entries, g.desc_hdr)
                 for g in final_groups]
        group_offsets = []
        cur = desc_start
        for d in descs:
            group_offsets.append(cur)
            cur += len(d)
        header_size = cur  # fin del ultimo descriptor = primer offset de datos

        # 3) asignar offsets de datos contiguos en orden de tabla (grupo0 luego grupo1)
        data_off = header_size
        for g in final_groups:
            for e in g.entries:
                e.offset = data_off
                data_off += e.size
        total_size = data_off

        # 4) re-construir descriptores ya con offsets definitivos
        descs = [build_group_descriptor(g.name, g.version, g.entries, g.desc_hdr)
                 for g in final_groups]

        # 5) ensamblar cabecera final
        header = bytearray(header_size)
        header[0:HDR_FIXED_LEN] = fixed
        for i, off in enumerate(group_offsets):
            struct.pack_into(">I", header, HDR_GROUPOFFSETS_OFF + 4 * i, off)
        p = desc_start
        for d in descs:
            header[p:p + len(d)] = d
            p += len(d)
        struct.pack_into(">I", header, HDR_SIZE_OFF, header_size)

        # chequeos de la regla dura antes de escribir
        assert header_size + sum(e.size for g in final_groups for e in g.entries) == total_size
        # contigüidad estricta
        expect = header_size
        for g in final_groups:
            for e in g.entries:
                if e.offset != expect:
                    raise SystemExit("offset no contiguo en %s/%s" % (g.name, e.name))
                expect += e.size
        assert expect == total_size

        log("nuevo: header_size=%d group_count=%d group_offsets=%s total=%d"
            % (header_size, gcount, [hex(o) for o in group_offsets], total_size))

        # --- Escribir el pkg ---
        with open(out_pkg, "wb") as out:
            out.write(header)
            # entradas copiadas (stream del original) en orden ascendente de offset ORIGINAL
            copy_list = []
            gen_list = []
            # mapear entrada final -> entrada original (mismo nombre dentro del grupo/orden)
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
            # copiadas: leer forward-only por offset original ascendente, escribir por seek
            for oorig, onew, size in sorted(copy_list):
                out.seek(onew)
                def sink(c, o=out):
                    o.write(c)
                src.stream(oorig, size, sink)
            # generadas
            for onew, data in gen_list:
                out.seek(onew)
                out.write(data)
            out.flush()
            os.fsync(out.fileno())

        actual = os.path.getsize(out_pkg)
        if actual != total_size:
            raise SystemExit("tamano final %d != esperado %d" % (actual, total_size))
        log("OK escrito %s (%d B)" % (out_pkg, actual))

        # --- Copiar REPRO_MNG.csv identico ---
        repro_dst = os.path.join(args.out_stick, "REPRO_MNG.csv")
        shutil.copyfile(args.repro, repro_dst)
        log("REPRO_MNG.csv copiado a %s" % repro_dst)

        # --- Resumen ---
        log("\n=== RESUMEN ===")
        log("grupos: %s" % ", ".join("%s(v=%s,%d entradas)"
            % (g.name, g.version, len(g.entries)) for g in final_groups))
        log("hmvup.sh crc32 = 0x%08x (%d B)" % (hmvup_crc, len(hmvup_bytes)))
        if linux_rfs_md5:
            log("Linux_rfs.img md5 = %s" % linux_rfs_md5)
        log("header_size=%d total=%d  (header+sizes exactos)" % (header_size, total_size))
    finally:
        src.close()


if __name__ == "__main__":
    main()
