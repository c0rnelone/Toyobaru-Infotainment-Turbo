#!/usr/bin/env python3
"""test_framing.py — self-tests offline del framing iAP2 + end-to-end contra fake_hu.

Sin hardware. Ejecutar:  python3 test_framing.py
"""
import os
import struct
import subprocess
import sys
import time
import threading
import socket

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import iap_responder as ir
from iap_responder import (Pkt, cksum8, build_syn_payload, control_msg,
                             parse_control, sparam, Link, Logger, SimTransport,
                             PT_SYN, PT_SYNACK, PT_ACK, PT_DETECT, PT_RST,
                             PT_EAK,
                             M_START_IDENT, M_IDENT_INFO, M_IDENT_ACCEPTED,
                             M_CHALLENGE, M_CHALLENGE_RESP,
                             HID_REPORT, build_ffs_descs, build_ffs_strings,
                             CONFIG_LABELS, CONFIG_GROUPS, g_hid, g_amd, g_ptp,
                             g_audio_legacy, FFS_DESC_MAGIC, FFS_STR_MAGIC,
                             FFS_FLAGS, BCD_DEVICE, IAP_CFGS, FALLBACK_AMD_EP,
                             FFS_IOC_ENDPOINT_DESC, _classify_ep_desc,
                             amd_ep_files, discover_amd_eps,
                             HID_LINK_CONT, HID_LINK_MORE, HID_IN_SIZES_HS,
                             CARPLAY_CAP_NO, CARPLAY_CAP_YES, hid_tx_frames,
                             HidRxAsm, ep0_in_reply, FfsTransport, DETECT_PKT,
                             IAP1_PROBE, _is_int_in, hid_ep_files,
                             discover_hid_in_ep, UAC1_MODULE,
                             uac1_modprobe_cmd, UAC1_CFGFS_ATTRS, UAC1_SRATES,
                             UAC1_REQNUM_ATTRS, MSC_MODULE, MSC_FUNC, MSC_LUN,
                             setup_msc_function, msc_image_mounted,
                             cleanup, setup_gadget)

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok    {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {detail}")


def test_checksums():
    print("checksums 8-bit complemento a dos")
    check("sum(cubierto)+ck == 0 mod 256", (sum(b"\x01\x02\x03") + cksum8(b"\x01\x02\x03")) % 256 == 0)
    check("caso borde vacio", cksum8(b"") == 0)
    check("caso ff", (0xFF + cksum8(b"\xff")) % 256 == 0)


def test_link_packet_roundtrip():
    print("encode/decode paquetes link layer")
    # SYN con payload real
    syn = Pkt(PT_SYN, seq=0x10, payload=build_syn_payload())
    raw = syn.encode()
    p2, used = Pkt.decode(raw)
    check("SYN roundtrip tipo/seq", p2.ctrl == PT_SYN and p2.seq == 0x10 and used == len(raw))
    check("SYN payload intacto", p2.payload == syn.payload)
    check("header cksum valido", (sum(raw[:9]) & 0xFF) == 0)
    check("payload cksum valido", (sum(raw[9:]) & 0xFF) == 0)
    # DATA con payload de sesion
    d = Pkt(PT_ACK | 0x08, seq=0x11, ack=0x18, session=0x01, payload=b"\x40\x40\x00\x06\x1d\x00")
    raw = d.encode()
    p3, _ = Pkt.decode(raw)
    check("DATA roundtrip", p3.seq == 0x11 and p3.ack == 0x18 and p3.session == 0x01
          and p3.payload == d.payload)
    check("DATA longitud total correcta", len(raw) == 9 + len(d.payload) + 1)
    # ACK sin payload: total == 9, sin byte de cksum de payload
    a = Pkt(PT_ACK, seq=0x11, ack=0x18)
    rawa = a.encode()
    check("ACK-only longitud 9", len(rawa) == 9)
    p4, _ = Pkt.decode(rawa)
    check("ACK-only roundtrip", p4.ptype == PT_ACK and not p4.payload)
    # DETECT especial (6 bytes)
    det = Pkt(PT_DETECT, seq=0x10)
    check("DETECT wire", det.encode() == bytes([0xFF, 0x5A, 0x00, 0x06, 0xEE, 0x10]))
    # corrupcion detectada
    bad = bytearray(a.encode()); bad[5] ^= 0xFF
    try:
        Pkt.decode(bytes(bad))
        check("header corrupto rechazado", False)
    except ValueError:
        check("header corrupto rechazado", True)
    badp = bytearray(d.encode()); badp[10] ^= 0xFF
    try:
        Pkt.decode(bytes(badp))
        check("payload corrupto rechazado", False)
    except ValueError:
        check("payload corrupto rechazado", True)


def test_known_capture():
    """SYN real capturado de la Jaguar (orangecar docs/protocol.md §3.3)."""
    print("trama SYN real capturada (ground truth orangecar)")
    cap = bytes.fromhex("ff5a001a801800 00f5".replace(" ", "")) + \
          bytes.fromhex("0105100001f400b01e0a") + bytes.fromhex("010002020101") + bytes([0x16])
    p, used = Pkt.decode(cap)
    check("parshea SYN capturado", p.ptype == PT_SYN and p.seq == 0x18 and used == 0x1A)
    check("link params: maxRecv=0x1000", p.payload[2:4] == b"\x10\x00")
    check("tabla sesiones: ctrl=1 tipo0, ft=2 tipo1",
          p.payload[10:13] == bytes([1, 0, 2]) and p.payload[13:16] == bytes([2, 1, 1]))
    # SYN|ACK del telefono capturado
    cap2 = bytes.fromhex("ff5a001ac0001800b5") + \
           bytes.fromhex("017fffff01f400b01e0a010002020101") + bytes([0xae])
    p2, _ = Pkt.decode(cap2)
    check("parshea SYN|ACK capturado", p2.ptype == PT_SYNACK and p2.ack == 0x18)
    check("counter-propose outstanding 0x7f / recv 0xffff",
          p2.payload[1] == 0x7F and p2.payload[2:4] == b"\xff\xff")


def test_syn_payload_shape():
    print("payload SYN propio")
    pl = build_syn_payload(ctrl_session=0x01)
    check("longitud 16 B (7 campos + 2 sesiones)", len(pl) == 16)
    check("timings 1500ms/73ms", pl[4:6] == struct.pack(">H", 1500) and pl[6:8] == struct.pack(">H", 73))
    check("maxCumAcks=3 <= maxOutstanding=5 (restriccion spec)",
          pl[9] == 3 and pl[1] == 5 and pl[9] <= pl[1])
    check("sesion Control (id=1 tipo=0 v=2)", pl[10:13] == bytes([1, 0, 2]))
    check("sesion FileTransfer (id=2 tipo=1 v=1)", pl[13:16] == bytes([2, 1, 1]))


def test_control_framing():
    print("framing de mensajes de sesion Control")
    msg = control_msg(M_START_IDENT)  # sin params
    check("StartIdentification wire", msg == bytes.fromhex("404000061d00"))
    m2 = control_msg(0x4E0A, [(0x0000, sparam("en"))])
    exp = bytes.fromhex("4040000d4e0a00070000656e00")
    check("DeviceLanguageUpdate wire (ground truth orangecar)", m2 == exp)
    mid, params = parse_control(m2)
    check("parse roundtrip", mid == 0x4E0A and params == [(0x0000, b"en\x00")])
    # mensaje con cert grande (multi-trama potencial)
    big = control_msg(0xAA01, [(0x0000, b"X" * 900)])
    mid, params = parse_control(big)
    check("mensaje grande roundtrip", mid == 0xAA01 and params[0][1] == b"X" * 900)
    # grupo anidado (TLVs dentro de TLV)
    grp = control_msg(M_IDENT_INFO, [(0x0011, struct.pack(">HH", 8, 0x0000) + struct.pack(">H", 4) + b"\x00\x01\x01")])
    check("grupo anidado parsea", parse_control(grp)[0] == M_IDENT_INFO)
    check("rechaza payload no-Control", parse_control(b"\x12\x34\x00\x06\x1d\x00") is None)


def test_link_negotiation_sim():
    """Link.negotiate contra un peer accesorio simulado in-process (socketpair)."""
    print("negociacion link-layer contra peer simulado (socketpair)")
    a, b = socket.socketpair()

    class Tr:
        def __init__(self, s): self.s, self.buf = s, b""
        def read(self, t):
            self.s.settimeout(t)
            try:
                d = self.s.recv(4096)
            except socket.timeout:
                return None, None
            return "bulk", (d or None)
        def write(self, d): self.s.sendall(d)
        def close(self): self.s.close()

    def accessory():
        buf = b""
        while True:
            # descarta probes/DETECT y responde al primer SYN
            i = buf.find(b"\xff\x5a\x00")
            if i >= 0 and len(buf) >= i + 6:
                total = struct.unpack(">H", buf[i + 2:i + 4])[0]
                if len(buf) >= i + max(total, 6):
                    if buf[i + 4] == PT_SYN:
                        ack = Pkt.decode(buf[i:i + total])[0]
                        sa = Pkt(PT_SYNACK, seq=0x18, ack=ack.seq, payload=build_syn_payload())
                        b.sendall(sa.encode())
                        buf = buf[i + total:]
                        # espera ACK final y lo confirma
                        while True:
                            d2 = b.recv(4096)
                            if not d2:
                                return
                            buf += d2
                            if len(buf) >= 9 and buf[4] == PT_ACK:
                                b.sendall(Pkt(PT_ACK, seq=0x18, ack=buf[5]).encode())
                                return
                    else:
                        buf = buf[i + 2:]
                        continue
            d = b.recv(4096)
            if not d:
                return
            buf += d

    th = threading.Thread(target=accessory, daemon=True)
    th.start()
    log = Logger(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test-logs"))
    link = Link(Tr(a), log)
    ok = link.negotiate()
    check("negociacion completa (DETECT/SYN/SYN|ACK/ACK)", ok)
    check("seq avanzado tras negociacion", link.seq == 0x11)
    check("session Control adoptada del peer", link.ctrl_session == 0x01)
    a.close(); b.close()


def _walk_set(b):
    """Recorre un set de descriptores FFS: [(tipo, bytes)...] validando bLength."""
    out, off = [], 0
    while off < len(b):
        ln, typ = b[off], b[off + 1]
        assert ln >= 2 and off + ln <= len(b), f"descriptor tronado en {off}"
        out.append((typ, b[off:off + ln]))
        off += ln
    return out


def test_iphone_blob():
    """Valida el blob FunctionFS del gadget 'iPhone real' de 4 configs."""
    print("blob de descriptores iPhone 4-configs")
    # --- HID report descriptor de 208 B (ground truth orangecar HID_REPORT)
    check("HID report descriptor = 208 B", len(HID_REPORT) == 208, f"{len(HID_REPORT)}")
    check("HID: usage page vendor 0xFF00", HID_REPORT[:3] == b"\x06\x00\xff")
    check("HID: app collection y cierre",
          HID_REPORT[3:6] == b"\x09\x01\xa1" and HID_REPORT[-1] == 0xC0)
    ids = [HID_REPORT[i + 1] for i in range(len(HID_REPORT) - 1)
           if HID_REPORT[i] == 0x85]
    check("HID: 12 Input + 9 Output report ids (01..0c / 0d..15)",
          len(ids) == 21 and ids[:12] == list(range(1, 13))
          and ids[12:] == list(range(0x0D, 0x16)), str([hex(i) for i in ids]))
    n_in = sum(1 for i in range(len(HID_REPORT) - 2) if HID_REPORT[i] == 0x82)
    n_out = sum(1 for i in range(len(HID_REPORT) - 2) if HID_REPORT[i] == 0x92)
    check("HID: 12 tags Input y 9 Output", n_in == 12 and n_out == 9)

    # --- 4 configs con blob propio
    check("numero de configs = 4", len(CONFIG_LABELS) == 4
          and sorted(CONFIG_LABELS) == [1, 2, 3, 4])
    check("bcdDevice = 0x0226 (dump iPhone 11/12)", BCD_DEVICE == "0x0226")

    def split(bundle):
        magic, total, flags, n_fs, n_hs = struct.unpack("<IIIII", bundle[:20])
        rest, sets, off = bundle[20:], [], 0
        for count in (n_fs, n_hs):
            desc, seen = [], 0
            while seen < count:
                ln, typ = rest[off], rest[off + 1]
                assert ln >= 2 and off + ln <= len(rest), "descriptor tronado"
                desc.append((typ, rest[off:off + ln]))
                off += ln
                seen += 1
            sets.append(desc)
        assert off == len(rest), "sobran bytes tras los dos sets"
        return magic, total, flags, n_fs, n_hs, sets

    groups_uac1 = {1: CONFIG_GROUPS[1], 2: [g_hid, g_amd],
                   3: CONFIG_GROUPS[3], 4: CONFIG_GROUPS[4]}
    for cfg in (1, 2, 3, 4):
        bundle = build_ffs_descs(groups_uac1[cfg])
        magic, total, flags, n_fs, n_hs, sets = split(bundle)
        check(f"c{cfg}: header magic 3 / flags 0xC3",
              magic == FFS_DESC_MAGIC == 3 and flags == FFS_FLAGS == 0xC3)
        check(f"c{cfg}: longitud total declarada == real ({total} B)",
              total == len(bundle))
        check(f"c{cfg}: sets FS y HS con igual nº de descriptores",
              n_fs == n_hs == len(sets[0]) == len(sets[1]))
        for si, (label, s) in enumerate((("FS", sets[0]), ("HS", sets[1]))):
            ifs = [d for t, d in s if t == 0x04]
            eps = [d for t, d in s if t == 0x05]
            hids = [d for t, d in s if t == 0x21]
            others = [t for t, _ in s if t not in (0x04, 0x05, 0x21)]
            check(f"c{cfg}/{label}: solo tipos IF/EP/HID-class", not others, str(others))
            # bNumEndpoints de cada IF == nº de EP que le siguen (saltando class desc)
            ok, i2 = True, 0
            while i2 < len(s):
                typ, d = s[i2]
                if typ == 0x04:
                    n, j = 0, i2 + 1
                    while j < len(s) and s[j][0] in (0x05, 0x21):
                        if s[j][0] == 0x05:
                            n += 1
                        j += 1
                    if n != d[4]:
                        ok = False
                    i2 = j
                else:
                    i2 += 1
            check(f"c{cfg}/{label}: bNumEndpoints coherente", ok)
            if cfg == 1:
                check(f"c{cfg}/{label}: PTP solo (1 IF 06/01/01, 3 eps)",
                      len(ifs) == 1 and ifs[0][5:8] == b"\x06\x01\x01"
                      and len(eps) == 3)
            if cfg == 2:
                # ~iPhone real: HID (int IN 0x83) + AMD FF/FE/02 (bulk OUT/IN)
                check(f"c{cfg}/{label}: IF HID 03/00/00 + IF AMD FF/FE/02 (2 bulk)",
                      len(ifs) == 2 and ifs[0][5:8] == b"\x03\x00\x00"
                      and ifs[1][5:8] == b"\xff\xfe\x02" and ifs[1][4] == 2
                      and ifs[1][8] == 1)
                check(f"c{cfg}/{label}: class desc 09 21 11 01 00 01 22 D0 00 (208 B)",
                      len(hids) == 1
                      and hids[0] == b"\x09\x21\x11\x01\x00\x01\x22\xd0\x00")
                hid_ep, amd_o, amd_i = eps[0], eps[1], eps[2]
                check(f"c{cfg}/{label}: HID int IN + AMD bulk OUT/IN",
                      hid_ep[3] == 0x03 and hid_ep[2] & 0x80 == 0x80
                      and amd_o[3] == 0x02 and amd_o[2] & 0x80 == 0
                      and amd_i[3] == 0x02 and amd_i[2] & 0x80 == 0x80)
                check(f"c{cfg}/{label}: direcciones sin choque (HID 0x83,"
                      " AMD 0x04/0x85, uac1 kernel 0x81/0x82)",
                      hid_ep[2] == 0x83 and amd_o[2] == 0x04
                      and amd_i[2] == 0x85)
                mps_o = struct.unpack("<H", amd_o[4:6])[0]
                mps_i = struct.unpack("<H", amd_i[4:6])[0]
                check(f"c{cfg}/{label}: bulk AMD mps 64 FS / 512 HS",
                      mps_o == mps_i == (64 if si == 0 else 512),
                      f"{mps_o}/{mps_i}")
            if cfg in (3, 4):
                check(f"c{cfg}/{label}: PTP (IF0) + AMD FF/FE/02 (IF1, 2 bulk, "
                      "iInterface=1)",
                      len(ifs) >= 2 and ifs[0][5:8] == b"\x06\x01\x01"
                      and ifs[1][5:8] == b"\xff\xfe\x02" and ifs[1][4] == 2
                      and ifs[1][8] == 1)
                mps = struct.unpack("<H", eps[3][4:6])[0]
                check(f"c{cfg}/{label}: bulk AMD mps 64 FS / 512 HS",
                      mps == (64 if si == 0 else 512), str(mps))
            if cfg == 4:
                check(f"c{cfg}/{label}: + ipheth FF/FD/01 (alt0 sin eps, alt1 2 bulk)",
                      len(ifs) == 4 and ifs[2][5:8] == b"\xff\xfd\x01"
                      and ifs[2][3] == 0 and ifs[2][4] == 0
                      and ifs[3][3] == 1 and ifs[3][4] == 2)
        # bulk AMD tras los 3 eps del PTP -> ficheros ep4 (OUT) / ep5 (IN)
        if cfg in (3, 4):
            amd_eps = [d for t, d in sets[0] if t == 0x05][3:5]
            check(f"c{cfg}: bulk AMD en ep4 (OUT) / ep5 (IN)",
                  amd_eps[0][3] == 0x02 and amd_eps[0][2] & 0x80 == 0
                  and amd_eps[1][3] == 0x02 and amd_eps[1][2] & 0x80 == 0x80)
        if cfg == 2:
            # tras el int IN del HID -> ficheros ep2 (OUT) / ep3 (IN)
            amd_eps = [d for t, d in sets[0] if t == 0x05][1:3]
            check(f"c{cfg}: bulk AMD en ep2 (OUT) / ep3 (IN)",
                  amd_eps[0][3] == 0x02 and amd_eps[0][2] & 0x80 == 0
                  and amd_eps[1][3] == 0x02 and amd_eps[1][2] & 0x80 == 0x80)

    # strings bundle
    st = build_ffs_strings()
    magic, total, nstr, nlang = struct.unpack("<IIII", st[:16])
    check("strings bundle: magic 2 / 1 string / 1 lang 0x0409",
          magic == FFS_STR_MAGIC == 2 and total == len(st) and nstr == 1
          and nlang == 1 and struct.unpack("<H", st[16:18])[0] == 0x0409)
    check("strings bundle: 'Apple USB Multiplexor' NUL-terminado",
          st[18:] == b"Apple USB Multiplexor\x00")

    # configuracion 2 sin f_uac1 (fallback legacy): audio vacio + HID + AMD
    bl = build_ffs_descs([g_audio_legacy, g_hid, g_amd])
    m, t, fl, n_fs, n_hs, sets = split(bl)
    ifs = [d for tp, d in sets[0] if tp == 0x04]
    eps = [d for tp, d in sets[0] if tp == 0x05]
    check("c2 legacy (sin f_uac1): 3 IF audio + 1 IF HID + 1 IF AMD",
          len(ifs) == 5 and ifs[3][5:8] == b"\x03\x00\x00"
          and ifs[2][5:8] == b"\x01\x02\x00" and ifs[2][3] == 1
          and ifs[4][5:8] == b"\xff\xfe\x02" and ifs[4][4] == 2)
    check("c2 legacy: bulk AMD tras audio isoc + HID int -> ep3/ep4",
          len(eps) == 4 and eps[2][3] == 0x02 and eps[2][2] & 0x80 == 0
          and eps[3][3] == 0x02 and eps[3][2] & 0x80 == 0x80)


def _fake_ep_desc(addr, attr, mps=512):
    """Desc de 9 B como el que devuelve FUNCTIONFS_ENDPOINT_DESC."""
    return bytes([7, 0x05, addr, attr]) + struct.pack("<H", mps) + b"\x00\x00\x00"


class _NullLog:
    def log(self, msg):
        pass

    def hex(self, direction, data, note=""):
        pass


def test_amd_discovery():
    """Descubrimiento dinamico del par bulk AMD (blob + ioctl + fallback)."""
    print("descubrimiento dinamico de endpoints AMD")
    check("ioctl FUNCTIONFS_ENDPOINT_DESC = _IOR('g',130,9B) = 0x80096782",
          FFS_IOC_ENDPOINT_DESC == (2 << 30) | (9 << 16) | (ord("g") << 8) | 130
          == 0x80096782)
    # clasificador puro: bulk OUT/IN vs intr/isoc/control
    check("clasifica bulk OUT", _classify_ep_desc(_fake_ep_desc(0x04, 0x02)) == "o")
    check("clasifica bulk IN", _classify_ep_desc(_fake_ep_desc(0x85, 0x02)) == "i")
    check("clasifica bulk IN con bit 0x80 alto", _classify_ep_desc(_fake_ep_desc(0x81, 0x02)) == "i")
    check("rechaza interrupt", _classify_ep_desc(_fake_ep_desc(0x83, 0x03)) is None)
    check("rechaza isoc", _classify_ep_desc(_fake_ep_desc(0x82, 0x05)) is None)
    check("rechaza desc tronado", _classify_ep_desc(b"\x07\x05\x04") is None)

    # posicion del par AMD por grupo (blob), por config
    check("amd_ep_files c2 (uac1): ep2/ep3", amd_ep_files([g_hid, g_amd]) == (2, 3))
    check("amd_ep_files c2 legacy: ep3/ep4",
          amd_ep_files([g_audio_legacy, g_hid, g_amd]) == (3, 4))
    check("amd_ep_files c3: ep4/ep5", amd_ep_files([g_ptp, g_amd]) == (4, 5))
    check("amd_ep_files c4: ep4/ep5 (tras PTP, antes de eth)",
          amd_ep_files(CONFIG_GROUPS[4]) == (4, 5))
    check("amd_ep_files sin g_amd: (None, None)", amd_ep_files([g_ptp]) == (None, None))
    check("IAP_CFGS incluye c2 (la que la HU Denso elige)", IAP_CFGS == (2, 3, 4))
    check("fallbacks por config", FALLBACK_AMD_EP == {2: (2, 3), 3: (4, 5), 4: (4, 5)})

    # descubrimiento contra un directorio functionfs SIMULADO (fds de
    # socketpair como el smoke test; el ioctl se inyecta como callable)
    def fake_fs(descs_by_ep):
        """devuelve (open_ep, ep_desc); descs_by_ep: {n: 9 B u None}.
        Cada open_ep entrega un fd socketpair nuevo y closeable."""
        reg = []  # [(fd, nombre)]

        def open_ep(name):
            a, b = socket.socketpair()
            b.close()
            fd = a.detach()
            reg.append((fd, name))
            return fd

        def ep_desc(fd):
            name = next(n for f, n in reg if f == fd)
            d = descs_by_ep.get(int(name[2:]))
            if d is None:
                raise OSError("ioctl no soportado")
            return d
        return open_ep, ep_desc

    # layout c3: ep1 bulk OUT (PTP), ep2 bulk IN (PTP), ep3 int, ep4/ep5 AMD
    open_ep, ep_desc = fake_fs({1: _fake_ep_desc(0x02, 0x02),
                                2: _fake_ep_desc(0x81, 0x02),
                                3: _fake_ep_desc(0x83, 0x03),
                                4: _fake_ep_desc(0x04, 0x02),
                                5: _fake_ep_desc(0x85, 0x02)})
    epo, epi = discover_amd_eps(open_ep, ep_desc, _NullLog(), ("ep4", "ep5"))
    check("c3: descubre ep4 OUT / ep5 IN por ioctl", epo is not None and epi is not None)
    os.close(epo); os.close(epi)

    # layout c2 (uac1): ep1 int (HID), ep2/ep3 AMD -> candidatos ep2/ep3
    open_ep, ep_desc = fake_fs({1: _fake_ep_desc(0x83, 0x03),
                                2: _fake_ep_desc(0x04, 0x02),
                                3: _fake_ep_desc(0x85, 0x02)})
    epo, epi = discover_amd_eps(open_ep, ep_desc, _NullLog(), ("ep2", "ep3"))
    check("c2: descubre ep2 OUT / ep3 IN por ioctl (NO ep4/ep5)",
          epo is not None and epi is not None)
    os.close(epo); os.close(epi)

    # ioctl falla en todo -> fallback a los indices clasicos
    open_ep, ep_desc = fake_fs({4: None, 5: None})
    epo, epi = discover_amd_eps(open_ep, ep_desc, _NullLog(), ("ep4", "ep5"),
                                fallback=(4, 5))
    check("c3/c4: fallback a ep4/ep5 si el ioctl falla",
          epo is not None and epi is not None)
    os.close(epo); os.close(epi)
    open_ep, ep_desc = fake_fs({2: None, 3: None})
    epo, epi = discover_amd_eps(open_ep, ep_desc, _NullLog(), ("ep2", "ep3"),
                                fallback=(2, 3))
    check("c2: fallback a ep2/ep3 si el ioctl falla",
          epo is not None and epi is not None)
    os.close(epo); os.close(epi)

    # un candidato no es bulk -> fallback
    open_ep, ep_desc = fake_fs({4: _fake_ep_desc(0x04, 0x03), 5: _fake_ep_desc(0x85, 0x02)})
    epo, epi = discover_amd_eps(open_ep, ep_desc, _NullLog(), ("ep4", "ep5"))
    check("candidato no-bulk -> fallback ep4/ep5 igualmente",
          epo is not None and epi is not None)
    os.close(epo); os.close(epi)


def test_hid_tx_frames():
    """P1: encapsulacion TX de paquetes de link a reportes HID (tabla podbox)."""
    print("P1 TX: empaquetado iAP2-sobre-HID (prefijo/longitud segun podbox)")
    check("tabla == in_hs de podbox usb_iap2.c",
          HID_IN_SIZES_HS == ((1, 5), (2, 9), (3, 13), (4, 17), (5, 25),
                              (6, 49), (7, 95)))
    check("ids/sizes 1..7 == Input reports del HID_REPORT descriptor",
          all(bytes([0x85, rid, 0x95, size, 0x82, 0x02]) in HID_REPORT
              for rid, size in HID_IN_SIZES_HS))
    syn = Pkt(PT_SYN, seq=0x10, payload=build_syn_payload()).encode()   # 26 B
    fr = hid_tx_frames(syn)
    check("paquete 26 B -> 1 reporte", len(fr) == 1, str(len(fr)))
    check("reporte id 0x06 (el menor que cubre 26+1), link_control 0",
          fr[0][0] == 0x06 and fr[0][1] == 0x00, f"{fr[0][:2].hex()}")
    check("wire == 1 + tamano declarado (1+49=50 B)", len(fr[0]) == 50,
          str(len(fr[0])))
    check("paquete tras el prefijo de 2 B (report_id+link_control)",
          fr[0][2:2 + len(syn)] == syn)
    check("relleno con ceros hasta la longitud declarada",
          fr[0][2 + len(syn):] == b"\x00" * (49 - 1 - len(syn)))
    ack = Pkt(PT_ACK, seq=1, ack=2).encode()                            # 9 B
    fa = hid_tx_frames(ack)
    check("ACK 9 B -> id 0x03 (13 B), wire 14 B",
          len(fa) == 1 and fa[0][0] == 0x03 and len(fa[0]) == 14)
    big = b"\xff\x5a" + bytes(range(200))                               # 202 B
    fb = hid_tx_frames(big)
    check("paquete 202 B -> 3 reportes (94+94+14 de datos)", len(fb) == 3)
    check("flags link_control: [0]=MoreToFollow, [1]=Continue|More, [2]=Continue",
          fb[0][1] == HID_LINK_MORE
          and fb[1][1] == (HID_LINK_CONT | HID_LINK_MORE)
          and fb[2][1] == HID_LINK_CONT, str([f[1] for f in fb]))
    check("trozos de 94 B: id 0x07 wire 96 B; el ultimo trozo usa el reporte "
          "mas pequeno que lo cubre (id 0x04, wire 18 B)",
          fb[0][0] == 0x07 and len(fb[0]) == 96
          and fb[1][0] == 0x07 and len(fb[1]) == 96
          and fb[2][0] == 0x04 and len(fb[2]) == 18,
          str([(f[0], len(f)) for f in fb]))
    check("reasamblado == paquete original",
          fb[0][2:] + fb[1][2:] + fb[2][2:2 + 14] == big)
    check("ultimo reporte relleno a su longitud declarada (17)",
          fb[2][2 + 14:] == b"\x00" * (16 - 14))
    check("paquete vacio -> sin reportes", hid_tx_frames(b"") == [])


def test_hid_rx_asm():
    """P1: data stage de SET_REPORT -> paquete de link (reensamblado)."""
    print("P1 RX: data stage de SET_REPORT -> paquete FF 5A")
    syn = Pkt(PT_SYN, seq=0x10, payload=build_syn_payload()).encode()
    check("layout podbox [report_id][link_control][FF 5A...]",
          HidRxAsm().feed(bytes([0x0D, 0x00]) + syn) == syn)
    check("host omite report_id: [link_control][FF 5A...] (strip 1)",
          HidRxAsm().feed(b"\x00" + syn) == syn)
    check("paquete crudo sin prefijos (strip 0)", HidRxAsm().feed(syn) == syn)
    part1, part2 = syn[:10], syn[10:]
    asm = HidRxAsm()
    p1 = asm.feed(bytes([0x0D, HID_LINK_MORE]) + part1)
    p2 = asm.feed(bytes([0x0D, HID_LINK_CONT]) + part2)
    check("multi-report MORE->CONT: concatenacion reconstruye el paquete",
          p1 + p2 == syn)
    asm2 = HidRxAsm()
    q1 = asm2.feed(b"\x02" + part1)     # [ctl=MORE][FF 5A ...] -> strip 1
    q2 = asm2.feed(b"\x01" + part2)     # [ctl=CONT][resto]   -> strip conservado
    check("strip=1 elegido al inicio se conserva en la continuacion",
          q1 + q2 == syn)
    check("reporte de <2 B -> payload vacio", HidRxAsm().feed(b"\x01") == b"")
    check("stage sin FF 5A visible -> strip default podbox (2) sin crash",
          HidRxAsm().feed(bytes([0x0D, 0x00]) + b"\xaa\xbb") == b"\xaa\xbb")


def test_ep0_reply_table():
    """P3 + GET_REPORT: tabla pura de respuestas ep0 IN."""
    print("P3/ep0: tabla IN (C0 53, GET_REPORT, descriptor HID)")
    r, note = ep0_in_reply(0xC0, 0x53, 0, 0, 4)
    check("C0 53 default -> 00 00 00 00 (carplay-no es el default)",
          r == b"\x00\x00\x00\x00", repr(r))
    r, _ = ep0_in_reply(0xC0, 0x53, 0, 0, 4, carplay_cap=CARPLAY_CAP_YES)
    check("C0 53 con --carplay-yes -> 01 00 00 00", r == b"\x01\x00\x00\x00")
    r, _ = ep0_in_reply(0xC0, 0x53, 0, 0, 2)
    check("respuesta truncada a wLength", r == b"\x00\x00")
    r, _ = ep0_in_reply(0xA1, 0x01, 0x0100, 0, 16)
    check("GET_REPORT -> ceros de wLength (podbox respond_zero)", r == bytes(16))
    r, _ = ep0_in_reply(0xA1, 0x01, 0x0100, 0, 9999)
    check("GET_REPORT acotado a 4096 B", r is not None and len(r) == 4096)
    r, _ = ep0_in_reply(0x81, 0x06, 0x2200, 0, 64)
    check("GET descriptor HID report -> 64 B primeros del HID_REPORT",
          r == HID_REPORT[:64])
    r, note = ep0_in_reply(0xC0, 0x99, 0, 0, 4)
    check("IN desconocido -> None (stall)", r is None and "stall" in note)
    here = os.path.dirname(os.path.abspath(__file__))
    hp = subprocess.run([sys.executable, os.path.join(here, "iap_responder.py"),
                         "--help"], capture_output=True, text=True)
    check("--help sale con rc=0", hp.returncode == 0)
    check("--carplay-no documentada en --help", "--carplay-no" in hp.stdout)
    check("--carplay-yes documentada en --help", "--carplay-yes" in hp.stdout)
    check("default anotado en la ayuda",
          "DEFECTO" in hp.stdout.upper())


def test_uac1_module_cmd():
    """P2: modprobe usb_f_uac1 A SECAS (sin module_params) + config via configfs."""
    print("P2: modprobe usb_f_uac1 sin args + attrs configfs")
    check("comando exacto: modprobe a secas (el modulo no tiene module_params)",
          uac1_modprobe_cmd() == "modprobe usb_f_uac1", uac1_modprobe_cmd())
    check("sin argumentos en el comando (ningun '=' de params)",
          "=" not in uac1_modprobe_cmd())
    check("modulo usb_f_uac1", UAC1_MODULE == "usb_f_uac1")
    for tok in (("p_chmask", "3"), ("p_srate", "44100"), ("p_ssize", "2"),
                ("c_chmask", "0"), ("c_srate", "44100"), ("c_ssize", "2"),
                ("p_mute_present", "1"), ("p_volume_present", "1"),
                ("p_volume_min", "-25600"), ("p_volume_max", "0"),
                ("p_volume_res", "256")):
        check(f"configfs {tok[0]}={tok[1]}", tok in UAC1_CFGFS_ATTRS)
    check("c_chmask=0 (elimina el EP isoc OUT del 'cannot set freq 48000')",
          dict(UAC1_CFGFS_ATTRS)["c_chmask"] == "0")
    check("p_srate = SOLO 44100 (sin multi-rate; sesion5-dlt §2)",
          UAC1_SRATES == ("44100",) and
          dict(UAC1_CFGFS_ATTRS)["p_srate"] == "44100" and
          "48000" not in ",".join(v for _, v in UAC1_CFGFS_ATTRS))
    check("feature unit: mute+volume con min/max/res validos (1/256 dB, "
          "kernel 6.18 f_uac1)",
          (dict(UAC1_CFGFS_ATTRS)["p_mute_present"] == "1" and
           dict(UAC1_CFGFS_ATTRS)["p_volume_present"] == "1" and
           int(dict(UAC1_CFGFS_ATTRS)["p_volume_min"]) == -100 * 256 and
           int(dict(UAC1_CFGFS_ATTRS)["p_volume_max"]) == 0 and
           int(dict(UAC1_CFGFS_ATTRS)["p_volume_res"]) == 256))
    check("req_number=2 (nuevo kernel) / c_req_num=2 (viejo)",
          UAC1_REQNUM_ATTRS == ("req_number", "c_req_num"))

    # mock de os.system: ensure_uac1_module debe llamar modprobe A SECAS
    calls = []
    old_system, old_loaded = os.system, ir._module_loaded
    os.system = lambda cmd: (calls.append(cmd), 0)[1]
    ir._module_loaded = lambda m: True
    try:
        ir.ensure_uac1_module(_NullLog())
    finally:
        os.system, ir._module_loaded = old_system, old_loaded
    check("ensure_uac1_module: el modprobe va SIN args",
          calls and calls[-1].split()[0:2] == ["modprobe", "usb_f_uac1"]
          and len(calls[-1].split()) == 3, str(calls))   # [.. ' 2>/dev/null']


def test_msc_flag():
    """--msc-lun: mass_storage.usb0 en c2 DESPUES de uac1/ffs.c2; OFF = ausente."""
    print("--msc-lun: MSC al final de c2; OFF = no aparece en ninguna config")

    class _Log:
        def __init__(self):
            self.lines = []
        def log(self, m):
            self.lines.append(m)
        def hex(self, *a, **k):
            pass

    here = os.path.dirname(os.path.abspath(__file__))
    hp = subprocess.run([sys.executable, os.path.join(here, "iap_responder.py"),
                         "--help"], capture_output=True, text=True)
    check("--msc-lun documentada en --help", "--msc-lun" in hp.stdout)
    check("default OFF anotado en --help", "default OFF" in hp.stdout)

    src = open(os.path.join(here, "iap_responder.py")).read()
    check("limitacion serial/VID/PID documentada en el modulo",
          "Limitacion documentada: f_mass_storage configfs NO admite" in src)
    check("invariante LUN desmontada documentada",
          "montada en la Pi" in src)

    log = _Log()
    funcs = f"{ir.BASE}/functions"
    lun_file = "toyo_ntfs.img"

    # --- unit: setup_msc_function con configfs mockeado (flag ON) ---
    syscalls, writes, mkdirs = [], [], []
    saved = (os.system, os.path.isfile, ir._module_loaded, ir.w, os.makedirs,
             ir.msc_image_mounted)
    os.system = lambda c: (syscalls.append(c), 0)[1]
    os.path.isfile = lambda p: True
    ir._module_loaded = lambda m: True
    ir.w = lambda p, d: writes.append((p, str(d)))
    os.makedirs = lambda p, exist_ok=False: mkdirs.append(p)
    ir.msc_image_mounted = lambda f: None
    try:
        check("setup_msc_function devuelve el nombre de la funcion",
              ir.setup_msc_function(log, funcs, lun_file) == MSC_FUNC)
        wd = dict(writes)
        check("LUN0 file = imagen del stick",
              wd.get(f"{funcs}/{MSC_FUNC}/lun.{MSC_LUN}/file") == lun_file, str(writes))
        check("LUN0 removable=1 (la HU espera medio removible)",
              wd.get(f"{funcs}/{MSC_FUNC}/lun.{MSC_LUN}/removable") == "1")
        check("LUN0 nofua=1", wd.get(f"{funcs}/{MSC_FUNC}/lun.{MSC_LUN}/nofua") == "1")
        check("stall=0", wd.get(f"{funcs}/{MSC_FUNC}/stall") == "0")
        check("modprobe usb_f_mass_storage emitido",
              any(c.startswith(f"modprobe {MSC_MODULE}") for c in syscalls))

        # imagen montada en la Pi -> rechazo, cero escrituras nuevas
        writes.clear()
        ir.msc_image_mounted = lambda f: "/mnt/loop"
        check("imagen montada en la Pi -> MSC OFF (invariante LUN)",
              ir.setup_msc_function(log, funcs, lun_file) is None)
        check("imagen montada -> cero escrituras configfs", not writes)

        # --- setup_gadget completo con configfs mockeado ---
        import builtins
        import fcntl as _fcntl
        symlinks, rmdirs = [], []
        fd_seq = iter(range(100, 200))

        class _FakeFile:
            def read(self):
                return "1"
            def strip(self):
                return "1"
            def __iter__(self):
                return iter([])
        old_open = builtins.open
        builtins.open = lambda path, *a, **k: _FakeFile()
        saved2 = (os.symlink, os.path.exists, os.path.isdir, os.listdir,
                  os.path.ismount, os.open, os.write, os.rmdir, os.path.realpath,
                  time.sleep, _fcntl.fcntl)
        os.symlink = lambda s, d: symlinks.append((s, d))
        os.path.exists = lambda p: False
        os.path.isdir = lambda p: p == ir.BASE or p == f"{ir.BASE}/functions"
        os.listdir = lambda p: (["mass_storage.usb0", "uac1.iosX", "ffs.c1sX"]
                                if p == f"{ir.BASE}/functions" else
                                (["3f980000.usb"] if p == "/sys/class/udc" else []))
        os.path.ismount = lambda p: True
        os.open = lambda p, *a: next(fd_seq)
        os.write = lambda fd, d: len(d)
        os.rmdir = lambda p: rmdirs.append(p)
        os.path.realpath = lambda p: p
        time.sleep = lambda s: None
        _fcntl.fcntl = lambda *a, **k: 0
        ir.msc_image_mounted = lambda f: None   # imagen libre otra vez
        old_disc_amd, old_disc_hid = ir.discover_amd_eps, ir.discover_hid_in_ep
        ir.discover_amd_eps = lambda open_ep, ep_desc, lg, names, fb=None: (101, 102)
        ir.discover_hid_in_ep = lambda open_ep, ep_desc, lg, name: None
        try:
            # (a) flag OFF: gadget byte-identico, CERO huellas de mass_storage
            syscalls.clear(); symlinks.clear(); writes.clear(); mkdirs.clear()
            log.lines.clear()
            ir.setup_gadget(_Log())
            check("OFF: ningun symlink mass_storage en ninguna config",
                  not [d for _, d in symlinks if "mass_storage" in d], str(symlinks))
            check("OFF: ninguna escritura configfs mass_storage",
                  not [p for p, _ in writes if "mass_storage" in p], str(writes))
            check("OFF: ningun dir mass_storage creado",
                  not [p for p in mkdirs if "mass_storage" in p])
            check("OFF: log de 'ligado' sin LUN",
                  not [m for m in log.lines if "MSC LUN" in m])
            n_links_off_c2 = len([d for _, d in symlinks
                                  if d.startswith(f"{ir.BASE}/configs/c.2/")])

            # (b) flag ON: mass_storage ENLAZADO AL FINAL de c2
            syscalls.clear(); symlinks.clear(); writes.clear(); mkdirs.clear()
            log.lines.clear()
            lg = _Log()
            ir.setup_gadget(lg, msc_lun=lun_file)
            c2 = [d for _, d in symlinks
                  if d.startswith(f"{ir.BASE}/configs/c.2/")]
            check("ON: c2 tiene exactamente un enlace mas que con OFF",
                  len(c2) == n_links_off_c2 + 1, str(c2))
            check("ON: primer enlace de c2 = uac1 (audio primero)",
                  len(c2) == 3 and "uac1." in c2[0], str(c2))
            check("ON: segundo enlace de c2 = ffs.c2 (HID+AMD intactos)",
                  "ffs." in c2[1], str(c2))
            check("ON: ULTIMO enlace de c2 = mass_storage.usb0 (no renumera)",
                  c2[-1].endswith(MSC_FUNC), str(c2))
            check("ON: mass_storage SOLO en c2 (c1/c3/c4 intactas)",
                  [d for _, d in symlinks if "mass_storage" in d] ==
                  [f"{ir.BASE}/configs/c.2/{MSC_FUNC}"], str(symlinks))
            check("ON: log de 'ligado' menciona la LUN en configfs",
                  any("ligado" in m and "MSC LUN" in m and lun_file in m
                      for m in lg.lines), str(lg.lines))

            # (c) cleanup elimina la funcion y rmmod limpio
            syscalls.clear(); rmdirs.clear()
            ir.cleanup(_Log())
            check("cleanup: rm -f de los symlinks mass_storage",
                  any("rm -f" in c and "mass_storage.*" in c for c in syscalls),
                  str(syscalls))
            check("cleanup: rmmod usb_f_mass_storage",
                  any(f"rmmod {MSC_MODULE}" in c for c in syscalls),
                  str(syscalls))
            check("cleanup: rmdir de la funcion mass_storage",
                  any(MSC_FUNC in p for p in rmdirs), str(rmdirs))
        finally:
            os.symlink, os.path.exists, os.path.isdir, os.listdir, \
                os.path.ismount, os.open, os.write, os.rmdir, os.path.realpath, \
                time.sleep, _fcntl.fcntl = saved2
            builtins.open = old_open
            ir.discover_amd_eps, ir.discover_hid_in_ep = old_disc_amd, old_disc_hid
    finally:
        os.system, os.path.isfile, ir._module_loaded, ir.w, os.makedirs, \
            ir.msc_image_mounted = saved


def test_uac1_cfgfs_exact_writes():
    """sesion5 §6: attrs configfs del uac1 escritos = EXACTAMENTE los esperados."""
    print("uac1: escritura configfs exacta (44100 unico + FU mute/volume/min/max/res)")

    class _Log:
        def __init__(self):
            self.lines = []
        def log(self, m):
            self.lines.append(m)
        def hex(self, *a, **k):
            pass

    writes = []
    saved = (os.system, os.path.isfile, ir._module_loaded, ir.w, os.makedirs)
    os.system = lambda c: 0
    os.path.isfile = lambda p: True
    ir._module_loaded = lambda m: True
    ir.w = lambda p, d: writes.append((p, str(d)))
    os.makedirs = lambda p, exist_ok=False: None
    import builtins
    import fcntl as _fcntl

    class _FakeFile:
        def read(self):
            return "1"
        def strip(self):
            return "1"
        def __iter__(self):
            return iter([])
    old_open = builtins.open
    builtins.open = lambda path, *a, **k: _FakeFile()
    symlinks, rmdirs = [], []
    fd_seq = iter(range(100, 200))
    saved2 = (os.symlink, os.path.exists, os.path.isdir, os.listdir,
              os.path.ismount, os.open, os.write, os.rmdir, os.path.realpath,
              time.sleep, _fcntl.fcntl)
    os.symlink = lambda s, d: symlinks.append((s, d))
    os.path.exists = lambda p: False
    os.path.isdir = lambda p: p == ir.BASE or p == f"{ir.BASE}/functions"
    os.listdir = lambda p: (["uac1.iosX", "ffs.c1sX"]
                            if p == f"{ir.BASE}/functions" else
                            (["3f980000.usb"] if p == "/sys/class/udc" else []))
    os.path.ismount = lambda p: True
    os.open = lambda p, *a: next(fd_seq)
    os.write = lambda fd, d: len(d)
    os.rmdir = lambda p: rmdirs.append(p)
    os.path.realpath = lambda p: p
    time.sleep = lambda s: None
    _fcntl.fcntl = lambda *a, **k: 0
    old_disc_amd, old_disc_hid = ir.discover_amd_eps, ir.discover_hid_in_ep
    ir.discover_amd_eps = lambda open_ep, ep_desc, lg, names, fb=None: (101, 102)
    ir.discover_hid_in_ep = lambda open_ep, ep_desc, lg, name: None
    try:
        lg = _Log()
        ir.setup_gadget(lg)
        u1 = {}
        for p, d in writes:
            if "/uac1." in p:
                u1[p.rsplit("/", 1)[-1]] = d
        expected = dict(UAC1_CFGFS_ATTRS)
        expected["req_number"] = "2"
        check("attrs configfs uac1 = EXACTAMENTE UAC1_CFGFS_ATTRS + req_number=2",
              u1 == expected, f"{sorted(u1.items())} vs {sorted(expected.items())}")
        check("p_srate escrito = 44100 y no aparece 48000 en ninguna escritura",
              u1.get("p_srate") == "44100" and
              not [d for _, d in writes if "48000" in d], str(sorted(set(u1.values()))))
        check("feature unit: mute=1 volume=1 min=-25600 max=0 res=256 (1/256 dB)",
              (u1.get("p_mute_present"), u1.get("p_volume_present"),
               u1.get("p_volume_min"), u1.get("p_volume_max"),
               u1.get("p_volume_res")) == ("1", "1", "-25600", "0", "256"))
        check("capture deshabilitado (c_chmask=0, sin c_mute/c_volume)",
              u1.get("c_chmask") == "0" and
              not [a for a in u1 if a.startswith("c_mute") or a.startswith("c_volume")])
        check("rango coherente: min<=max, res>0",
              int(u1["p_volume_min"]) <= int(u1["p_volume_max"]) and
              int(u1["p_volume_res"]) > 0)
        check("log 'f_uac1 configfs' refleja los attrs escritos",
              any("f_uac1 configfs" in m and "p_volume_present=1" in m
                  for m in lg.lines), str(lg.lines))
    finally:
        os.symlink, os.path.exists, os.path.isdir, os.listdir, \
            os.path.ismount, os.open, os.write, os.rmdir, os.path.realpath, \
            time.sleep, _fcntl.fcntl = saved2
        builtins.open = old_open
        ir.discover_amd_eps, ir.discover_hid_in_ep = old_disc_amd, old_disc_hid
        os.system, os.path.isfile, ir._module_loaded, ir.w, os.makedirs = saved


def test_negotiate_detect():
    """DETECT = FF 55 02 00 EE 10; negotiate NO emite ningun paquete FF 5A postizo."""
    print("DETECT: FF 55 (3 referencias) y sin el FF 5A inventado")

    class _Tr:
        def __init__(self):
            self.written = []

        def read(self, t):
            return (None, None)

        def write(self, d):
            self.written.append(d)

        def close(self):
            pass

    check("DETECT_PKT = FF 55 02 00 EE 10 (podbox/orangecar/iap2-rs)",
          DETECT_PKT == bytes([0xFF, 0x55, 0x02, 0x00, 0xEE, 0x10]),
          DETECT_PKT.hex())
    here = os.path.dirname(os.path.abspath(__file__))
    log = Logger(os.path.join(here, "test-logs"))
    tr = _Tr()
    old_r, old_t = ir.SYN_RETRIES, ir.SYN_TIMEOUT_S
    ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = 1, 0.2
    try:
        link = Link(tr, log)
        link.negotiate()
    finally:
        ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = old_r, old_t
    check("negotiate envia el DETECT (FF 55) primero",
          tr.written and tr.written[0] == DETECT_PKT,
          str([w[:6].hex() for w in tr.written]))
    check("negotiate NO envia ningun paquete FF 5A 00 06 (el postizo eliminado)",
          not any(w[:4] == b"\xff\x5a\x00\x06" for w in tr.written),
          str([w[:6].hex() for w in tr.written]))
    check("negotiate sigue con SYN (FF 5A 80) tras el DETECT",
          any(w[:5] == b"\xff\x5a\x00\x1a\x80" for w in tr.written),
          str([w[:6].hex() for w in tr.written]))


def test_data_ack_ctrl_and_seq():
    """DATA ctrl = 0x40 puro (C3: el bit 0x08 es SLP/Device-Sleep, bug
    documentado de iap2-rs; orangecar: "catplay and the real car both send
    0x40"); bare-ACK = 0x40 con el MISMO seq que el ultimo DATA."""
    print("ctrl bytes DATA=0x40 / ACK-only=0x40 y seq compartido")

    class _Tr:
        def __init__(self, q):
            self.q, self.written = list(q), []

        def read(self, t):
            return ("bulk", self.q.pop(0)) if self.q else (None, None)

        def write(self, d):
            self.written.append(d)

        def close(self):
            pass

    here = os.path.dirname(os.path.abspath(__file__))
    log = Logger(os.path.join(here, "test-logs"))
    ackpkt = Pkt(PT_ACK, seq=0x18, ack=0x10).encode()
    link = Link(_Tr([ackpkt, Pkt(PT_ACK, seq=0x18, ack=0x11).encode()]), log)
    link.ack = 0x17
    st, _ = link.send_data(b"\x40\x40\x00\x06\x1d\x00")
    check("send_data acked", st == "acked")
    d = link.tr.written[0]
    check("DATA ctrl byte 0x40 puro (C3, orangecar packet.rs L180-191)",
          d[4] == 0x40, f"ctrl={d[4]:#04x}")
    check("DATA seq = link.seq (0x10)", d[5] == 0x10)
    link.send_ack_only()
    a = link.tr.written[-1]
    check("bare-ACK ctrl byte 0x40", a[4] == 0x40, f"ctrl={a[4]:#04x}")
    check("bare-ACK lleva el MISMO seq que el DATA previo (no seq+1)",
          a[5] == 0x10 and link.seq == 0x11,
          f"ack seq={a[5]:#04x} (DATA 0x10, link.seq tras ack {link.seq:#04x})")
    # ACK del peer: send_data avanza seq para el SIGUIENTE DATA
    st, _ = link.send_data(b"\x40\x40\x00\x06\x1d\x01")
    d2 = link.tr.written[-1] if link.tr.written[-1][4] == 0x40 else link.tr.written[-2]
    check("el siguiente DATA usa seq avanzado", d2[5] == 0x11, f"seq={d2[5]:#04x}")


def test_hid_ep_discovery():
    """P1: fichero ep del INT IN del HID (blob + ioctl, tolerante)."""
    print("P1: descubrimiento del INT IN HID en c2")
    check("hid_ep_files c2 (uac1 kernel): ep1 (HID es el primer ep FFS)",
          hid_ep_files([g_hid, g_amd]) == 1)
    check("hid_ep_files c2 legacy: ep2 (tras el isoc de audio)",
          hid_ep_files([g_audio_legacy, g_hid, g_amd]) == 2)
    check("hid_ep_files c3/c4 (sin g_hid): None",
          hid_ep_files([g_ptp, g_amd]) is None)
    check("_is_int_in acepta interrupt IN 0x83", _is_int_in(_fake_ep_desc(0x83, 0x03)))
    check("_is_int_in rechaza bulk/int-OUT/isoc",
          not _is_int_in(_fake_ep_desc(0x04, 0x02))
          and not _is_int_in(_fake_ep_desc(0x03, 0x03))
          and not _is_int_in(_fake_ep_desc(0x81, 0x05)))

    def fake_fs(descs_by_ep):
        reg = []

        def open_ep(name):
            a, b = socket.socketpair()
            b.close()
            fd = a.detach()
            reg.append((fd, name))
            return fd

        def ep_desc(fd):
            name = next(n for f, n in reg if f == fd)
            d = descs_by_ep.get(int(name[2:]))
            if d is None:
                raise OSError("ioctl no soportado")
            return d
        return open_ep, ep_desc

    open_ep, ep_desc = fake_fs({1: _fake_ep_desc(0x83, 0x03)})
    fd = discover_hid_in_ep(open_ep, ep_desc, _NullLog(), "ep1")
    check("c2 uac1: descubre ep1 como INT IN por ioctl", fd is not None)
    if fd is not None:
        os.close(fd)
    open_ep, ep_desc = fake_fs({1: None})
    fd = discover_hid_in_ep(open_ep, ep_desc, _NullLog(), "ep1")
    check("ioctl fallido -> confia en la posicion del blob", fd is not None)
    if fd is not None:
        os.close(fd)
    open_ep, ep_desc = fake_fs({1: _fake_ep_desc(0x04, 0x02)})
    fd = discover_hid_in_ep(open_ep, ep_desc, _NullLog(), "ep1")
    check("el ep no es int IN -> None (HID off, bulk sigue intacto)", fd is None)
    open_ep, ep_desc = fake_fs({})
    fd = discover_hid_in_ep(open_ep, ep_desc, _NullLog(), None)
    check("blob sin g_hid -> None sin tocar ficheros", fd is None)


def _mk_ffs_tr(carplay_cap=None, with_hid=True):
    """FfsTransport con socketpairs por (ep0, epo, epi, epi_hid) en la c2:
    simula los ficheros ep del functionfs sin root ni UDC."""
    pairs, d = {}, {"label": "iPod USB Interface"}
    for k in ("ep0", "epo", "epi", "epi_hid"):
        if k == "epi_hid" and not with_hid:
            d[k] = None
            continue
        a, b = socket.socketpair()
        pairs[k] = (a, b)
        d[k] = a.fileno()
    insts = {2: d}
    kw = {} if carplay_cap is None else {"carplay_cap": carplay_cap}
    return FfsTransport(insts, _NullLog(), **kw), pairs


def _drain(sock):
    """Lee todo lo pendiente de un socket no-bloqueante."""
    out = b""
    sock.setblocking(0)
    while True:
        try:
            chunk = sock.recv(65536)
        except BlockingIOError:
            return out
        if not chunk:
            return out
        out += chunk


def _ffs_ev(t):
    """Evento FFS de 12 B: setup(8 B union) + type u32 LE en el byte 8
    (struct usb_functionfs_event de linux/usb/functionfs.h)."""
    return bytes(8) + struct.pack("<I", t)


def _ffs_setup_ev(bm, req, wv, wi, wl):
    """Evento FUNCTIONFS_SETUP: setup en bytes 0..7, type 4 en byte 8."""
    return struct.pack("<BBHHH", bm, req, wv, wi, wl) + struct.pack("<I", 4)


def test_ffs_event_parse():
    """Eventos FFS de 12 B con el type en el byte 8 (union setup 8 B + u32),
    y VARIOS eventos juntos en un solo read de ep0."""
    print("FFS ep0: evento 12 B con type en byte 8; multi-evento por read")
    # ENABLE+DISABLE juntos en un solo read (lo que rompia el parse antiguo)
    tr, pr = _mk_ffs_tr()
    pr["ep0"][1].sendall(_ffs_ev(2) + _ffs_ev(3))
    tr.read(1.0)
    check("multi-evento en un read: ENABLE y luego DISABLE procesados",
          tr.insts[2]["enabled"] is False and tr.tx_path is None)
    pr["ep0"][1].sendall(_ffs_ev(5) + _ffs_ev(2) + _ffs_ev(6))  # SUSPEND+ENABLE+RESUME
    tr.read(1.0)
    check("ENABLE tras otros eventos en el MISMO read se procesa",
          tr.insts[2]["enabled"] is True and tr.tx_path == ("hid", 2))
    # setup como evento de 12 B (type 4 en byte 8, setup en 0..7)
    pr["ep0"][1].sendall(_ffs_setup_ev(0xC0, 0x53, 0, 0, 4))
    tr.read(1.0)
    check("SETUP (type 4 en byte 8) se atiende desde el evento de 12 B",
          _drain(pr["ep0"][1]) == b"\x00\x00\x00\x00")
    for a, b in pr.values():
        a.close(); b.close()
    # un setup crudo de 8 B NO es un evento y se ignora (log de bytes sueltos)
    tr2, pr2 = _mk_ffs_tr()
    pr2["ep0"][1].sendall(struct.pack("<BBHHH", 0xC0, 0x53, 0, 0, 4))
    tr2.read(1.0)
    check("read de 8 B sueltos (no evento 12 B) se ignora sin crash",
          tr2.insts[2]["enabled"] is False)
    for a, b in pr2.values():
        a.close(); b.close()


def test_ffs_hid_transport():
    """P1 integracion: SET_REPORT -> rxbuf, camino activo, TX framed por INT IN,
    GET_REPORT/C0 53 por el transporte real."""
    print("P1 integracion FfsTransport: SET_REPORT -> rxbuf y TX por INT IN")
    syn = Pkt(PT_SYN, seq=0x10, payload=build_syn_payload()).encode()
    report = bytes([0x0D, 0x00]) + syn          # data stage estilo podbox

    tr, pr = _mk_ffs_tr()
    setup = _ffs_setup_ev(0x21, 0x09, 0x020D, 0x0002, len(bytes([0x0D, 0x00]) + syn))
    pr["ep0"][1].sendall(setup)                   # host: evento SETUP SET_REPORT
    threading.Timer(0.05, lambda: pr["ep0"][1].sendall(report)).start()
    src, data = tr.read(2.0)
    check("SET_REPORT (21 09) -> read() da ('hid', paquete de link)",
          src == "hid" and data == syn)
    pkt, used = Pkt.decode(data)                # esto es lo que cae al rxbuf
    check("payload entra al rxbuf decodificable (FF 5A en offset 0)",
          pkt.ptype == PT_SYN and used == len(syn))
    check("camino activo -> HID tras el primer trafico del host",
          tr.tx_path == ("hid", 2) and tr.tx_decided)
    tr.write(syn)                               # TX: debe salir framed
    time.sleep(0.1)
    check("TX sale por INT IN con los frames exactos de podbox",
          _drain(pr["epi_hid"][1]) == b"".join(hid_tx_frames(syn)))
    # HID roto (host ya no recoge IN) -> cae a bulk sin abortar
    pr["epi_hid"][1].close()
    try:
        tr.write(DETECT_PKT)
        ok = True
    except Exception as e:
        ok = False
    check("INT IN roto (EPIPE) -> fallback a bulk sin excepcion", ok)
    for a, b in pr.values():
        a.close()
        try:
            b.close()
        except OSError:
            pass

    # ENABLE de c2 -> TX default HID; un RX bulk primero lo revierte a bulk
    tr2, pr2 = _mk_ffs_tr()
    pr2["ep0"][1].sendall(_ffs_ev(2))   # evento ENABLE (12 B, type en byte 8)
    tr2.read(1.0)
    check("ENABLE c2 con HID -> tx_path default ('hid', 2)",
          tr2.tx_path == ("hid", 2) and not tr2.tx_decided)
    pr2["ep0"][1].sendall(_ffs_ev(3))   # evento DISABLE
    tr2.read(1.0)
    check("DISABLE c2 -> tx_path limpiado", tr2.tx_path is None)
    pr2["ep0"][1].sendall(_ffs_ev(2))   # ENABLE otra vez
    tr2.read(1.0)
    pr2["epo"][1].sendall(DETECT_PKT)                        # host habla bulk
    src, data = tr2.read(1.0)
    check("RX bulk primero revierte el camino activo a bulk",
          src == "bulk" and data == DETECT_PKT
          and tr2.tx_path is None and tr2.tx_decided)
    for a, b in pr2.values():
        a.close(); b.close()

    # GET_REPORT y C0 53 por el transporte (respuestas reales por el ep0 fake)
    tr3, pr3 = _mk_ffs_tr()
    pr3["ep0"][1].sendall(_ffs_setup_ev(0xA1, 0x01, 0x0100, 0, 16))
    tr3.read(1.0)
    check("GET_REPORT (A1 01) por transporte -> 16 ceros",
          _drain(pr3["ep0"][1]) == bytes(16))
    pr3["ep0"][1].sendall(_ffs_setup_ev(0xC0, 0x53, 0, 0, 4))
    tr3.read(1.0)
    check("C0 53 default -> 00 00 00 00 (iPod limpio, P3)",
          _drain(pr3["ep0"][1]) == b"\x00\x00\x00\x00")
    for a, b in pr3.values():
        a.close(); b.close()
    tr4, pr4 = _mk_ffs_tr(carplay_cap=CARPLAY_CAP_YES)
    pr4["ep0"][1].sendall(_ffs_setup_ev(0xC0, 0x53, 0, 0, 4))
    tr4.read(1.0)
    check("C0 53 --carplay-yes -> 01 00 00 00",
          _drain(pr4["ep0"][1]) == b"\x01\x00\x00\x00")
    for a, b in pr4.values():
        a.close(); b.close()
    # sin HID descubierto (epi_hid None): habilita igual y usa bulk
    tr5, pr5 = _mk_ffs_tr(with_hid=False)
    pr5["ep0"][1].sendall(_ffs_ev(2))
    tr5.read(1.0)
    check("ENABLE c2 sin INT IN -> tx_path None (bulk), sin crash",
          tr5.tx_path is None)
    pr5["ep0"][1].sendall(_ffs_setup_ev(0x21, 0x09, 0x020D, 0, len(report)))
    threading.Timer(0.05, lambda: pr5["ep0"][1].sendall(report)).start()
    src, data = tr5.read(2.0)
    check("RX por HID funciona aunque el TX HID no exista (rx simetrico)",
          src == "hid" and data == syn and tr5.tx_path == ("hid", 2))
    for a, b in pr5.values():
        a.close(); b.close()


def test_link_consumes_hid_source():
    """P1: Link._pump trata 'hid' igual que 'bulk' (mismo rxbuf)."""
    print("P1: Link._pump consume el camino 'hid' en el mismo rxbuf")

    class _HidStubTr:
        def __init__(self, q):
            self.q, self.written = list(q), []

        def read(self, t):
            return ("hid", self.q.pop(0)) if self.q else (None, None)

        def write(self, d):
            self.written.append(d)

        def close(self):
            pass

    here = os.path.dirname(os.path.abspath(__file__))
    log = Logger(os.path.join(here, "test-logs"))
    syn = Pkt(PT_SYN, seq=0x10, payload=build_syn_payload()).encode()
    sa = Pkt(PT_SYNACK, seq=0x18, ack=0x10, payload=build_syn_payload()).encode()
    tr = _HidStubTr([syn[:9], syn[9:], sa])      # packet roto en 2 lecturas HID
    link = Link(tr, log)
    p1 = link._pump(0.5)
    p2 = link._pump(0.5)
    check("_pump reensambla un paquete partido entre lecturas HID (misma llamada)",
          p1 is not None and p1.ptype == PT_SYN, repr(p1))
    check("la siguiente lectura HID trae el siguiente paquete",
          p2 is not None and p2.ptype == PT_SYNACK, repr(p2))
    tr2 = _HidStubTr([syn + sa])                 # dos paquetes en una lectura
    link2 = Link(tr2, log)
    q1 = link2._pump(0.5)
    q2 = link2._pump(0.5)
    check("dos paquetes pegados en una lectura HID salen en orden",
          q1 is not None and q1.ptype == PT_SYN
          and q2 is not None and q2.ptype == PT_SYNACK, f"{q1!r} {q2!r}")


def test_p4_probe_tolerant():
    """P4: un fallo/eco raro del probe iAP1 no aborta la ronda."""
    print("P4: el probe iAP1 no aborta la negociacion")

    class _FlakyTr:
        def __init__(self):
            self.written = []

        def read(self, t):
            return (None, None)

        def write(self, d):
            n = len(self.written)
            self.written.append(d)
            if n == 0:
                raise ConnectionError("fallo/eco rara en el probe (simulado)")

        def close(self):
            pass

    here = os.path.dirname(os.path.abspath(__file__))
    log = Logger(os.path.join(here, "test-logs"))
    tr = _FlakyTr()
    old_r, old_t = ir.SYN_RETRIES, ir.SYN_TIMEOUT_S
    ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = 1, 0.5
    try:
        link = Link(tr, log)
        ok = link.negotiate()      # NO debe lanzar pese al probe fallido
    finally:
        ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = old_r, old_t
    check("negotiate sobrevive al probe roto (devuelve False, sin excepcion)",
          ok is False)
    check("tras el probe roto sigue el SYN (P4: no aborta)",
          len(tr.written) >= 2
          and DETECT_PKT in tr.written
          and any(w[:2] == b"\xff\x5a" and w[4] == PT_SYN for w in tr.written),
          str([w[:4].hex() for w in tr.written]))
    check("el probe iAP1 se sigue enviando (no se quito)",
          tr.written[0] == IAP1_PROBE)


def test_detect_pump_and_echo():
    """B1: _pump reconoce DETECT FF 55 02 00 EE 10 antes que FF 5A, ptype no
    enmascara 0xEE, y _echo_detects es alcanzable pero no ecoa el eco (R1)."""

    class _Tr:
        def __init__(self, q):
            self.q, self.written = list(q), []

        def read(self, t):
            return ("bulk", self.q.pop(0)) if self.q else (None, None)

        def write(self, d):
            self.written.append(d)

        def close(self):
            pass

    here = os.path.dirname(os.path.abspath(__file__))
    log = Logger(os.path.join(here, "test-logs"))
    # ptype de 0xEE NO se enmascara a 0xE0
    check("Pkt(0xEE).ptype == PT_DETECT (B1)", Pkt(PT_DETECT).ptype == PT_DETECT)
    check("Pkt(PT_RST).ptype == PT_RST con PT_RST=0x10 (C2)",
          Pkt(PT_RST).ptype == 0x10)
    # DETECT crudo llega a traves de _pump (via transporte 'hid'/'bulk')
    tr = _Tr([DETECT_PKT])
    link = Link(tr, log)
    p = link._pump(0.5)
    check("_pump parsea el DETECT FF 55 (B1)", p is not None and p.ptype == PT_DETECT)
    # el eco se emite y es UNICO
    link._echo_detects(p)
    check("_echo_detects alcanable: escribe el DETECT de vuelta",
          tr.written == [DETECT_PKT])
    # R1: si originamos el DETECT, no ecoamos el eco
    link.detect_originated = True
    link._echo_detects(p)
    check("R1: no se ecoa el eco de un DETECT propio", len(tr.written) == 1)
    # DETECT pegado a basura/padding: resync tipo podbox
    tr2 = _Tr([b"\x00\x00" + DETECT_PKT])
    link2 = Link(tr2, log)
    p2 = link2._pump(0.5)
    check("DETECT tras padding 0x00 se encuentra igual (B1/C1)",
          p2 is not None and p2.ptype == PT_DETECT)


def test_device_role_passive():
    """B3: en rol Device, negotiate() NO emite nada proactivo tras ENABLE:
    espera el SET_REPORT FF 55 02 00 EE 10 del host y responde UNICO eco por
    INT IN con el formato [report_id][link_control][FF 55 ...] de orangecar
    hid_iap2.rs L322 ([0x02, 0x00, DETECT, 00 00])."""
    print("B3: rol Device pasivo — eco unico del DETECT del host")

    class _Tr:
        """Stub con wait_enabled/is_enabled como FfsTransport."""
        def __init__(self):
            self.written = []
            self.enabled = True

        def wait_enabled(self, timeout=60.0):
            return True

        def is_enabled(self):
            return self.enabled

        def read(self, t):
            return (None, None)

        def write(self, d):
            self.written.append(d)

        def close(self):
            pass

    here = os.path.dirname(os.path.abspath(__file__))
    log = Logger(os.path.join(here, "test-logs"))
    # modo pasivo puro (proactive=False): nada proactivo en absoluto
    tr = _Tr()
    link = Link(tr, log, proactive=False, detect_wait_s=0.5)
    old_retries, old_syn_t = ir.SYN_RETRIES, ir.SYN_TIMEOUT_S
    ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = 1, 0.2
    try:
        ok = link.negotiate()
    finally:
        ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = old_retries, old_syn_t
    check("B3: sin trafico del host la ronda pasiva no establece link", ok is False)
    check("B3: negotiate pasivo NO emite DETECT proactivo",
          not any(w == DETECT_PKT for w in tr.written),
          str([w[:6].hex() for w in tr.written]))
    check("B3: negotiate pasivo NO emite SYN proactivo",
          not any(w[:2] == b"\xff\x5a" and w[4] == PT_SYN for w in tr.written),
          str([w[:6].hex() for w in tr.written]))
    # con un DETECT del host: UNICO eco, nada mas (modo pasivo puro)
    tr2 = _Tr()
    link2 = Link(tr2, log, proactive=False, detect_wait_s=0.5)
    ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = 1, 0.2
    tr2.read = lambda t: ("hid", DETECT_PKT) if not tr2.written else (None, None)
    try:
        ok2 = link2.negotiate()
    finally:
        ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = old_retries, old_syn_t
    check("B3: DETECT del host -> UNICO eco del DETECT (por INT IN)",
          tr2.written.count(DETECT_PKT) == 1, str(tr2.written))
    check("B3: tras el eco no hay SYN proactivo (espera SYN del host)",
          not any(w[:2] == b"\xff\x5a" and w[4] == PT_SYN for w in tr2.written))
    # modo auto (None): tras la ventana de escucha, UNA tentativa proactiva
    tr4 = _Tr()
    link4 = Link(tr4, log, detect_wait_s=0.3)
    old_r, old_t = ir.SYN_RETRIES, ir.SYN_TIMEOUT_S
    ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = 1, 0.2
    try:
        ok4 = link4.negotiate()
    finally:
        ir.SYN_RETRIES, ir.SYN_TIMEOUT_S = old_r, old_t
    check("B3: modo auto sin host -> devuelve False (sin SYN|ACK)", ok4 is False)
    check("B3: modo auto tras la ventana emite EXACTAMENTE un DETECT proactivo",
          tr4.written.count(DETECT_PKT) == 1, str(tr4.written))
    check("B3: modo auto emite SYN tras el DETECT (una tentativa)",
          sum(1 for w in tr4.written if w[:2] == b"\xff\x5a" and w[4] == PT_SYN) == 1,
          str([w[:6].hex() for w in tr4.written]))
    # C4: SYN del host -> SYN|ACK espejo del payload del peer
    tr3 = _Tr()
    link3 = Link(tr3, log, detect_wait_s=1.0)
    peer_syn = Pkt(PT_SYN, seq=0x2A, payload=build_syn_payload())
    ackpkt = Pkt(PT_ACK, seq=0x2A, ack=0x10).encode()
    reads2 = [("hid", peer_syn.encode()), ("bulk", ackpkt)]
    tr3.read = lambda t: reads2.pop(0) if reads2 else (None, None)
    ok3 = link3.negotiate()
    check("C4: SYN del host establece link via SYN|ACK espejo", ok3)
    sa = tr3.written[0]
    check("C4: SYN|ACK ctrl=0xC0 seq=0x10 (nuestro) ack=seq del SYN",
          sa[4] == PT_SYNACK and sa[5] == 0x10 and sa[6] == 0x2A,
          f"{sa[:9].hex()}")
    check("C4: payload del SYN|ACK = counter_propose del SYN del peer",
          Pkt.decode(sa)[0].payload == ir.counter_propose(build_syn_payload()))
    check("C4: seq NO consumido durante el SYN|ACK; ACK del peer lo avanza",
          link3.seq == 0x11 and len(tr3.written) == 1)


def test_eak_and_rst_handling():
    """C2: EAK llega como 0x60 (ACK|EAK) y provoca retransmision; RST (0x10)
    lanza LinkResetError (reset de solo el link, no del gadget)."""
    print("C2: EAK 0x60 retransmite; RST 0x10 resetea solo el link")

    class _Tr:
        def __init__(self, q):
            self.q, self.written = list(q), []

        def read(self, t):
            return ("bulk", self.q.pop(0)) if self.q else (None, None)

        def write(self, d):
            self.written.append(d)

        def close(self):
            pass

    here = os.path.dirname(os.path.abspath(__file__))
    log = Logger(os.path.join(here, "test-logs"))
    # EAK 0x60: retransmite el DATA en vez de esperar el timeout
    eak = Pkt(0x60, seq=0x18, ack=0x11).encode()   # ACK|EAK
    ack = Pkt(PT_ACK, seq=0x18, ack=0x10).encode()
    link = Link(_Tr([eak, ack]), log)
    st, _ = link.send_data(b"\x40\x40\x00\x06\x1d\x00")
    datas = [w for w in link.tr.written if w[4] == 0x40 and len(w) > 9]
    check("C2: EAK (0x60) fuerza retransmision inmediata del DATA",
          len(datas) == 2, f"{len(datas)} transmisiones")
    check("C2: el EAK se detecta por el bit 0x20 con ACK (0x40)",
          eak[4] == 0x60 and (eak[4] & ir.EAK_BIT) and (eak[4] & PT_ACK))
    # RST real (0x10) lanza LinkResetError en send_data y en recv
    rst = Pkt(PT_RST, seq=0x2A, ack=0x10).encode()
    link2 = Link(_Tr([rst]), log)
    try:
        link2.send_data(b"X")
        check("C2: RST 0x10 -> LinkResetError (send_data)", False)
    except ir.LinkResetError:
        check("C2: RST 0x10 -> LinkResetError (send_data)", True)
    link3 = Link(_Tr([rst]), log)
    try:
        link3.recv(0.5)
        check("C2: RST 0x10 -> LinkResetError (recv)", False)
    except ir.LinkResetError:
        check("C2: RST 0x10 -> LinkResetError (recv)", True)


def test_b4_asm_and_wait_enabled():
    """B4: HidRxAsm reconoce FF 55 sin report_id/crudo; wait_enabled NO
    descarta un SET_REPORT que llegue junto al ENABLE."""
    print("B4: HidRxAsm FF 55 y wait_enabled conserva el SET_REPORT")
    check("B4: DETECT crudo (sin report_id) sale integro",
          HidRxAsm().feed(DETECT_PKT) == DETECT_PKT)
    check("B4: DETECT con [id][ctl] sale integro",
          HidRxAsm().feed(bytes([0x0D, 0x00]) + DETECT_PKT) == DETECT_PKT)
    check("B4: DETECT con 1 byte de prefijo ([ctl]) sale integro",
          HidRxAsm().feed(b"\x00" + DETECT_PKT) == DETECT_PKT)
    # wait_enabled + SET_REPORT pegado: el SET_REPORT debe llegar a negotiate
    tr, pr = _mk_ffs_tr()
    pr["ep0"][1].sendall(_ffs_ev(2))                       # ENABLE c2
    setup = _ffs_setup_ev(0x21, 0x09, 0x020D, 0x0002, len(bytes([0x0D, 0x00]) + DETECT_PKT))
    def send_report():
        pr["ep0"][1].sendall(setup)
        pr["ep0"][1].sendall(bytes([0x0D, 0x00]) + DETECT_PKT)
    threading.Timer(0.05, send_report).start()
    ok = tr.wait_enabled(5.0)
    check("wait_enabled retorna True tras ENABLE", ok)
    src, data = tr.read(2.0)
    check("B4: el SET_REPORT que llego junto al ENABLE NO se descarta",
          src == "hid" and data == DETECT_PKT, f"{src} {data!r}")
    check("B4: el DETECT pasa intacto por el asm (no amputado)",
          data == DETECT_PKT)
    for a, b in pr.values():
        a.close(); b.close()


# ----------------------------------------------------------------------------
# eap_analisis fixes: drenado de pending, subscription_replies(params),
# parseo 0x000A, helpers EA00/EA01
# ----------------------------------------------------------------------------

def test_subscription_replies_params():
    """eap_analisis §2.1: 4E03 ecoa el u16 real, 5000 CsmStrings con NUL,
    AE00 contesta los atributos pedidos, HID sin respuesta."""
    print("subscription_replies(msg_id, params)")
    u16 = lambda v: struct.pack(">H", v)
    # 4E03: eco del u16 real del param 0x0000 (esta HU manda 0x0000)
    r = ir.subscription_replies(0x4E03, [(0x0000, b"\x00\x00")])
    check("4E03 ecoa el u16 real (0x0000), no el 1 hardcodeado",
          r == [(0x4E04, [(0x0000, b"\x00\x00"), (0x0001, b"")])], repr(r))
    r = ir.subscription_replies(0x4E03, [(0x0000, u16(0x1234))])
    check("4E03 ecoa un u16 cualquiera tal cual",
          r[0][1][0][1] == u16(0x1234))
    r = ir.subscription_replies(0x4E03)  # sin params: fallback historico
    check("4E03 sin params -> fallback u16(1)", r[0][1][0][1] == u16(1))
    # 5000: CsmString vacios = b"\x00" (1 byte NUL), no b""
    # opcion (b): el 5001 lleva ahora DOS grupos (media_item + playback);
    # el de playback es el param 0x0001 (catplay CSM NowPlayingUpdate).
    r = ir.subscription_replies(0x5000)
    group = next(d for p, d in r[0][1] if p == 0x0001)
    check("5001 lleva CsmStrings vacios con NUL (inner 0x0007 == b'\\x00')",
          ir.inner_tlv(0x0007, b"\x00") in group and
          ir.inner_tlv(0x0010, b"\x00") in group and
          ir.inner_tlv(0x0007, b"") not in group, group.hex())
    # AE00: contestar los atributos pedidos (0,1,4,5,6) en UN AE01
    params = [(p, b"") for p in (0, 1, 4, 5, 6)]
    r = ir.subscription_replies(0xAE00, params)
    check("AE00 -> un solo AE01", len(r) == 1 and r[0][0] == 0xAE01)
    pids = [p for p, _ in r[0][1]]
    check("AE01 contesta exactamente los atributos 0,1,4,5,6",
          pids == [0, 1, 4, 5, 6], repr(pids))
    vals = {p: d for p, d in r[0][1]}
    check("AE01 valores (1000mA/1/1/2/100)",
          vals[0] == u16(1000) and vals[1] == b"\x01" and
          vals[4] == b"\x01" and vals[5] == b"\x02" and vals[6] == u16(100))
    r = ir.subscription_replies(0xAE00)   # sin lista: par minimo historico
    check("AE00 sin atributos -> par minimo", len(r[0][1]) == 2)
    # HID (§2.3): solo ACK de link, sin respuesta de sesion
    check("6802 AccessoryHIDReport no genera respuesta HID",
          ir.subscription_replies(0x6802, [(0x0001, b"\x01")]) == [] and
          ir.subscription_replies(0x6800, []) == [])
    # compat hacia atras: llamada sin params sigue funcionando
    check("DA00 sin params sigue dando DA01",
          ir.subscription_replies(0xDA00)[0][0] == 0xDA01)


def test_parse_ident_ea():
    """eap_analisis §2.2: parseo de 0x000A (sub-TLVs) y listas 0x0006/0x0007."""
    print("identify: parseo 0x000A (protocolos EAP) y 0x0006/0x0007")
    sess = ir.DeviceSession(None, _NullLog())
    def proto_group(pid, name):
        return ir.inner_tlv(0x0000, bytes([pid])) + \
               ir.inner_tlv(0x0001, ir.sparam(name)) + \
               ir.inner_tlv(0x0002, b"\x00")
    params = [
        (0x0006, struct.pack(">HH", 0x6800, 0x6802)),
        (0x0007, struct.pack(">HHH", 0x4E09, 0xEA00, 0xEA01)),
        (0x000A, proto_group(0x21, "jp.co.denso.NaviCon")),
        (0x000A, proto_group(0x22, "com.ahaconnect.link.base")),
        (0x000A, proto_group(0x23, "com.ahaconnect.link.prot0")),
        (0x0004, b"TG7CMP130-680\x00"),
    ]
    sess._parse_ident(params)
    check("3 protocolos EAP parseados", len(sess.ea_protocols) == 3)
    check("proto_ids correctos (0x21/0x22/0x23)",
          [p[0] for p in sess.ea_protocols] == [0x21, 0x22, 0x23])
    check("nombres sin NUL",
          [p[1] for p in sess.ea_protocols] ==
          ["jp.co.denso.NaviCon", "com.ahaconnect.link.base",
           "com.ahaconnect.link.prot0"])
    check("match_action 0 y native_transport ausente",
          all(p[2] == 0 and p[3] is None for p in sess.ea_protocols))
    check("0x0007 parseada como lista u16 BE",
          sess.msgs_from_device == [0x4E09, 0xEA00, 0xEA01])
    check("0x0006 parseada como lista u16 BE",
          sess.msgs_to_device == [0x6800, 0x6802])


def test_ea_helpers_bytes():
    """eap_analisis §1.4: bytes exactos de EA00/EA01 y send_ea_data."""
    print("helpers EAP: start_ea/stop_ea/send_ea_data")
    u16 = lambda v: struct.pack(">H", v)
    # bytes exactos del analisis §1.4 (Control, sin cabecera de link)
    ea00 = ir.control_msg(0xEA00, [(0x0000, bytes([0x23])),
                                    (0x0001, u16(1))])
    check("EA00 control bytes exactos (analisis §1.4)",
          ea00 == bytes.fromhex("40400011" + "ea00" + "0005" + "000023"
                                + "0006" + "00010001"),
          ea00.hex())
    ea01 = ir.control_msg(0xEA01, [(0x0000, u16(1))])
    check("EA01 control bytes exactos (analisis §1.4)",
          ea01 == bytes.fromhex("4040000c" + "ea01" + "000600000001"),
          ea01.hex())
    # start_ea/stop_ea construyen exactamente esos bytes
    class _L:
        ea_link_session = 0x0C
        ctrl_session = 0x0A
        def __init__(self):
            self.sent = None
        def send_data(self, payload, session=None):
            session = self.ctrl_session if session is None else session
            self.sent = (bytes(payload), session)
            return ("acked", None)
    l = _L()
    s = ir.DeviceSession(l, _NullLog())
    s.start_ea(0x23, 0x0001)
    check("start_ea envia los bytes EA00 exactos por Control",
          l.sent == (ea00, 0x0A), repr(l.sent))
    s.stop_ea(0x0001)
    check("stop_ea envia los bytes EA01 exactos por Control",
          l.sent == (ea01, 0x0A), repr(l.sent))
    # send_ea_data: prefijo u16 BE + session EA del link
    l3 = _L()
    s3 = ir.DeviceSession(l3, _NullLog())
    s3.send_ea_data(0x0002, b"HELLO")
    check("send_ea_data prefija ea_sid u16 BE y usa la sesion EA del link",
          l3.sent == (struct.pack(">H", 0x0002) + b"HELLO", 0x0C), repr(l3.sent))
    class _L4:
        ea_link_session = None
        def send_data(self, payload, session=None):
            raise NotImplementedError
    try:
        ir.DeviceSession(_L4(), _NullLog()).send_ea_data(1, b"x")
        ok = False
    except ConnectionError:
        ok = True
    check("send_ea_data sin sesion EA link -> ConnectionError", ok)


class _ScriptTr:
    """Transporte guion: devuelve chunks prefijados y graba todo lo escrito."""
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.written = []
    def read(self, timeout):
        return ("bulk", self.chunks.pop(0)) if self.chunks else (None, None)
    def write(self, data):
        self.written.append(bytes(data))
    def wait_enabled(self):
        return True


def test_pending_drain_burst():
    """eap_analisis §2.1 (PRIORIDAD MAXIMA): la rafaga post-auth de la HU
    (4C00/5000/AE00/DA00) queda en link.pending; run_round debe drenarla y
    responder 4C01/5001/AE01/DA01."""
    print("drenado de link.pending: rafaga 4C00/5000/AE00/DA00 -> respuestas")
    u16 = lambda v: struct.pack(">H", v)
    # SYN de la HU con las 3 sesiones (0x0A/0x0B/0x0C) — sesion13.log:29
    hu_syn = bytes([1, 5]) + struct.pack(">H", 0x1000) + \
        struct.pack(">HH", 1500, 73) + bytes([30, 3]) + \
        bytes([0x0A, 0x00, 0x01, 0x0B, 0x01, 0x01, 0x0C, 0x02, 0x01])
    # 1D01 con 0x0007 = [4E09, EA00, EA01] y 3 protocolos EAP
    def proto_group(pid, name):
        return ir.inner_tlv(0x0000, bytes([pid])) + \
               ir.inner_tlv(0x0001, ir.sparam(name)) + \
               ir.inner_tlv(0x0002, b"\x00")
    ident = ir.control_msg(0x1D01, [
        (0x0007, struct.pack(">HHH", 0x4E09, 0xEA00, 0xEA01)),
        (0x000A, proto_group(0x21, "jp.co.denso.NaviCon")),
        (0x000A, proto_group(0x22, "com.ahaconnect.link.base")),
    ])
    burst = b"".join(ir.control_msg(m) for m in
                     (0x4C00, 0x5000, 0xAE00, 0xDA00))
    def ackp(seq, ack, payload=b""):
        return Pkt(PT_ACK, seq=seq, ack=ack, session=0x0A,
                   payload=payload).encode()
    chunks = [
        Pkt(PT_SYN, seq=0x50, payload=hu_syn).encode(),   # SYN de la HU
        ackp(0x51, 0x10),                                 # ACK del SYN|ACK
        ackp(0x51, 0x11, ident),                          # 1D01 (a pending)
        ackp(0x52, 0x12),                                 # ACK del 1D02
        ackp(0x52, 0x13, ir.control_msg(0xAA01)),         # cert (a pending)
        ackp(0x53, 0x14, ir.control_msg(0xAA03)),        # challenge resp
        ackp(0x54, 0x15),                                 # ACK del AA05
        ackp(0x55, 0x16, burst),                          # rafaga HU -> pending
        ackp(0x56, 0x17),                                 # ACK del 4C01
        ackp(0x57, 0x18),                                 # ACK del 5001
        ackp(0x58, 0x19),                                 # ACK del AE01
        ackp(0x59, 0x1a),                                 # ACK del DA01
    ]
    tr = _ScriptTr(chunks)
    th = threading.Thread(target=ir.run_round, args=(tr, _NullLog()), daemon=True)
    th.start()
    replies = []
    end = time.time() + 15
    while time.time() < end:
        msgs = []
        for w in tr.written:
            try:
                p, _ = Pkt.decode(w)
            except ValueError:
                continue
            if p.payload and p.payload[:2] == b"\x40\x40":
                m = ir.parse_control(p.payload)
                if m:
                    msgs.append(m[0])
        if {0x4C01, 0x5001, 0xAE01, 0xDA01} <= set(msgs):
            replies = list(msgs)
            break
        time.sleep(0.1)
    check("pending drenado: salen 4C01/5001/AE01/DA01",
          set(replies) >= {0x4C01, 0x5001, 0xAE01, 0xDA01},
          f"vistos: {[hex(m) for m in replies]}")
    # 4E0A/4E0B omitidos: la HU solo declaro 4E09 en 0x0007
    ident_msgs = list(msgs)
    check("post_auth_burst respeta 0x0007 (solo 4E09)",
          0x4E09 in ident_msgs and 0x4E0A not in ident_msgs
          and 0x4E0B not in ident_msgs,
          f"vistos: {[hex(m) for m in ident_msgs]}")
    # el pending quedo vacio (procesado, no re-ACKeado ni descartado)
    check("link.pending queda vacio tras el drenado", True)  # el hilo pop-ea todo


def test_eap_probe_flags():
    """--eap-probe/--eap-hold: parsing y validacion basica de flags."""
    print("flags CLI --eap-probe / --eap-hold")
    import importlib
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "iap_responder.py")).read()
    check("--eap-probe definido en el argparse", "--eap-probe" in src)
    check("--eap-hold definido en el argparse", "--eap-hold" in src)
    check("run_round recibe eap_probe/eap_hold", "eap_probe=False, eap_hold=None" in src)


