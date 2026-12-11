#!/usr/bin/env python3
"""Parser mínimo DLT (COVESA Diagnostic Log and Trace).
Lee ficheros .dlt y emite líneas: FECHA|APPID|CTID|#SEQ|TEXTO
Formato: https://www.eclipse.org/dlt/doc/help/ (DLT Standard Transfer Protocol)
"""
import struct, sys, os, glob

def parse_payload(b):
    """Intenta extraer texto legible del payload."""
    out = []
    try:
        t = b.decode("utf-8", "ignore").strip("\x00").strip()
    except Exception:
        return ""
    # filtrar binarios feos: mantener imprimibles y espacios
    clean = "".join(c if (32 <= ord(c) < 127 or c == "\n") else "." for c in t)
    return clean

def parse_file(path, out):
    data = open(path, "rb").read()
    n = len(data)
    pos = 0
    while pos + 16 <= n:
        # cabecera estándar: "DLT" 0x01 + htyp ...
        if data[pos:pos+3] != b"DLT":
            # re-sincronizar: siguiente "DLT\x01"
            nxt = data.find(b"DLT\x01", pos + 1)
            if nxt == -1:
                break
            pos = nxt
            continue
        htyp = data[pos + 3]
        ueh = bool(htyp & 0x01)   # extended header
        # msws (big-endian) = longitud total del mensaje
        if not (htyp & 0x04):     # MSBF: long offsets (DLT siempre big-endian salvo flag LTMD)
            leng = struct.unpack_from(">H", data, pos + 4)[0]
        else:
            leng = struct.unpack(">H", data[pos+4:pos+6][::-1])[0]
        if leng < 16 or pos + leng > n:
            pos += 1
            continue
        msg = data[pos:pos+leng]
        # longs: len(4) cnt(2) (ts(4) si TS) ecuid(4)
        p = 4
        cnt = struct.unpack_from(">H", msg, 6)[0]
        p = 8
        ts = None
        if htyp & 0x02:
            ts = struct.unpack_from(">I", msg, p)[0]; p += 4
        ecuid = msg[p:p+4].decode("latin1"); p += 4
        appid = ctid = ""; seco = ""
        if ueh:
            mcnt = msg[p]; info = msg[p+1]
            appid = msg[p+2:p+6].decode("latin1").strip("\x00")
            ctid = msg[p+6:p+10].decode("latin1").strip("\x00")
            p += 10
            if info & 0x04:  # argument info
                seco = msg[p:p+4].decode("latin1"); p += 4
        payload = parse_payload(msg[p:])
        if payload:
            out.write(f"{ecuid}|{appid}|{ctid}|{cnt}|{payload}\n")
        pos += leng

if __name__ == "__main__":
    indir = sys.argv[1]
    outfile = sys.argv[2]
    with open(outfile, "w") as out:
        for f in sorted(glob.glob(os.path.join(indir, "**", "*.dlt"), recursive=True)):
            try:
                parse_file(f, out)
            except Exception:
                pass
    print("hecho:", outfile)
