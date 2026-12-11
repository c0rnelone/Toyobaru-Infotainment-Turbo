#!/usr/bin/env python3
"""Parser mínimo DLT (COVESA Diagnostic Log and Trace).
Lee ficheros .dlt y emite líneas: FECHA|ECUID|APPID|CTID|MCNT|TEXTO
Formato: https://www.eclipse.org/dlt/doc/help/ (DLT Storage + Standard Header v1)
"""
from datetime import datetime, timezone
import glob
import os
import struct
import sys

STORAGE_HDR_LEN = 16


def clean_text(b):
    """Extrae texto imprimible de un buffer binario."""
    t = b.decode("utf-8", "ignore").replace("\x00", " ").strip()
    return "".join(c if (32 <= ord(c) < 127 or c == "\n") else "." for c in t).strip()


def parse_verbose_payload(buf, noar, msbf):
    """Decodifica argumentos DLT verbose habituales (STRG/RAW/INT/UINT/BOOL/FLOA)."""
    endian = ">" if msbf else "<"
    p = 0
    n = len(buf)
    parts = []
    for _ in range(noar):
        if p + 4 > n:
            return None
        tinfo = struct.unpack_from(endian + "I", buf, p)[0]
        p += 4
        tyle = tinfo & 0x0F
        is_bool = bool(tinfo & 0x0010)
        is_sint = bool(tinfo & 0x0020)
        is_uint = bool(tinfo & 0x0040)
        is_floa = bool(tinfo & 0x0080)
        is_strg = bool(tinfo & 0x0200)
        is_rawd = bool(tinfo & 0x0400)
        has_vari = bool(tinfo & 0x0800)
        if has_vari:
            if p + 2 > n:
                return None
            vlen = struct.unpack_from(endian + "H", buf, p)[0]
            p += 2 + vlen
            if p > n:
                return None
        if is_strg or is_rawd:
            if p + 2 > n:
                return None
            slen = struct.unpack_from(endian + "H", buf, p)[0]
            p += 2
            if p + slen > n:
                return None
            raw = buf[p : p + slen]
            p += slen
            parts.append(clean_text(raw) if is_strg else raw.hex())
        elif is_bool:
            if p + 1 > n:
                return None
            parts.append("true" if buf[p] else "false")
            p += 1
        elif is_sint or is_uint or is_floa:
            size_map = {1: 1, 2: 2, 3: 4, 4: 8}
            sz = size_map.get(tyle)
            if not sz or p + sz > n:
                return None
            if is_floa and sz in (4, 8):
                fmt = "f" if sz == 4 else "d"
            elif is_sint:
                fmt = {1: "b", 2: "h", 4: "i", 8: "q"}[sz]
            else:
                fmt = {1: "B", 2: "H", 4: "I", 8: "Q"}[sz]
            val = struct.unpack_from(endian + fmt, buf, p)[0]
            p += sz
            parts.append(str(val))
        else:
            return None
    return " ".join(x for x in parts if x)


def parse_file(path, out):
    with open(path, "rb") as fh:
        data = fh.read()
    n = len(data)
    pos = 0
    while pos + STORAGE_HDR_LEN + 4 <= n:
        if data[pos : pos + 4] != b"DLT\x01":
            nxt = data.find(b"DLT\x01", pos + 1)
            if nxt == -1:
                break
            pos = nxt
            continue

        sec, usec = struct.unpack_from("<Ii", data, pos + 4)
        st_ecu = data[pos + 12 : pos + 16].decode("latin1").strip("\x00")

        std_start = pos + STORAGE_HDR_LEN
        htyp = data[std_start]
        mcnt = data[std_start + 1]
        leng = struct.unpack_from(">H", data, std_start + 2)[0]
        if leng < 4 or std_start + leng > n:
            pos += 4
            continue

        msg = data[std_start : std_start + leng]
        ueh = bool(htyp & 0x01)
        msbf = bool(htyp & 0x02)
        weid = bool(htyp & 0x04)
        wsid = bool(htyp & 0x08)
        wtms = bool(htyp & 0x10)

        p = 4
        ecuid = st_ecu
        if weid and p + 4 <= leng:
            ecuid = msg[p : p + 4].decode("latin1").strip("\x00") or st_ecu
            p += 4
        if wsid and p + 4 <= leng:
            p += 4
        if wtms and p + 4 <= leng:
            p += 4

        appid = ctid = ""
        verb = False
        noar = 0
        if ueh and p + 10 <= leng:
            msin = msg[p]
            verb = bool(msin & 0x01)
            noar = msg[p + 1]
            appid = msg[p + 2 : p + 6].decode("latin1").strip("\x00")
            ctid = msg[p + 6 : p + 10].decode("latin1").strip("\x00")
            p += 10

        raw_payload = msg[p:]
        payload = None
        if verb and noar > 0:
            payload = parse_verbose_payload(raw_payload, noar, msbf)
        if not payload:
            payload = clean_text(raw_payload)

        if payload:
            try:
                ts = datetime.fromtimestamp(sec, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                fecha = f"{ts}.{max(0, usec):06d}"
            except (OSError, OverflowError, ValueError):
                fecha = f"{sec}.{usec:06d}"
            out.write(f"{fecha}|{ecuid}|{appid}|{ctid}|{mcnt}|{payload}\n")

        pos = std_start + leng


if __name__ == "__main__":
    indir = sys.argv[1]
    outfile = sys.argv[2]
    with open(outfile, "w", encoding="utf-8") as out:
        for f in sorted(glob.glob(os.path.join(indir, "**", "*.dlt"), recursive=True)):
            try:
                parse_file(f, out)
            except Exception:
                pass
    print("hecho:", outfile)