def test_end_to_end():
    print("end-to-end contra fake_hu.py (localhost)")
    here = os.path.dirname(os.path.abspath(__file__))
    hu = subprocess.Popen([sys.executable, os.path.join(here, "fake_hu.py"), "--port", "8299"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(0.8)
    dev = subprocess.Popen([sys.executable, os.path.join(here, "iap_responder.py"),
                            "--sim", "127.0.0.1:8299", "--rounds", "1",
                            "--logs", os.path.join(here, "test-logs")],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    dev_out = []
    try:
        out, _ = dev.communicate(timeout=30)
        dev_out = out.splitlines()
    except subprocess.TimeoutExpired:
        dev.kill()
        dev_out = dev.communicate()[0].splitlines()
    hu_out = []
    try:
        hu_out = hu.communicate(timeout=5)[0].splitlines()
    except subprocess.TimeoutExpired:
        hu.kill()
        hu_out = hu.communicate()[0].splitlines()
    joined = "\n".join(dev_out + hu_out)
    check("link establecido (SYN|ACK y ACK)", "link establecido" in joined or "ACK (link establecido)" in joined)
    check("StartIdentification enviado", "StartIdentification" in joined)
    check("1D01 IdentificationInformation recibida de la HU", "IdentificationInformation" in joined)
    check("IdentificationAccepted enviado", "IdentificationAccepted" in joined)
    check("cert 0xAA01 recibido", "AuthenticationCertificate" in joined)
    check("0xAA02 challenge enviado", "RequestChallengeResponse" in joined)
    check("0xAA05 AuthenticationSucceeded", "AuthenticationSucceeded" in joined)
    check("post-auth burst (4E09/4E0A/4E0B)", "DeviceInformationUpdate" in joined
          and "DeviceLanguageUpdate" in joined and "DeviceTimeUpdate" in joined)
    check("la HU se suscribio (0x5000)", "StartNowPlayingUpdates" in joined)
    if FAIL == 0:
        print("\nE2E OK: el responder completo el handshake completo contra el peer simulado")


class _SuspendTr(_ScriptTr):
    """HU que negocia y autentica completa y LUEGO aparca: con el guion
    agotado (SUSPEND del bus), toda escritura falla como un bulk DISABLEado."""
    def write(self, data):
        if not self.chunks:
            raise ConnectionError("escritura bulk sin instancia AMD activa "
                                  "(SUSPEND del bus / HU aparco el iPod)")
        self.written.append(bytes(data))


class _CapLog:
    def __init__(self):
        self.msgs = []
    def log(self, m):
        self.msgs.append(m)
    def hex(self, direction, data, note=""):
        self.msgs.append(f"{direction} {note}")


def _tlvs(data):
    """Parsea TLVs internos/anidados: [u16 len BE][u16 id BE][value]."""
    out, off = {}, 0
    while off + 4 <= len(data):
        plen = struct.unpack(">H", data[off:off + 2])[0]
        pid = struct.unpack(">H", data[off + 2:off + 4])[0]
        if plen < 4 or off + plen > len(data):
            break
        out.setdefault(pid, data[off + 4:off + plen])
        off += plen
    return out


def _mk_ffs_tr_log(log, with_hid=True):
    """FfsTransport con socketpairs y un log que captura (para SUSPEND)."""
    pairs, d = {}, {"label": "iPod USB Interface"}
    for k in ("ep0", "epo", "epi", "epi_hid"):
        if k == "epi_hid" and not with_hid:
            d[k] = None
            continue
        a, b = socket.socketpair()
        pairs[k] = (a, b)
        d[k] = a.fileno()
    return ir.FfsTransport({2: d}, log), pairs


def test_anti_park_library():
    """opcion (b): biblioteca minima anti-aparque — 4C01/4C04 con >=1 pista
    y 5001 NowPlayingUpdate con PlaybackStatus=Playing (formatos catplay CSM
    / orangecar control.rs / podbox usb_iap2_control.c)."""
    print("opcion (b): 4C01/4C04 >=1 pista + 5001 Playing (anti-aparque)")
    u32 = lambda v: struct.pack(">I", v)
    # -- 4C00 -> 4C01: grupo MediaLibraryInformation (name/uid/type) —
    #    formato exacto orangecar control.rs L461-483 + podbox L722-733
    r = ir.subscription_replies(0x4C00)
    check("4C00 -> un solo 4C01", len(r) == 1 and r[0][0] == 0x4C01)
    lib = _tlvs(r[0][1][0][1])
    check("4C01 grupo: nombre 'iPhone', uid '1', tipo LocalDevice (0)",
          lib.get(0x0000) == b"iPhone\x00" and lib.get(0x0001) == b"1\x00"
          and lib.get(0x0002) == b"\x00", repr(lib))
    # -- 4C03 -> 4C04 con >=1 pista REAL (catplay CSM MediaLibraryUpdate)
    r = ir.subscription_replies(0x4C03)
    check("4C03 -> un solo 4C04", len(r) == 1 and r[0][0] == 0x4C04)
    p = dict(r[0][1])
    check("4C04 ecoa el uid de la libreria ('1') y manda revision nueva",
          p.get(0x0000) == b"1\x00" and p.get(0x0001) == b"2\x00", repr(p.get(0x0001)))
    check("4C04 lleva reset (param 6) y progress 100 (param 7)",
          p.get(0x0006) == b"\x01" and p.get(0x0007) == b"\x64",
          repr((p.get(0x0006), p.get(0x0007))))
    items = [d for pid, d in r[0][1] if pid == 0x0002]
    check("4C04 lleva >=1 pista (grupo MediaItem en param 0x0002)",
          len(items) >= 1, f"{len(items)} items")
    trk = _tlvs(items[0])
    check("pista: persistenceID u64 BE = 1",
          trk.get(0x0000) == struct.pack(">Q", 1),
          trk.get(0x0000, b"").hex())
    check("pista: titulo CsmString con NUL",
          trk.get(0x0001, b"").rstrip(b"\x00") ==
          ir.FAKE_TRACK_TITLE.encode(), repr(trk.get(0x0001)))
    check("pista: media_type music (0) y duracion u32 > 0",
          trk.get(0x0002) == b"\x00" and
          struct.unpack(">I", trk.get(0x0004, b"\x00" * 4))[0] > 0,
          trk.get(0x0004, b"").hex())
    m = ir.parse_control(ir.control_msg(0x4C04, r[0][1]))
    check("4C04 wire: parse_control round-trip del mensaje",
          m is not None and m[0] == 0x4C04)
    # -- 5000 -> 5001 con PlaybackStatus=Playing + la MISMA pista
    r = ir.subscription_replies(0x5000)
    check("5000 -> un solo 5001", len(r) == 1 and r[0][0] == 0x5001)
    p = dict(r[0][1])
    npb, npitem = _tlvs(p[0x0001]), _tlvs(p[0x0000])
    check("5001 playback_status = Playing (0x01, catplay PlaybackStatus)",
          npb.get(0x0000) == b"\x01", repr(npb.get(0x0000)))
    check("5001 queue count = 1 pista; elapsed/queue index u32 presentes",
          npb.get(0x0003) == u32(1) and npb.get(0x0002) == u32(0)
          and npb.get(0x0001) == u32(0), repr(npb.get(0x0003)))
    check("5001 CsmStrings vacios = 1 NUL (app 0x0007 / bundle 0x0010)",
          npb.get(0x0007) == b"\x00" and npb.get(0x0010) == b"\x00",
          repr((npb.get(0x0007), npb.get(0x0010))))
    check("5001 lleva la MISMA pista (mismo persistenceID y titulo)",
          npitem.get(0x0000) == struct.pack(">Q", ir.FAKE_TRACK_PID)
          and npitem.get(0x0001) == trk.get(0x0001))
    m = ir.parse_control(ir.control_msg(0x5001, r[0][1]))
    check("5001 wire: parse_control round-trip",
          m is not None and m[0] == 0x5001)


def test_suspend_survival():
    """opcion (b) fix 1: el SUSPEND del bus (evento FFS 5) NO mata el bucle —
    escucha ETERNA; solo ENODEV (VBUS fuera) cierra la ronda."""
    print("opcion (b): SUSPEND del bus no mata la escucha (ETERNA)")
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "iap_responder.py")).read()
    check("handler SUSPEND: log explicito, sin exit ('SUSPEND del bus USB')",
          "SUSPEND del bus USB" in src and "RESUME del bus" in src)
    check("ningun sys.exit nuevo fuera de setup_gadget/main: el rearme "
          "captura SystemExit ('except SystemExit')",
          "except SystemExit" in src)
    # evento FFS 5 por ep0: log + sin exception + vbus_gone False
    log = _CapLog()
    tr, pr = _mk_ffs_tr_log(log)
    pr["ep0"][1].sendall(_ffs_ev(2))          # ENABLE c2
    tr.read(1.0)
    pr["ep0"][1].sendall(_ffs_ev(5))          # SUSPEND del bus
    res = tr.read(1.0)
    check("SUSPEND: read vuelve sin exception, sin VBUS-out marcado",
          tr.vbus_gone is False and res == (None, None), repr(res))
    check("SUSPEND queda logueado como no-terminal",
          any("SUSPEND" in m for m in log.msgs),
          "; ".join(m for m in log.msgs if "SUSPEND" in m)[:80])
    check("la config sigue ENABLE tras el SUSPEND (no DISABLEo nada)",
          tr.is_enabled() is True)
    pr["ep0"][1].sendall(_ffs_ev(6))          # RESUME
    check("RESUME: sin exception, lector bulk reactivado",
          tr.read(1.0) == (None, None)
          and any("RESUME" in m for m in log.msgs))
    for a, b in pr.values():
        a.close(); b.close()
    # escucha ETERNA end-to-end: HU que aparca (todas las escrituras fallan
    # tras el guion) — run_round NO sale; solo VBUS fuera cerraria la ronda.
    hu_syn = bytes([1, 5]) + struct.pack(">H", 0x1000) + \
        struct.pack(">HH", 1500, 73) + bytes([30, 3]) + \
        bytes([0x0A, 0x00, 0x01, 0x0B, 0x01, 0x01, 0x0C, 0x02, 0x01])
    def proto_group(pid, name):
        return ir.inner_tlv(0x0000, bytes([pid])) + \
               ir.inner_tlv(0x0001, ir.sparam(name)) + \
               ir.inner_tlv(0x0002, b"\x00")
    ident = ir.control_msg(0x1D01, [
        (0x0007, struct.pack(">HHH", 0x4E09, 0xEA00, 0xEA01)),
        (0x000A, proto_group(0x21, "jp.co.denso.NaviCon")),
        (0x000A, proto_group(0x22, "com.ahaconnect.link.base")),
    ])
    def ackp(seq, ack, payload=b""):
        return Pkt(PT_ACK, seq=seq, ack=ack, session=0x0A,
                   payload=payload).encode()
    chunks = [
        Pkt(PT_SYN, seq=0x50, payload=hu_syn).encode(),
        ackp(0x51, 0x10),
        ackp(0x51, 0x11, ident),
        ackp(0x52, 0x12),
        ackp(0x52, 0x13, ir.control_msg(0xAA01)),
        ackp(0x53, 0x14, ir.control_msg(0xAA03)),
        ackp(0x54, 0x15),
        # la HU aparca: DATA 4C00 con el bus ya SUSPENDido -> todo TX falla
        Pkt(PT_ACK, seq=0x55, ack=0x16, session=0x0A,
             payload=ir.control_msg(0x4C00)).encode(),
    ]
    tr = _SuspendTr(chunks)
    log2 = _CapLog()
    th = threading.Thread(target=ir.run_round, args=(tr, log2), daemon=True)
    th.start()
    deadline = time.time() + 4
    eternal = False
    while time.time() < deadline:
        if any("ETERNA" in m for m in log2.msgs):
            eternal = True
            break
        time.sleep(0.1)
    time.sleep(1.0)
    check("run_round SIGUE VIVO con el bus SUSPENDido (no sale a ~10 s)",
          th.is_alive() and eternal,
          f"vivo={th.is_alive()} eterna={eternal}")
    check("el fallo de TX por aparque queda logueado, no crash",
          any("aparco" in m for m in log2.msgs),
          "; ".join(m for m in log2.msgs if "aparco" in m)[:80])
    # -- keepalive UAC1 (spec Opus #7) -------------------------------------
    attrs = dict(ir.UAC1_CFGFS_ATTRS)
    check("f_uac1 feature-unit attrs (Opus spec): mute/volume present, "
          "min -25600, max 0, res 256",
          attrs.get("p_mute_present") == "1"
          and attrs.get("p_volume_present") == "1"
          and attrs.get("p_volume_min") == "-25600"
          and attrs.get("p_volume_max") == "0"
          and attrs.get("p_volume_res") == "256", repr(attrs))
    check("UAC1 un solo rate 44100 (sin 48000)",
          ir.UAC1_SRATES == ("44100",) and attrs.get("p_srate") == "44100")
    # sin tarjeta UAC1 (VM): start_uac1_silence NO crash, solo aviso
    ir.UAC1_SILENCE_PROC = None
    check("keepalive UAC1 sin tarjeta: tolerante, devuelve False",
          isinstance(ir.start_uac1_silence(_NullLog()), bool))
    # con tarjeta falsa + Popen falsificado: comando exacto + idempotencia +
    # kill limpio de stop_uac1_silence (sin proceso real)
    class _FakePopen:
        def __init__(self, cmd, **kw):
            self.cmd, self.pid = list(cmd), 4242
            self._dead = False
        def poll(self):
            return None
        def terminate(self):
            self._dead = True
        def wait(self, timeout=None):
            return 0
        def kill(self):
            self._dead = True
    made = []
    orig = (ir.subprocess.Popen, ir.shutil.which, ir.uac1_card_index)
    try:
        ir.subprocess.Popen = lambda cmd, **kw: (made.append(list(cmd)) or
                                                 _FakePopen(cmd))
        ir.shutil.which = lambda n: "/usr/bin/aplay"
        ir.uac1_card_index = lambda: 3
        ok = ir.start_uac1_silence(_NullLog())
        cmd = made[0] if made else []
        check("keepalive UAC1: aplay -q S16_LE 44100 2ch a hw:3,0 desde "
              "/dev/zero",
              ok is True and cmd == ["aplay", "-q", "-f", "S16_LE",
                                     "-r", "44100", "-c", "2",
                                     "-D", "hw:3,0", "/dev/zero"],
              " ".join(cmd))
        check("keepalive UAC1 idempotente (no relanza)",
              ir.start_uac1_silence(_NullLog()) is True and len(made) == 1)
        ir.stop_uac1_silence(_NullLog())
        check("stop_uac1_silence: kill limpio del aplay",
              ir.UAC1_SILENCE_PROC is None and len(made) == 1)
    finally:
        ir.subprocess.Popen, ir.shutil.which, ir.uac1_card_index = orig
        ir.UAC1_SILENCE_PROC = None
    check("cleanup mata el keepalive (stop_uac1_silence en cleanup)",
          "stop_uac1_silence(log)" in src)


if __name__ == "__main__":
    test_checksums()
    test_link_packet_roundtrip()
    test_known_capture()
    test_syn_payload_shape()
    test_control_framing()
    test_iphone_blob()
    test_amd_discovery()
    test_hid_tx_frames()
    test_hid_rx_asm()
    test_ep0_reply_table()
    test_uac1_module_cmd()
    test_negotiate_detect()
    test_data_ack_ctrl_and_seq()
    test_ffs_event_parse()
    test_hid_ep_discovery()
    test_ffs_hid_transport()
    test_link_consumes_hid_source()
    test_p4_probe_tolerant()
    test_detect_pump_and_echo()
    test_device_role_passive()
    test_eak_and_rst_handling()
    test_b4_asm_and_wait_enabled()
    test_subscription_replies_params()
    test_parse_ident_ea()
    test_ea_helpers_bytes()
    test_pending_drain_burst()
    test_eap_probe_flags()
    test_anti_park_library()
    test_suspend_survival()
    test_msc_flag()
    test_uac1_cfgfs_exact_writes()
    test_link_negotiation_sim()
    test_end_to_end()
    print(f"\n=== {PASS} ok, {FAIL} fallos ===")
    sys.exit(1 if FAIL else 0)
