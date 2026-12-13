#!/usr/bin/env python3
"""fake_hu.py — simulador mínimo del LADO ACCESORIO (rol head unit Denso).

Acepta el handshake iAP2 iniciado por iap_responder.py (rol dispositivo/iPhone):
  - eco del probe/detect
  - SYN -> SYN|ACK -> ACK
  - StartIdentification (0x1D00) -> IdentificationInformation (0x1D01)
  - IdentificationAccepted (0x1D02) -> arranque de sesion Control
  - RequestAuthCertificate (0xAA00) -> cert dummy (0xAA01)
  - Challenge (0xAA02) -> respuesta dummy (0xAA03)
  - AuthenticationSucceeded (0xAA05) -> post-auth: StartNowPlayingUpdates (0x5000)

Prueba end-to-end en localhost:
    python3 fake_hu.py --port 8199 &
    python3 iap_responder.py --sim 127.0.0.1:8199 --rounds 1
"""
import argparse
import os
import select
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from iap_responder import (Pkt, Link, Logger, PT_SYN, PT_SYNACK, PT_ACK, PT_EAK,
                            PT_RST, PT_DETECT, IAP1_PROBE, DETECT_PKT,
                            build_syn_payload, control_msg, parse_control,
                            M_START_IDENT, M_IDENT_INFO, M_IDENT_ACCEPTED,
                            M_REQUEST_CERT, M_AUTH_CERT, M_CHALLENGE,
                            M_CHALLENGE_RESP, M_AUTH_SUCCEEDED)

FAKE_CERT = b"\x30\x82" + b"A" * 64  # cert MFi dummy (contenido irrelevante)


class FakeHu:
    def __init__(self, conn, log):
        self.conn, self.log = conn, log
        self.seq = 0x18   # como la HU Jaguar capturada
        self.ack = 0x00
        self.rxbuf = b""
        self.ctrl_session = 0x01

    def send(self, pkt, note=""):
        raw = pkt.encode()
        self.conn.sendall(raw)
        self.log.hex("HU>", raw, note or repr(pkt))

    def send_data(self, payload, note=""):
        self.seq = (self.seq + 1) & 0xFF
        pkt = Pkt(PT_ACK | 0x08, seq=self.seq, ack=self.ack,
                   session=self.ctrl_session, payload=payload)
        self.send(pkt, note)
        return pkt

    def expect_ack(self, timeout=2.0):
        end = time.time() + timeout
        while time.time() < end:
            p = self.pump(0.3)
            if p is None:
                continue
            if p.ptype == PT_ACK and p.ack == self.seq:
                return True
        return False

    def pump(self, timeout):
        """Lee un paquete iAP2 del socket (con reensamblado)."""
        end = time.time() + timeout
        while True:
            i = self.rxbuf.find(b"\xff\x5a")
            if i >= 0:
                self.rxbuf = self.rxbuf[i:]
                try:
                    pkt, used = Pkt.decode(self.rxbuf)
                except ValueError as e:
                    if "incompleto" not in str(e):
                        self.rxbuf = self.rxbuf[2:]
                        continue
                else:
                    self.rxbuf = self.rxbuf[used:]
                    self.log.hex("<DEV", pkt.encode(), repr(pkt))
                    return pkt
            # probe iAP1 suelto
            if self.rxbuf.startswith(IAP1_PROBE):
                self.log.hex("<DEV", self.rxbuf[:6], "probe iAP1 -> eco")
                self.conn.sendall(IAP1_PROBE)
                self.rxbuf = self.rxbuf[6:]
                continue
            remaining = end - time.time()
            if remaining <= 0:
                return None
            self.conn.settimeout(min(remaining, 0.5))
            try:
                d = self.conn.recv(4096)
            except socket.timeout:
                continue
            if not d:
                raise ConnectionError("dispositivo desconecto")
            self.log.hex("<DEV", d, "raw")
            self.rxbuf += d

    def run(self):
        # link negotiation iniciada por el dispositivo
        while True:
            p = self.pump(5.0)
            if p is None:
                self.log.log("# timeout esperando inicio del dispositivo")
                return False
            if p.ptype == PT_DETECT:
                self.log.hex("HU>", DETECT_PKT, "eco DETECT")
                self.conn.sendall(DETECT_PKT)
                continue
            if p.ptype == PT_SYN:
                self.ack = p.seq
                # adoptar el session id de Control que propone el dispositivo
                off = 10
                pl = p.payload
                while off + 3 <= len(pl):
                    sid, stype = pl[off], pl[off + 1]
                    if stype == 0 and sid:
                        self.ctrl_session = sid
                    off += 3
                sa = Pkt(PT_SYNACK, seq=self.seq, ack=self.ack,
                         payload=build_syn_payload(self.ctrl_session))
                self.send(sa, "SYN|ACK")
                continue
            if p.ptype == PT_ACK:
                self.log.log("# link establecido (ACK del dispositivo recibido)")
                break
        # sesión Control
        return self.control_flow()

    def control_flow(self):
        # StartIdentification del dispositivo -> IdentificationInformation
        p = self.pump(5.0)
        if p is None or not p.payload:
            return False
        parsed = parse_control(p.payload)
        if not parsed or parsed[0] != M_START_IDENT:
            self.log.log(f"# primer mensaje inesperado: {parsed and hex(parsed[0])}")
            return False
        self.ack = p.seq
        self.send(Pkt(PT_ACK, seq=self.seq, ack=self.ack), "ACK 1D00")
        ident = control_msg(M_IDENT_INFO, [
            (0x0000, b"GR86 HU\0"),
            (0x0001, b"DENSO CP1\0"),
            (0x0002, b"DENSO\0"),
            (0x0004, b"TG7CMM130-680\0"),
            (0x0005, b"CP1\0"),
            (0x0006, struct.pack(">HHHH", 0x5000, 0x4C00, 0x4E01, 0xAE00)),
            (0x0007, struct.pack(">HHHH", 0x5001, 0x4C01, 0x4E09, 0xAA00)),
            (0x0008, bytes([0x02])),
        ])
        self.send_data(ident, "0x1D01 IdentificationInformation")
        if not self.expect_ack():
            self.log.log("# dispositivo no ACKeo 1D01")
        # IdentificationAccepted
        p = self.pump(5.0)
        if p is None:
            return False
        parsed = parse_control(p.payload) if p.payload else None
        self.ack = p.seq
        self.send(Pkt(PT_ACK, seq=self.seq, ack=self.ack), "ACK")
        if parsed and parsed[0] == M_IDENT_ACCEPTED:
            self.log.log("# IdentificationAccepted recibido — sesion Control viva")
        # auth: RequestAuthCertificate -> cert -> challenge -> response
        p = self.pump(5.0)
        parsed = parse_control(p.payload) if (p and p.payload) else None
        if parsed and parsed[0] == M_REQUEST_CERT:
            self.ack = p.seq
            self.send_data(control_msg(M_AUTH_CERT, [(0x0000, FAKE_CERT)]), "0xAA01 cert")
            self.expect_ack()
            p = self.pump(5.0)
            parsed = parse_control(p.payload) if (p and p.payload) else None
            if parsed and parsed[0] == M_CHALLENGE:
                self.ack = p.seq
                self.send_data(control_msg(M_CHALLENGE_RESP, [(0x0000, os.urandom(32))]), "0xAA03")
                self.expect_ack()
        # tras AuthenticationSucceeded: suscripciones tipicas de una HU
        end = time.time() + 6.0
        seen_auth_ok = False
        while time.time() < end:
            p = self.pump(1.0)
            if p is None:
                continue
            parsed = parse_control(p.payload) if p.payload else None
            mid = parsed[0] if parsed else None
            if p.payload:
                self.ack = p.seq
                self.send(Pkt(PT_ACK, seq=self.seq, ack=self.ack), "ACK")
            if mid == M_AUTH_SUCCEEDED:
                seen_auth_ok = True
                self.send_data(control_msg(0x5000, [(0x0000, struct.pack(">I", 1))]),
                               "0x5000 StartNowPlayingUpdates (HU interesada)")
        self.log.log(f"# FIN — auth_succeeded={seen_auth_ok}")
        return seen_auth_ok


def serve(port, log):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(1)
    log.log(f"# fake_hu escuchando en 127.0.0.1:{port}")
    conn, _ = srv.accept()
    log.log("# dispositivo conectado")
    ok = FakeHu(conn, log).run()
    conn.close()
    srv.close()
    log.log(f"# resultado handshake: {'OK' if ok else 'FALLO'}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8199)
    args = ap.parse_args()
    log = Logger("/tmp/fake_hu_logs" if os.access("/tmp", os.W_OK) else ".")
    return 0 if serve(args.port, log) else 1


if __name__ == "__main__":
    sys.exit(main())
