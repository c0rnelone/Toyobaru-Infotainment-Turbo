#!/usr/bin/env python3
"""iAP2 responder/initiator — lado DISPOSITIVO (rol iPhone) contra la HU Denso CP1 del GR86.

La HU (IpodSvc Denso) enumera nuestro gadget 05AC:12A8 pero NO habla primero:
las sesiones iAP2 las inicia el dispositivo. Este script configura el gadget del
"iPhone real" de 4 configs (PTP / audio+HID / PTP+AMD / AMD+Ethernet, variant 7
de PLAN_COCHE, receta orangecar §1.2 hardware-proven), INICIA el link
layer iAP2 (DETECT/SYN -> SYN|ACK -> ACK), abre la sesión Control y envía
StartIdentification -> IdentificationAccepted -> auth (0xAA00/02/05) -> ráfaga
post-auth (4E09/4E0A/4E0B), LOGUEANDO byte a byte todo lo que la HU responda.

Fuente del formato: usenocturne/iap2-rs (src/packet.rs, src/link.rs,
src/session/control.rs) + sbuysse/orangecar docs/protocol.md (captura real
byte-level contra una HU). Regla: si orangecar e iap2-rs discrepan, gana iap2-rs.

Transporte iAP2: bulk AMD (configs 2/3/4) Y, en la config 2, iAP2-sobre-HID:
SET_REPORT (0x21 0x09) por ep0 -> rxbuf; cada paquete sale framed por el
INT IN 0x83 (tx). Formato de reporte, bits de link y tabla de input reports
copiados de podbox firmware/usbstack/usb_iap2.c (probado contra coches
reales). Camino activo = el que reciba primero trafico del host; en c2 el
default de TX es HID (lo que hacen los iPhone reales).

Flags:
  --carplay-no  (POR DEFECTO) responder la pregunta vendor C0 53 con
                00 00 00 00 (iPhone real en modo iPod; la HU no dispara el
                flujo CarPlay/role-switch que no podemos cumplir)
  --carplay-yes responder C0 53 con 01 00 00 00 (comportamiento antiguo)

Modos:
  (default)  gadget FunctionFS real (root, dtoverlay=dwc2,dr_mode=peripheral)
  --sim HOST:PORT  transporte TCP contra fake_hu.py (prueba sin hardware)

Uso en la Pi:  sudo python3 iap_responder.py --logs logs
"""
import argparse
import errno
import fcntl
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

# ----------------------------------------------------------------------------
# Gadget USB (copiado y adaptado de iap_sniff.py, verificado en vivo 12-dic)
# ----------------------------------------------------------------------------
GADGET_NAME = "iap-sniff"          # mismo nombre: reusa el gadget ya conocido por la HU
BASE = f"/sys/kernel/config/usb_gadget/{GADGET_NAME}"
MANUFACTURER = "Apple Inc."
PRODUCT = "iPhone"
SERIAL = "H04SNIFF0000001"         # falso adrede: NO usar serie real

SYN_TIMEOUT_S = 3.0                # espera de SYN|ACK antes de reintentar SYN
SYN_RETRIES = 10                    # ~30 s de insistencia por ronda
ID_TIMEOUT_S = 8.0                  # presupuesto identificación
RETX_TIMEOUT_S = 1.0                # retransmit de DATA sin ACK
RETX_MAX = 10
READ_TIMEOUT_S = 1.0

CTRL_SESSION = 0x01                # sesión Control (tabla de nuestro SYN)
# B3: ventana de escucha del DETECT/SYN del host tras ENABLE (rol Device).
DEVICE_DETECT_WAIT_S = 12.0       # ~10-15 s; luego UNA tentativa proactiva

# ----------------------------------------------------------------------------
# Gadget "iPhone real": 4 configs (variant 7 de PLAN_COCHE, receta orangecar
# §1.2/§1.4 hardware-proven contra una HU). Arquitectura: configfs con UNA
# instancia FunctionFS POR CONFIG (ffs.c1..c4) — el blob FFS solo puede declarar
# interfaces, no configs completas; f_uac1 (kernel) da las IF 0/1 de audio de
# la config 2. La IF AMD FF/FE/02 (iAP2 bulk, mismos ep fds ep0/bulkOUT/bulkIN)
# vive en las configs 2 (junto a UAC1+HID, como un iPhone REAL — la HU Denso
# elige c2 y su app iPod exige la IF iAP2 DENTRO), 3 y 4; el transporte sigue
# los eventos FFS ENABLE/DISABLE para saber qué config eligió la HU y loguearlo.
# ------------------------------------------------------------------------------
BCD_DEVICE = "0x0226"              # dump LSUSB iPhone 11/12 (target)
FFS_MOUNT_PREFIX = "/dev/ffs-iap"   # instancias en f"{FFS_MOUNT_PREFIX}-cN"
FFS_DESC_MAGIC = 3                  # FunctionFS v2
FFS_STR_MAGIC = 2
FFS_FLAGS = 0xC3                    # HAS_FS|HAS_HS|ALL_CTRL_RECIP|CONFIG0_SETUP
IAP_CFGS = (2, 3, 4)                # configs que llevan la IF AMD FF/FE/02
# Fallback de ficheros ep si el ioctl de descubrimiento falla: índices según
# el layout del blob FFS de cada config (c2: HID int + AMD bulk -> ep2/ep3;
# c3/c4: 3 eps PTP + AMD -> ep4/ep5).
FALLBACK_AMD_EP = {2: (2, 3), 3: (4, 5), 4: (4, 5)}
# FUNCTIONFS_ENDPOINT_DESC = _IOR('g', 130, struct usb_endpoint_descriptor):
# copia 9 B (bLength bDescType bEndpointAddress bmAttributes wMaxPacketSize(2)
# bInterval bRefresh bSynchAddress); nos importan bEndpointAddress (offset 2,
# bit 0x80 = IN) y bmAttributes (offset 3, bits 0-1: 2 = bulk).
FFS_IOC_ENDPOINT_DESC = 0x80096782
CONFIG_LABELS = {1: "PTP", 2: "iPod USB Interface",
                 3: "PTP + Apple Mobile Device",
                 4: "PTP + Apple Mobile Device + Apple USB Ethernet"}

# Descriptor de reporte HID de un iPhone real (usado por la config 2).
# Copiado byte a byte de orangecar carplay/src/usb/ffs.rs (HID_REPORT), que a su
# vez lo leyó de un adaptador comercial en modo iPhone (05ac:12a8): 12 reports
# Input ids 0x01..0x0c (5..767 B) y 9 Output ids 0x0d..0x15 (5..255 B), page
# vendor 0xFF00 — el transporte iAP2-sobre-HID del modo iPod.
HID_REPORT = bytes.fromhex(
    "0600ff0901a10175082680001500"
    "0901850195058202010901850295"
    "0982020109018503950d82020109"
    "0185049511820201090185059519"
    "8202010901850695318202010901"
    "8507955f8202010901850895c182"
    "0201090185099601018202010901"
    "850a9681018202010901850b9601"
    "028202010901850c96ff02820201"
    "0901850d95059202010901850e95"
    "099202010901850f950d92020109"
    "0185109511920201090185119519"
    "9202010901851295319202010901"
    "8513955f9202010901851495c192"
    "02010901851595ff920201c0"
)
if len(HID_REPORT) != 208:
    raise ValueError(f"HID_REPORT corrupto: {len(HID_REPORT)} B (deben ser 208)")


# ----------------------------------------------------------------------------
# iAP2-sobre-HID (config 2) — formato de reportes copiado de podbox
# firmware/usbstack/usb_iap2.c + iap/libiap/spec/hid.h (struct IAPHIDReport,
# bits de link control y tabla in_hs; firmware probado contra Mazda CX-5,
# Lexus RX y Golf VII reales). Cada reporte —por el INT IN (device->host) o
# por el data stage de un SET_REPORT class (0x21/0x09) (host->device)— lleva:
#   [report_id][link_control][datos hasta la longitud declarada, relleno 00]
# link_control: bit0 Continue (continua paquete anterior), bit1 MoreToFollow.
# ----------------------------------------------------------------------------
HID_LINK_CONT = 0x01
HID_LINK_MORE = 0x02

# Input reports (device->host) como la tabla in_hs de podbox usb_iap2.c:
# (report_id, bytes desde report_id inclusive el link_control). Coinciden con
# los 7 primeros Input reports del HID_REPORT de arriba (5,9,13,17,25,49,95 B).
HID_IN_SIZES_HS = ((0x01, 0x05), (0x02, 0x09), (0x03, 0x0D), (0x04, 0x11),
                   (0x05, 0x19), (0x06, 0x31), (0x07, 0x5F))

# Respuestas a la pregunta vendor C0 53 ("tienes CarPlay?"):
# podbox observed: un iPhone REAL contesta cuatro ceros ante un coche en modo
# iPod; orangecar usa 01 00 00 00 para forzar el flujo CarPlay del host.
CARPLAY_CAP_NO = b"\x00\x00\x00\x00"   # modo iPod limpio (P3, POR DEFECTO)
CARPLAY_CAP_YES = b"\x01\x00\x00\x00"  # publicita CarPlay (comportamiento previo)


def hid_tx_frames(packet: bytes, table=HID_IN_SIZES_HS):
    """Trocea un paquete de link en reportes HID, replicando send_next() de
    podbox usb_iap2.c: el reporte mas pequeno que lo contiene (size >= n+1
    por el byte de link_control); si ninguno cabe, partes por el mas grande.
    link_control: Continue a partir del 2do reporte, MoreToFollow en todos
    menos el ultimo. Relleno con ceros hasta la longitud declarada."""
    frames, off = [], 0
    while off < len(packet):
        rem = len(packet) - off
        rid, size = next((r for r in table if r[1] >= rem + 1), table[-1])
        take = min(size - 1, rem)
        ctl = (HID_LINK_CONT if off else 0) | \
              (HID_LINK_MORE if off + take < len(packet) else 0)
        frames.append(bytes([rid, ctl]) + packet[off:off + take] +
                      b"\x00" * (size - 1 - take))
        off += take
    return frames


class HidRxAsm:
    """Reensambla los data stages de SET_REPORT en paquetes de link. Podbox
    (usb_iap2_report) los lee como [report_id][link_control][datos]. Hay
    hosts que omiten el report_id del stage (ya va en wValue); al inicio de
    paquete (bit Continue limpio) el strip se fija por donde aparece FF 5A
    o FF 55 (B4: el DETECT FF 55 02 00 EE 10 no debe amputarse) y se
    conserva para los reportes de continuacion."""

    def __init__(self):
        self.strip = 2
        self.more = False   # el reporte anterior declaro MoreToFollow

    def feed(self, report: bytes) -> bytes:
        if len(report) < 2:
            return b""
        # cosmético 2: el bit Continue manda ANTES de buscar sync, pero SOLO
        # si el reporte ANTERIOR declaro MoreToFollow (si no, el byte de sync
        # 0xFF (que tiene el bit 0x01) dispararia un falso CONT).
        if self.more and self.strip in (1, 2) and \
                (report[self.strip - 1] & HID_LINK_CONT):
            out = report[self.strip:]
            self.more = bool(report[self.strip - 1] & HID_LINK_MORE)
            return out
        if report[2:4] in (b"\xff\x5a", b"\xff\x55"):
            self.strip = 2              # layout podbox: [id][ctl][FF 5A/55 ...]
            out = report[2:]
        elif report[:2] in (b"\xff\x5a", b"\xff\x55"):
            self.strip = 0              # paquete crudo sin prefijos (pegajoso)
            out = report
        elif report[1:3] in (b"\xff\x5a", b"\xff\x55") and report[0] <= 0x03:
            self.strip = 1              # [id][FF 5A/55 ...] o [ctl][FF 5A/55 ...]
            out = report[1:]
        elif self.strip in (1, 2):
            # sin sync visible: el bit Continue va tras el report_id (o en el
            # byte 0 si el host no manda report_id); sin CONT = inicio nuevo
            if not (report[self.strip - 1] & HID_LINK_CONT):
                self.strip = 2          # inicio sin sync: default podbox
            out = report[self.strip:]
        else:
            out = report[self.strip:]
        lc = report[self.strip - 1] if len(report) > self.strip - 1 else 0
        self.more = bool(lc & HID_LINK_MORE)
        return out


def ep0_in_reply(bm, req, wv, wi, wl, carplay_cap=CARPLAY_CAP_NO):
    """Tabla PURA de respuestas a setups IN por ep0 (receta orangecar §1.5 +
    GET_REPORT->ceros de podbox). Devuelve (bytes|None, nota); None = stall."""
    if bm == 0x81 and req == 0x06 and (wv >> 8) == 0x22:
        return HID_REPORT[:wl], "descriptor HID report (208 B)"
    if bm == 0xA1 and req == 0x01:
        return b"\x00" * min(wl, 4096), "HID GET_REPORT -> ceros"
    if bm == 0xC0 and req == 0x53:
        return carplay_cap[:wl], f"CarPlay capability -> {carplay_cap[:wl].hex()}"
    if bm == 0xC0 and req == 0x45:
        return b"\x01"[:wl], "usbmuxd GET_MODE -> 01"
    return None, "IN desconocido -> stall"


# ----------------------------------------------------------------------------
# Framing iAP2 (link layer) — semántica exacta de iap2-rs/src/packet.rs
# ----------------------------------------------------------------------------
SYNC = b"\xff\x5a"
HDR_LEN = 9
# C2: RST es el bit 4 (0x10) — PT_RST=0xA0 venia del bug heredado de iap2-rs.
# EAK llega como ACK|EAK = 0x60; comparar por el bit 0x20 (EAK_BIT).
PT_SYN, PT_SYNACK, PT_ACK, PT_RST = 0x80, 0xC0, 0x40, 0x10
PT_EAK, EAK_BIT = 0x60, 0x20
PT_SUSPEND, PT_SUSPACK, PT_DETECT = 0xE0, 0xF0, 0xEE
# R8: longitud maxima admisible de trama (maxRecvLen negociado 0x1000 + holgura)
MAX_FRAME = HDR_LEN + 0x1000 + 1
# DETECT iAP2 = FF 55 02 00 EE 10 (mismo formato que el probe iAP1), ground
# truth en las tres referencias: podbox probe[], orangecar IAP2_DETECT e
# iap2-rs iap1_check. El "detect" FF 5A anterior era basura: NO existe.
IAP1_PROBE = bytes([0xFF, 0x55, 0x02, 0x00, 0xEE, 0x10])   # alias historico
DETECT_PKT = bytes([0xFF, 0x55, 0x02, 0x00, 0xEE, 0x10])


def cksum8(data: bytes) -> int:
    """Checksum de 8 bits en complemento a dos: sum(cubierto)+ck == 0 (mod 256)."""
    return (-sum(data)) & 0xFF


class LinkResetError(Exception):
    """RST del peer: reset de SOLO el link layer (NO rearma el gadget USB)."""


class Pkt:
    """Paquete de link layer iAP2 (FF 5A ...)."""

    def __init__(self, ctrl=0, seq=0, ack=0, session=0, payload=b""):
        self.ctrl, self.seq, self.ack = ctrl, seq, ack
        self.session, self.payload = session, payload

    @property
    def ptype(self) -> int:
        # B1: 0xEE (DETECT) NO debe enmascararse con 0xF0 (daria 0xE0=SLP);
        # iap2-rs packet.rs comprueba value == 0xEE antes de & 0xF0.
        if self.ctrl == PT_DETECT:
            return PT_DETECT
        return self.ctrl & 0xF0

    def encode(self) -> bytes:
        if self.ctrl == PT_DETECT:
            return bytes([0xFF, 0x5A, 0x00, 0x06, 0xEE, self.seq])
        has_pl = bool(self.payload)
        total = HDR_LEN + len(self.payload) + (1 if has_pl else 0)
        hdr = bytes([0xFF, 0x5A]) + struct.pack(">HBBBB", total, self.ctrl,
                                                self.seq, self.ack, self.session)
        hdr += bytes([cksum8(hdr)])
        out = hdr + self.payload
        if has_pl:
            out += bytes([cksum8(self.payload)])
        return out

    @staticmethod
    def decode(buf: bytes):
        """Devuelve (Pkt, consumed) o lanza ValueError. Buf empieza en FF 5A.
        R8: valida total y checksum de cabecera ANTES de esperar mas bytes
        (podbox usb_iap2.c L656-672: un FF 5A FF FF en basura no debe dejar
        al parser esperando 65535 B)."""
        if len(buf) < 6 or buf[:2] != SYNC:
            raise ValueError("sync invalido")
        total = struct.unpack(">H", buf[2:4])[0]
        if total < 6 or total > MAX_FRAME:
            raise ValueError(f"total {total} fuera de rango")
        ctrl = buf[4]
        if ctrl == PT_DETECT and total == 6:
            return Pkt(PT_DETECT, seq=buf[5]), 6
        if total < HDR_LEN:
            raise ValueError(f"total {total} < header")
        if len(buf) >= 9 and (sum(buf[:9]) & 0xFF) != 0:
            raise ValueError(f"header cksum malo: {sum(buf[:9]) & 0xFF:#x}")
        if len(buf) < total:
            raise ValueError(f"incompleto: quiere {total}, hay {len(buf)}")
        pl_end = total - 1 if total > HDR_LEN else HDR_LEN
        payload = buf[HDR_LEN:pl_end]
        if payload and (sum(buf[HDR_LEN:total]) & 0xFF) != 0:
            raise ValueError(f"payload cksum malo: {sum(buf[HDR_LEN:total]) & 0xFF:#x}")
        return Pkt(ctrl, buf[5], buf[6], buf[7], payload), total

    def __repr__(self):
        n = {PT_SYN: "SYN", PT_SYNACK: "SYN|ACK", PT_ACK: "ACK", PT_EAK: "EAK",
             PT_RST: "RST", PT_DETECT: "DETECT", PT_SUSPEND: "SLP",
             PT_SUSPACK: "SLPACK", 0x00: "DATA"}.get(self.ptype, hex(self.ctrl))
        s = f"[{n} ctrl={self.ctrl:02x} seq={self.seq:02x} ack={self.ack:02x} sess={self.session:02x}"
        if self.payload:
            s += f" pl={len(self.payload)}B"
        return s + "]"


def build_syn_payload(ctrl_session=CTRL_SESSION, ft_session=0x02) -> bytes:
    """Tabla de link params estilo iap2-rs (spec: maxCumAcks <= maxOutstanding):
    ver=1, maxOutstanding=5, maxRecvLen=0x1000, retransmitTimeout=1500 ms,
    cumAckTimeout=73 ms, maxRetx=30, maxCumAcks=3, sesiones:
      (ctrl_session, tipo 0 Control, v2) y (ft_session, tipo 1 FileTransfer, v1).
    """
    p = bytes([0x01, 0x05]) + struct.pack(">H", 0x1000) + struct.pack(">HH", 1500, 73)
    p += bytes([30, 3])
    p += bytes([ctrl_session, 0x00, 0x02, ft_session, 0x01, 0x01])
    return p


def counter_propose(syn_payload: bytes) -> bytes:
    """C4: SYN|ACK espejo del SYN del peer (orangecar link.rs L1414-1428):
    copia timings y tabla de sesiones del peer (incluidas EAP, tipo 2) y solo
    ajusta lo NUESTRO: maxOutstanding -> 0x7F y maxRecvLen -> 0xFFFF."""
    p = bytearray(syn_payload)
    if len(p) < 10:
        return bytes(p)      # demasiado corto: eco tal cual antes que corromper
    p[1] = 0x7F             # our max outstanding
    p[2:4] = b"\xff\xff"    # our max recv length
    return bytes(p)


def negotiated_retx_ms(syn_payload: bytes, default_ms: int) -> int:
    """R3: adoptar el retransmitTimeout que propone el peer en su SYN
    (bytes 4..5), como orangecar negotiated_retransmit_ms."""
    if len(syn_payload) < 6:
        return default_ms
    proposed = struct.unpack(">H", syn_payload[4:6])[0]
    if proposed == 0:
        return default_ms
    return max(20, min(proposed, 65535))


# ----------------------------------------------------------------------------
# Mensajes de sesión Control (40 40 LL LL MM MM params)
#    param: LL LL (len incl. estos 4) II II data
# ----------------------------------------------------------------------------
def control_msg(msg_id: int, params=None) -> bytes:
    """params: lista de (param_id, data)."""
    body = struct.pack(">H", msg_id)
    for pid, data in (params or []):
        body += struct.pack(">HH", 4 + len(data), pid) + data
    return b"\x40\x40" + struct.pack(">H", 4 + len(body)) + body


def parse_control(payload: bytes):
    """Devuelve (msg_id, [(param_id, data)...]) o None si no encaja."""
    if len(payload) < 6 or payload[:2] != b"\x40\x40":
        return None
    total = struct.unpack(">H", payload[2:4])[0]
    if total < 6 or total > len(payload):
        return None
    msg_id = struct.unpack(">H", payload[4:6])[0]
    params, off = [], 6
    while off + 4 <= total:
        plen = struct.unpack(">H", payload[off:off + 2])[0]
        if plen < 4 or off + plen > total:
            break
        pid = struct.unpack(">H", payload[off + 2:off + 4])[0]
        params.append((pid, payload[off + 4:off + plen]))
        off += plen
    return msg_id, params


def sparam(text: str) -> bytes:
    """String iAP2: UTF-8 con NUL terminador."""
    return text.encode() + b"\x00"


# IDs de mensajes relevantes
M_START_IDENT = 0x1D00
M_IDENT_INFO = 0x1D01
M_IDENT_ACCEPTED = 0x1D02
M_REQUEST_CERT = 0xAA00
M_AUTH_CERT = 0xAA01
M_CHALLENGE = 0xAA02
M_CHALLENGE_RESP = 0xAA03
M_AUTH_SUCCEEDED = 0xAA05
M_DEV_INFO_UPDATE = 0x4E09
M_DEV_LANG_UPDATE = 0x4E0A
M_DEV_TIME_UPDATE = 0x4E0B

MSG_NAMES = {M_START_IDENT: "StartIdentification", M_IDENT_INFO: "IdentificationInformation",
             M_IDENT_ACCEPTED: "IdentificationAccepted", M_REQUEST_CERT: "RequestAuthCertificate",
             M_AUTH_CERT: "AuthenticationCertificate", M_CHALLENGE: "RequestChallengeResponse",
             M_CHALLENGE_RESP: "AuthenticationResponse", M_AUTH_SUCCEEDED: "AuthenticationSucceeded",
             M_DEV_INFO_UPDATE: "DeviceInformationUpdate", M_DEV_LANG_UPDATE: "DeviceLanguageUpdate",
             M_DEV_TIME_UPDATE: "DeviceTimeUpdate",
             0x4C00: "StartMediaLibraryInformation", 0x4C01: "MediaLibraryInformation",
             0x4C03: "StartMediaLibraryUpdates", 0x4C04: "MediaLibraryUpdate",
             0x4E03: "StartBluetoothConnectionUpdates", 0x4E04: "BluetoothConnectionUpdate",
             0x4E0C: "DeviceUUIDUpdate", 0x4300: "CarPlayAvailability",
             0xAE00: "StartPowerUpdates", 0xAE01: "PowerUpdate",
             0x5000: "StartNowPlayingUpdates", 0x5001: "NowPlayingUpdate",
             0xDA00: "StartUSBDeviceModeAudio", 0xDA01: "USBDeviceModeAudioInformation",
             0x4154: "StartCallStateUpdates", 0x4155: "CallStateUpdate",
             0x4170: "StartListUpdates", 0x4171: "ListUpdate",
             # eap_analisis §2.2: nombres del catálogo Apple (carplayd spec.rs)
             0x6800: "StartHID", 0x6801: "DeviceHIDReport",
             0x6802: "AccessoryHIDReport", 0x6803: "StopHID",
             0xAE03: "PowerSourceUpdate", 0xDA02: "StopUSBDeviceModeAudio",
             0xEA00: "StartExternalAccessoryProtocolSession",
             0xEA01: "StopExternalAccessoryProtocolSession",
             0xEA02: "RequestAppLaunch",
             0xEA03: "StatusExternalAccessoryProtocolSession"}


# opcion (b): pista generica de la biblioteca minima anti-aparque
FAKE_TRACK_PID = 0x0000000000000001
FAKE_TRACK_TITLE = "Track 1"
FAKE_TRACK_DURATION_MS = 240000


# ----------------------------------------------------------------------------
# C5: reensamblador de Control multi-paquete (orangecar control.rs L131-187).
# Un mensaje Control (40 40 LL LL ...) puede partirse en varios paquetes de
# link (p.ej. un certificado 0xAA01 de ~908 B): se acumula el payload por
# sesion Control y solo se parsea cuando 'total' esta completo. Un paquete
# de link puede ademas traer VARIOS mensajes Control pegados.
# ----------------------------------------------------------------------------
class ControlAssembler:
    def __init__(self):
        self.buf = b""

    def push(self, payload):
        if payload:
            self.buf += payload

    def next_message(self):
        """Devuelve (msg_id, params) del siguiente mensaje completo o None.
        Si el buffer no empieza en 40 40 o declara una longitud imposible,
        se descarta (resync), como el Err() de orangecar."""
        if len(self.buf) < 6:
            return None
        if self.buf[:2] != b"\x40\x40":
            self.buf = b""
            return None
        total = struct.unpack(">H", self.buf[2:4])[0]
        if total < 6 or total > MAX_FRAME:
            self.buf = b""
            return None
        if len(self.buf) < total:
            return None        # incompleto: esperar otro paquete de link
        msg = parse_control(self.buf[:total])
        self.buf = self.buf[total:]
        return msg

    def drain(self):
        """Extrae TODOS los mensajes completos del buffer."""
        out = []
        while True:
            m = self.next_message()
            if m is None:
                return out
            out.append(m)


def inner_tlv(pid, data):
    """CSM TLV interno: [u16 len BE][u16 id BE][value], len = 4 + value."""
    return struct.pack(">HH", 4 + len(data), pid) + data


def subscription_replies(msg_id, params=None):
    """C6: respuestas a las suscripciones post-auth de la HU (formatos de
    orangecar control.rs subscription_replies + podbox). Devuelve una lista
    de (msg_id, params) a enviar; vacia = solo ACK.

    eap_analisis §2.1: recibe los params del mensaje entrante para:
      - 0x4E03: ecoar el u16 REAL del param 0x0000
        (BluetoothTransportComponentIdentifier; podbox usb_iap2_control.c
        L2026-2029), no un 1 hardcodeado.
      - 0x5000: CsmString vacios llevan 1 byte NUL (b"\\x00"), no b""
        (orangecar control.rs L852-860).
      - 0xAE00: contestar los atributos que pidió la HU (0,1,4,5,6; podbox
        usb_iap2_control.c L659-687).
    """
    params = params or []
    u32 = lambda v: struct.pack(">I", v)
    u16 = lambda v: struct.pack(">H", v)

    # ---- opcion (b): biblioteca minima anti-aparque --------------------
    # La HU aparca el iPod si la biblioteca esta vacia y/o NowPlaying no
    # dice "Playing". Una pista generica basta (podbox usb_iap2_control.c:
    # "without the database the library is the playing track alone ...
    # An iPhone's own library always holds tracks, and this car reads
    # nothing more after an empty one").
    def media_item_group():
        # catplay CSM MediaItem: 0=u64 persistent_id, 1=title CsmString,
        # 2=media_type (0=MediaTypeMusic), 4=duration u32 ms
        return (inner_tlv(0x0000, struct.pack(">Q", FAKE_TRACK_PID)) +
                inner_tlv(0x0001, sparam(FAKE_TRACK_TITLE)) +
                inner_tlv(0x0002, b"\x00") +
                inner_tlv(0x0004, u32(FAKE_TRACK_DURATION_MS)))

    if msg_id == 0x5000:   # StartNowPlayingUpdates -> NowPlayingUpdate
        # catplay CSM NowPlayingUpdate: 0x0000=grupo MediaItemAttributes,
        # 0x0001=grupo PlaybackAttributes (anidados, NO params top-level).
        # PlaybackAttributes: 0=status (Playing=1, catplay PlaybackStatus),
        # 1=elapsed ms, 2=queue index, 3=queue count, 7=app name, 0x10=bundle.
        playback = (inner_tlv(0x0000, b"\x01") +          # status = Playing
                    inner_tlv(0x0001, u32(0)) +             # elapsed ms
                    inner_tlv(0x0002, u32(0)) +             # queue index
                    inner_tlv(0x0003, u32(1)) +             # queue count = 1
                    # CsmString vacios = 1 byte NUL (orangecar control.rs
                    # L852-860): app/bundle vacios como el iPhone de ref.
                    inner_tlv(0x0007, b"\x00") +
                    inner_tlv(0x0010, b"\x00"))
        return [(0x5001, [(0x0000, media_item_group()),
                          (0x0001, playback)])]
    if msg_id == 0xAE00:   # StartPowerUpdates -> PowerUpdate con los
        # atributos solicitados por la HU (sesion13: 0,1,4,5,6)
        want = {p for p, _ in params}
        out = []
        if 0x0000 not in want or not params:
            # sin lista de atributos: contestar el par minimo (max current +
            # will_charge)
            return [(0xAE01, [(0x0000, u16(1000)), (0x0001, b"\x01")])]
        if 0 in want:
            out.append((0x0000, u16(1000)))   # max current drawn mA (1000=1500 para 1.5A)
        if 1 in want:
            out.append((0x0001, b"\x01"))     # will_charge = true
        if 4 in want:
            out.append((0x0004, b"\x01"))     # power source: 1 = external
        if 5 in want:
            out.append((0x0005, b"\x02"))     # battery: 2 = fully charged
        if 6 in want:
            out.append((0x0006, u16(100)))     # battery level %
        return [(0xAE01, out)]
    if msg_id == 0x4C00:   # StartMediaLibraryInformation -> 4C01
        grp = (inner_tlv(0x0000, b"iPhone\x00") +          # nombre
               inner_tlv(0x0001, b"1\x00") +               # id "1"
               inner_tlv(0x0002, b"\x00"))                 # tipo LocalDevice
        return [(0x4C01, [(0x0000, grp)])]
    if msg_id == 0x4C03:   # StartMediaLibraryUpdates -> 4C04
        # opcion (b): NO libreria vacia — 1 pista generica para que la HU no
        # aparque el iPod. catplay CSM MediaLibraryUpdate: 0x0000=uid (eco de
        # la nuestra "1"), 0x0001=revision (nueva => update completo),
        # 0x0002=grupos MediaItem (zero_or_more), 0x0006=reset flag (one,
        # requerido), 0x0007=progress 0-100 (podbox: "the last carries the
        # revision and 7, the progress, 100").
        return [(0x4C04, [(0x0000, b"1\x00"),
                          (0x0001, b"2\x00"),
                          (0x0002, media_item_group()),
                          (0x0006, b"\x01"),
                          (0x0007, b"\x64")])]
    if msg_id == 0x4E03:   # StartBluetoothConnectionUpdates -> 4E04
        # ecoar el u16 REAL del param 0x0000 recibido (esta HU manda 0x0000)
        comp = next((d for p, d in params if p == 0x0000), None)
        if comp is None:
            comp = u16(1)          # fallback: valor historico
        elif len(comp) == 1:
            comp = u16(comp[0])    # u8 suelto -> normalizar a u16
        return [(0x4E04, [(0x0000, comp), (0x0001, b"")])]  # vacia = ningun perfil
    if msg_id == 0x4154:   # StartCallStateUpdates -> CallStateUpdate
        return [(0x4155, [(0x0002, b"\x00")])]
    if msg_id == 0x4170:   # StartListUpdates -> ListUpdate
        return [(0x4171, [(0x0000, b"\x01"), (0x0002, u16(0))])]
    if msg_id == 0xDA00:   # StartUSBDeviceModeAudio -> DA01 (podbox L570-589)
        return [(0xDA01, [(0x0000, bytes([7])),      # indice de rates[]: 44100
                          (0x0001, u32(0)), (0x0002, u32(0))])]
    if msg_id in (0x6800, 0x6801, 0x6802, 0x6803):
        # eap_analisis §2.3: los mensajes HID son Source::Accessory (HU->Device);
        # la respuesta correcta es SOLO el ACK de capa link.
        return []
    if msg_id == 0x4E0C:   # DeviceUUIDUpdate: aceptar (solo ACK)
        return []
    if msg_id == 0x4300:   # CarPlayAvailability: nunca disponible
        return [(0x4300, [(0x0000, inner_tlv(0x0000, b"\x00")),
                          (0x0001, inner_tlv(0x0000, b"\x00"))])]
    return []


# ----------------------------------------------------------------------------
# Transportes
# ----------------------------------------------------------------------------
class Transport:
    def read(self, timeout): raise NotImplementedError
    def write(self, data): raise NotImplementedError
    def close(self): pass


class FfsTransport(Transport):
    """FunctionFS multi-instancia del gadget 4-configs.

    Un ep0 por config (los 4 deben quedarse abiertos: cerrar uno desliga el
    gadget). El par bulk de la IF AMD (FF/FE/02) existe en las configs 2, 3 y
    4, localizado por descubrimiento dinámico (FUNCTIONFS_ENDPOINT_DESC) al
    montar; se escribe en la instancia que la HU haya ENABLE-do (eventos FFS
    ENABLE/DISABLE llegan por ep0, receta orangecar §1.4) con fallback al
    resto. Si la HU elige la config 1 (PTP, sin IF FFS iAP2), se loguea.
    """

    FF_EVT = {0: "BIND", 1: "UNBIND", 2: "ENABLE", 3: "DISABLE",
              4: "SETUP", 5: "SUSPEND", 6: "RESUME"}

    def __init__(self, insts, log, carplay_cap=CARPLAY_CAP_NO):
        self.log = log
        self.insts = insts            # {cfg: {ep0, epo, epi, epi_hid, label, enabled}}
        self.active = None            # cfg con la IF AMD activa (2, 3 o 4)
        self.fd2 = {}                  # fd -> ("ep0", cfg) — SOLO ep0 (B2)
        self.carplay_cap = carplay_cap
        self.hid_asm = HidRxAsm()      # SET_REPORT (ep0) -> bytes de link
        self.tx_path = None            # None = cadena bulk; ("hid", cfg) = INT IN
        self.tx_decided = False        # el host ya eligio camino con trafico
        self.rxstash = []              # payloads iAP2 en espera (B4)
        self.bulk_q = []               # [(cfg, bytes)] del hilo lector bulk (B2b)
        self._bulk_lock = threading.Lock()
        # opcion (b): escucha ETERNA — el SUSPEND del bus (HU aparca el iPod)
        # NUNCA cierra la ronda; solo ENODEV real (VBUS fuera) la cierra.
        self.vbus_gone = False
        for cfg, d in insts.items():
            d["enabled"] = False
            self.fd2[d["ep0"]] = ("ep0", cfg)
            # B2: los ficheros ep de FunctionFS NO implementan .poll(): meter
            # epo en el select() hace que select lo de siempre-ready
            # (DEFAULT_POLLMASK) -> busy-spin y congelacion de ep0. El bulk OUT
            # se drena por lectura no bloqueante solo cuando enabled.

    def _ep0_fds(self):
        return list(self.fd2)

    def read(self, timeout):
        """Devuelve ("bulk"|"hid", bytes) o (None, None); los setups/eventos de
        ep0 se atienden aqui dentro (tabla de respuestas estilo orangecar
        §1.5). Un SET_REPORT con trafico iAP2 sale como ("hid", payload)
        para que el Link lo meta en el mismo rxbuf que el bulk."""
        if self.rxstash:
            return self.rxstash.pop(0)
        return self._read_once(timeout)

    def _start_bulk_reader(self, cfg):
        """B2b: hilo lector DEDICADO por bulk OUT. Los ep files de FunctionFS
        no implementan poll (select los reporta siempre-ready) y su read
        SINCRONO encola una URB y BLOQUEA en wait_for_completion aunque el fd
        lleve O_NONBLOCK — leerlos desde el hilo de ep0 congela el gadget
        entero (bug de banco 13-dic: ep0 wedge, -110 en todo el bus)."""
        d = self.insts.get(cfg)
        if not d or d.get("epo") is None:
            return
        th = d.get("reader")
        if th is not None and th.is_alive():
            return

        def reader(cfg=cfg, fd=d["epo"]):
            try:
                while True:
                    data = os.read(fd, 4096)
                    if not data:
                        return
                    with self._bulk_lock:
                        self.bulk_q.append((cfg, data))
            except OSError:
                return

        d["reader"] = threading.Thread(target=reader, daemon=True)
        d["reader"].start()

    def _read_once(self, timeout):
        end = time.time() + timeout
        while True:
            # bulk OUT: cola alimentada por hilos lectores dedicados (B2b);
            # NUNCA os.read directo aqui (congela ep0 — ver _start_bulk_reader)
            with self._bulk_lock:
                item = self.bulk_q.pop(0) if self.bulk_q else None
            if item is not None:
                cfg, data = item
                if not self.tx_decided:
                    self.tx_path, self.tx_decided = None, True
                    self.log.log(f"# trafico del host por bulk c{cfg} -> TX por bulk")
                return "bulk", data
            # ep0: eventos FFS y setups (lecturas de exactamente 12 B)
            ready, _, _ = select.select(self._ep0_fds(), [], [], 0.05)
            for fd in ready:
                try:
                    ev = os.read(fd, 12)      # cosmético 4: 12 B exactos
                except OSError as e:
                    if e.errno == errno.ENODEV:
                        # opcion (b): ENODEV = VBUS de verdad fuera / fd
                        # cerrado — la UNICA salida legitima de la ronda.
                        self.vbus_gone = True
                        raise ConnectionError(
                            "VBUS fuera / HU desconecto (ENODEV)") from e
                    # ESHUTDOWN/ECONNRESET/...: la HU suspendio el bus
                    # (SUSPEND) o deshabilito la config (aparque del iPod) —
                    # NO es VBUS fuera: loguearlo y seguir atendiendo ep0.
                    self.log.log(f"# ep0 read c{self.fd2[fd][1]} fallo "
                                 f"errno={e.errno} (SUSPEND/DISABLE del bus, "
                                 f"no fatal): {e} — sigo en escucha")
                    continue
                res = self._on_ep0(self.fd2[fd][1], ev)
                if res:
                    self.rxstash.append(res)
            if self.rxstash:
                return self.rxstash.pop(0)
            if time.time() >= end:
                return None, None

    # -- ep0: eventos + setups ------------------------------------------------
    def _on_ep0(self, cfg, data):
        if not data or len(data) < 12:
            if data:
                self.log.log(f"# FFS c{cfg}: read ep0 con {len(data)} B "
                             "sueltos (no evento 12 B) — ignorados")
            return
        ev = data[:12]
        t = int.from_bytes(ev[8:12], "little")
        if t == 4:      # FUNCTIONFS_SETUP: setup en los bytes 0..7
            return self._handle_setup(cfg, ev[:8])
        if t == 2:      # ENABLE: la HU acabo de seleccionar ESTA config
            self._on_enable(cfg)
        elif t == 3:    # DISABLE
            self._on_disable(cfg)
        elif t == 5:    # SUSPEND: la HU suspende el bus (aparca el iPod)
            # opcion (b): NUNCA cerrar por esto — log y seguir atendiendo ep0.
            self.log.log(f"# FFS c{cfg} ({self.insts[cfg]['label']}): "
                         "SUSPEND del bus USB — escucha ETERNA, sigo "
                         "atendiendo ep0")
        elif t == 6:    # RESUME: reactivar el lector bulk (murio con el
            # ESHUTDOWN del SUSPEND) para no perder RX tras despertar el bus
            self.log.log(f"# FFS c{cfg} ({self.insts[cfg]['label']}): "
                         "RESUME del bus — lector bulk reactivado")
            self._start_bulk_reader(cfg)
        else:
            self.log.log(f"# FFS c{cfg} ({self.insts[cfg]['label']}): "
                         f"evento {self.FF_EVT.get(t, hex(t))}")
        return

    def _on_enable(self, cfg):
        d = self.insts[cfg]
        d["enabled"] = True
        self.tx_decided = False
        # B2b: el lector del bulk OUT en su propio hilo (nunca en el de ep0)
        self._start_bulk_reader(cfg)
        if cfg in IAP_CFGS:
            self.active = cfg
            self.log.log(f"# HU selecciono config {cfg} '{d['label']}' -> "
                         "IF iAP2 (AMD FF/FE/02) ACTIVA")
        if cfg == 2:
            # opcion (b): alimentar silencio a la tarjeta UAC1 del f_uac1
            # (la HU la abre como hw:N,0) tras el primer ENABLE de c2 —
            # tolerant: sin tarjeta/aplay solo loguea el aviso.
            start_uac1_silence(self.log)
        if cfg == 2 and d.get("epi_hid") is not None:
            # P1: en la config 2 el default de TX es HID (INT IN 0x83) — el
            # camino de los iPhone reales y de podbox; el bulk queda en
            # escucha y manda si el host habla bulk primero (camino activo).
            self.tx_path = ("hid", cfg)
            self.log.log("# TX iAP2 por HID por defecto (INT IN 0x83); "
                         "bulk AMD en escucha")
        else:
            self.tx_path = None
            if cfg not in IAP_CFGS:
                self.log.log(f"# HU selecciono config {cfg} '{d['label']}' SIN "
                             "interface FFS iAP2 ni HID iAP2 — iAP2 no "
                             "disponible en esta config")

    def _on_disable(self, cfg):
        self.insts[cfg]["enabled"] = False
        if self.tx_path and self.tx_path[1] == cfg:
            self.tx_path, self.tx_decided = None, False
        if cfg in IAP_CFGS:
            other = [c for c in IAP_CFGS
                     if self.insts.get(c, {}).get("enabled")]
            if self.active == cfg:
                self.active = other[0] if other else None
                if self.active:
                    self.log.log(f"# HU desactivo config {cfg}: la IF iAP2 FFS "
                                 f"queda en config {self.active}")
                else:
                    self.log.log(f"# HU desactivo config {cfg}: NINGUNA config "
                                 "con IF iAP2 FFS seleccionada")

    def _handle_setup(self, cfg, s):
        """Tabla de respuestas de orangecar §1.5 (ground truth contra HU).
        Devuelve ("hid", payload) cuando un SET_REPORT trajo un paquete de
        link (iAP2-sobre-HID) que debe ir al rxbuf del Link; None si era
        solo control."""
        bm, req = s[0], s[1]
        wv, wi, wl = struct.unpack("<HHH", s[2:8])
        self.log.hex("EP0<", s, f"c{cfg} setup bm={bm:02x} req={req:02x} "
                     f"wv={wv:04x} wi={wi:04x} wl={wl}")
        if bm & 0x80:  # IN: responder datos
            reply, note = ep0_in_reply(bm, req, wv, wi, wl, self.carplay_cap)
            if reply is not None:
                self._ep0_write(cfg, reply)
                self.log.log(f"# EP0> {note}")
            else:
                # IN desconocido: stall con un read(0) (receta orangecar)
                self._ep0_read(cfg, 0)
                self.log.log(f"# EP0 IN desconocido -> stall (c{cfg})")
            return
        # OUT clase HID: SET_REPORT = data stage con un reporte iAP2 (P1).
        if bm == 0x21 and req == 0x09 and wl:
            report = self._ep0_read(cfg, wl)
            self.log.hex("EP0<", report, f"c{cfg} SET_REPORT (HID) wv={wv:04x}")
            payload = self.hid_asm.feed(report)
            if payload:
                if self.tx_path != ("hid", cfg):
                    self.tx_path, self.tx_decided = ("hid", cfg), True
                    self.log.log(f"# trafico del host por HID c{cfg} -> TX por HID")
                return ("hid", payload)
            self.log.log(f"# SET_REPORT c{cfg} sin payload (data stage vacio)")
            return
        # OUT: loguear + completar data/status stage con UN solo read
        if req == 0x51:
            self.log.log(f"# Apple 0x51 role-switch wValue={wv} "
                         + ("(la HU quiere que seamos HOST — no implementado, solo ACK)" if wv
                            else "(mantener dispositivo)"))
        elif req == 0x40:
            self.log.log(f"# Apple charging 0x40 wValue={wv} wIndex={wi} -> ACK")
        if wl:
            data = self._ep0_read(cfg, wl)
            self.log.hex("EP0<", data, f"c{cfg} OUT data stage (iAP2 sobre HID?)")
        else:
            self._ep0_read(cfg, 0)      # stage de status de OUT wLength 0

    def _ep0_write(self, cfg, data):
        try:
            os.write(self.insts[cfg]["ep0"], data)
        except OSError as e:
            self.log.log(f"# ep0 write c{cfg} fallo (no fatal): {e}")

    def _ep0_read(self, cfg, n):
        try:
            return os.read(self.insts[cfg]["ep0"], n)
        except OSError as e:
            self.log.log(f"# ep0 read c{cfg} fallo (no fatal): {e}")
            return b""

    # -- datos: camino activo (HID en c2 por defecto, o bulk) -----------------
    def write(self, data):
        if self.tx_path and self.tx_path[0] == "hid":
            cfg = self.tx_path[1]
            fd = self.insts[cfg].get("epi_hid")
            if fd is not None:
                try:
                    for fr in hid_tx_frames(data):
                        _write_nb(fd, fr)
                        self.log.hex("HID>", fr, f"c{cfg} INT IN 0x83")
                    return
                except OSError as e:
                    if e.errno not in (errno.ENODEV, errno.ESHUTDOWN,
                                       errno.ECONNRESET, errno.EPIPE):
                        raise
                    self.log.log(f"# HID TX c{cfg} fallo ({e}) — reintento por bulk")
        order = ([self.active] if self.active else []) + \
                [c for c in IAP_CFGS if c != self.active]
        last = None
        for cfg in order:
            d = self.insts.get(cfg)
            if not d or d.get("epi") is None:
                continue
            try:
                _write_nb(d["epi"], data)
                return
            except OSError as e:
                last = e
                if e.errno in (errno.ENODEV, errno.ESHUTDOWN, errno.ECONNRESET):
                    continue
                raise
        raise ConnectionError(f"escritura bulk sin instancia AMD activa: {last}")

    def is_enabled(self):
        """True si alguna config con IF iAP2 esta ENABLE (R4)."""
        return any(self.insts.get(c, {}).get("enabled") for c in IAP_CFGS)

    def wait_enabled(self, timeout=60.0):
        """Espera (atendiendo ep0 via read) a que el host ENABLE alguna config
        con IF iAP2 (c2/c3/c4). Obligatorio antes de escribir nada: un
        os.write al IN con el gadget sin configurar da EAGAIN para siempre
        (P5/_write_nb). Devuelve True/False.
        B4: NO descarta el valor de read() — un SET_REPORT que llegue junto
        al ENABLE se guarda en rxstash y llega a negotiate()."""
        end = time.time() + timeout
        while time.time() < end:
            if self.is_enabled():
                return True
            res = self._read_once(0.2)
            if res and res[0] and res[0] in ("bulk", "hid"):
                self.rxstash.append(res)
        return False

    def close(self):
        for d in self.insts.values():
            for k in ("ep0", "epo", "epi", "epi_hid"):
                if d.get(k) is not None:
                    try:
                        os.close(d[k])
                    except OSError:
                        pass


class SimTransport(Transport):
    def __init__(self, host, port):
        self.s = socket.create_connection((host, port), timeout=10)
        self.buf = b""

    def read(self, timeout):
        self.s.settimeout(timeout)
        try:
            d = self.s.recv(4096)
        except socket.timeout:
            return None, None
        return "bulk", (d or None)

    def write(self, data):
        self.s.sendall(data)

    def close(self):
        self.s.close()


# ----------------------------------------------------------------------------
# Logger (hexdump con timestamps)
# ----------------------------------------------------------------------------
class Logger:
    def __init__(self, logdir):
        os.makedirs(logdir, exist_ok=True)
        self.path = os.path.join(logdir, f"iap-resp-{time.strftime('%Y%m%d-%H%M%S')}.log")
        self.f = open(self.path, "a", buffering=1)
        self.log(f"# iap_responder inicio, log -> {self.path}")

    def log(self, msg):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        self.f.write(line + "\n")

    def hex(self, direction, data, note=""):
        t = f"{time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}"
        h = " ".join(f"{b:02x}" for b in data[:512]) + (" ..." if len(data) > 512 else "")
        self.log(f"{t} {direction} {len(data):4d}B  {h}  {note}".rstrip())


# ----------------------------------------------------------------------------
# Link layer
# ----------------------------------------------------------------------------
class Link:
    def __init__(self, tr, log, initial_seq=0x10, proactive=None,
                 detect_wait_s=None):
        self.tr, self.log = tr, log
        self.seq, self.ack = initial_seq, 0
        # P5/seq: seq del ULTIMO DATA enviado; el bare-ACK (0x40) lleva el
        # MISMO seq que ese DATA, nunca el siguiente (capture real orangecar
        # link.rs: "ACK-only: ctrl 0x40 seq 05" seguido de "DATA, SAME seq").
        self.last_sent_seq = initial_seq
        self.rxbuf = b""
        self.ctrl_session = CTRL_SESSION
        # eap_analisis §2.2: sesiones no-Control del peer (adoptadas del SYN)
        self.ft_session = None       # tipo 1 (0x0B en la HU Denso)
        self.ea_link_session = None  # tipo 2 (0x0C en la HU Denso)
        self.pending = []   # mensajes del peer que llegaron pegados a un ACK nuestro
        # B3/R1: en rol Device el DETECT lo origina el HOST; si nosotros
        # originamos uno (modo proactivo), no hay que ecoar el eco.
        self.detect_originated = False
        # R3: retransmitTimeout adoptado del SYN del peer (si llega)
        self.retx_timeout_s = RETX_TIMEOUT_S
        self.proactive = proactive            # None=auto, True=forzar proactivo
        self.detect_wait_s = detect_wait_s if detect_wait_s is not None \
            else DEVICE_DETECT_WAIT_S

    # -- lectura cruda con reensamblado de tramas -----------------------------
    def _pump(self, timeout):
        """Lee del transporte, procesa detect/probes, devuelve paquete iAP2 o None."""
        end = time.time() + timeout
        while True:
            # intenta parsear lo buffered primero
            while True:
                # B1: el DETECT (FF 55 02 00 EE 10) se reconoce ANTES de
                # buscar FF 5A (orangecar link.rs L888-900) — si llega pegado
                # o tras el ENABLE no debe caerse del buffer.
                d = self.rxbuf.find(DETECT_PKT)
                s = self.rxbuf.find(b"\xff\x5a")
                if d >= 0 and (s < 0 or d < s):
                    self.rxbuf = self.rxbuf[d + len(DETECT_PKT):]
                    self.log.hex("RX<", DETECT_PKT, "[DETECT iAP2 FF 55]")
                    return Pkt(PT_DETECT, seq=0x10)
                if s < 0:
                    self.rxbuf = self.rxbuf[-1:] if self.rxbuf.endswith(b"\xff") else b""
                    break
                if s:
                    self.rxbuf = self.rxbuf[s:]
                try:
                    pkt, used = Pkt.decode(self.rxbuf)
                except ValueError as e:
                    if "incompleto" in str(e):
                        break  # necesita más bytes
                    self.log.log(f"# trama corrupta descartada: {e}")
                    self.rxbuf = self.rxbuf[2:]
                    continue
                self.rxbuf = self.rxbuf[used:]
                self.log.hex("RX<", pkt.encode(), repr(pkt))
                return pkt
            remaining = end - time.time()
            if remaining <= 0:
                return None
            src, data = self.tr.read(min(remaining, READ_TIMEOUT_S))
            if data:
                self.log.hex("RAW<", data, f"({src})")
                if src in ("bulk", "hid"):
                    self.rxbuf += data
                # ep0 (peticiones control USB no-iAP2) se loguea en el bucle principal
            if src is None and not data:
                continue
            if src is None:
                return None

    def _echo_detects(self, pkt):
        """R1: eco UNICO del DETECT del host; jamas ecoar el eco de un
        DETECT que originamos nosotros (ping-pong infinito)."""
        if pkt is None or pkt.ptype != PT_DETECT:
            return
        if self.detect_originated:
            self.log.log("# DETECT recibido tras el nuestro (eco del eco) — no se ecoa (R1)")
            return
        self.tr.write(DETECT_PKT)
        self.log.hex("TX>", DETECT_PKT, "eco DETECT")

    # -- negociación ----------------------------------------------------------
    def negotiate(self):
        """B3: en rol Device NINGUNA referencia envia DETECT/SYn proactivos
        tras ENABLE: esperar el SET_REPORT FF 55 02 00 EE 10 del host y
        responder UNICO eco; el SYN del host se contesta con SYN|ACK espejo.
        Si no llega nada en ~12 s, UNA tentativa proactiva (o inmediata con
        --proactive / transporte sim)."""
        if hasattr(self.tr, "wait_enabled"):
            if not self.tr.wait_enabled():
                self.log.log("# ninguna config ENABLE en 60 s — ronda sin negociar")
                return False
            if not self.proactive:
                if self._negotiate_passive():
                    return True
                if self.proactive is not None:
                    # modo explicitamente pasivo (--proactive ausente en tests):
                    # sin tentativa proactiva
                    return False
                self.log.log(f"# sin DETECT/SYN del host en {self.detect_wait_s:.0f} s"
                             " — tentativa proactiva unica")
        return self._negotiate_proactive()

    def _negotiate_passive(self):
        """Escucha el DETECT/SYN del host (rol iPhone real: solo ecoa)."""
        end = time.time() + self.detect_wait_s
        while time.time() < end:
            pkt = self._pump(0.5)
            if pkt is None:
                continue
            if pkt.ptype == PT_DETECT:
                self._echo_detects(pkt)
                continue
            if pkt.ptype == PT_SYN:
                return self._answer_syn(pkt)
            if pkt.ptype == PT_SYNACK:
                # el host contesto antes de que enviaramos nada: aceptar
                self.ack = pkt.seq
                self._adopt_syn_params(pkt)
                ackp = Pkt(PT_ACK, seq=self.seq, ack=self.ack)
                self.tr.write(ackp.encode())
                self.seq = (self.seq + 1) & 0xFF
                return True
            if pkt.ptype == PT_RST:
                self.log.log("# RST del host durante la escucha — reinicio de link")
                raise LinkResetError("RST en escucha pasiva")
        return False

    def _answer_syn(self, pkt):
        """C4: SYN|ACK espejo del SYN del peer (copiar timings/sesiones)."""
        self.ack = pkt.seq
        self._adopt_syn_params(pkt)
        base = pkt.payload or build_syn_payload(self.ctrl_session)
        for _ in range(SYN_RETRIES):
            sa = Pkt(PT_SYNACK, seq=self.seq, ack=self.ack,
                     payload=counter_propose(base))
            self.tr.write(sa.encode())
            self.log.hex("TX>", sa.encode(), "SYN|ACK (espejo del SYN del peer)")
            end = time.time() + SYN_TIMEOUT_S
            while time.time() < end:
                p = self._pump(0.5)
                if p is None:
                    continue
                if p.ptype == PT_ACK and p.ack == self.seq:
                    self.seq = (self.seq + 1) & 0xFF
                    return True
                if p.ptype == PT_SYN:      # retransmision del SYN: re-responder
                    self.ack = p.seq
                    base = p.payload or base
                    break
                if p.ptype == PT_DETECT:
                    self._echo_detects(p)
                if p.ptype == PT_RST:
                    raise LinkResetError("RST durante SYN|ACK")
        return False

    def _negotiate_proactive(self):
        # 1) DETECT (FF 55 02 00 EE 10) + eco (algunas HU lo mandan ellas).
        # P4: nice-to-have; un fallo o eco raro no aborta la ronda.
        self.detect_originated = True   # R1: no ecoar el eco de NUESTRO detect
        pkt = None
        try:
            self.tr.write(DETECT_PKT)
            self.log.hex("TX>", DETECT_PKT, "DETECT iAP2 (FF 55 02 00 EE 10)")
            pkt = self._pump(0.4)
            self._echo_detects(pkt)
        except OSError as e:
            self.log.log(f"# DETECT sin efecto ({e}) — sigo con SYN (P4)")
            pkt = None
        # 2) SYN + espera SYN|ACK con reintentos
        syn = Pkt(PT_SYN, seq=self.seq, payload=build_syn_payload(self.ctrl_session))
        for attempt in range(1, SYN_RETRIES + 1):
            # R4: re-comprobar enabled antes de reintentar el SYN
            if hasattr(self.tr, "is_enabled") and not self.tr.is_enabled():
                self.log.log("# config ya no ENABLE (DISABLE del host) — SYN abortado")
                return False
            self.tr.write(syn.encode())
            self.log.hex("TX>", syn.encode(), f"SYN intento {attempt}/{SYN_RETRIES}")
            end = time.time() + SYN_TIMEOUT_S
            while time.time() < end:
                pkt = self._pump(0.5)
                if pkt is None:
                    continue
                self._echo_detects(pkt)
                if pkt.ptype == PT_SYNACK:
                    if pkt.ack != self.seq:
                        self.log.log(f"# SYN|ACK con ack inesperado {pkt.ack:02x} (esperaba {self.seq:02x}), acepto igual")
                    self.ack = pkt.seq
                    self._adopt_syn_params(pkt)
                    # R2: el ACK final lleva self.seq PREVIO sin consumir
                    # secuencia (catplay L450): primero ACK con seq actual,
                    # luego se avanza seq para el primer DATA.
                    ackp = Pkt(PT_ACK, seq=self.seq, ack=self.ack)
                    self.tr.write(ackp.encode())
                    self.log.hex("TX>", ackp.encode(), "ACK (link establecido)")
                    self.seq = (self.seq + 1) & 0xFF
                    return True
                if pkt.ptype == PT_SYN:
                    # la HU también quiere iniciar: respondemos SYN|ACK espejando
                    self.log.log("# la HU mando SYN (rol accesorio); respondo SYN|ACK espejo")
                    return self._answer_syn(pkt)
                if pkt.ptype == PT_RST:
                    raise LinkResetError("HU mando RST durante negociacion")
            self.log.log(f"# sin SYN|ACK tras {SYN_TIMEOUT_S:.0f}s, reintentando SYN")
        return False

    def _adopt_syn_params(self, pkt):
        """R3: adopta retx timeout y session ids del peer (Control 0x0A,
        FileTransfer 0x0B, EA link 0x0C — eap_analisis §2.2)."""
        pl = pkt.payload
        if len(pl) >= 10:
            retx_ms = negotiated_retx_ms(pl, int(self.retx_timeout_s * 1000))
            if retx_ms != int(self.retx_timeout_s * 1000):
                self.retx_timeout_s = retx_ms / 1000.0
                self.log.log(f"# retxTimeout adoptado del peer: {retx_ms} ms")
            # ver(1) outstanding(1) recvlen(2) retx(2) cumack(2) maxretx(1) cumacks(1)
            off = 10
            while off + 3 <= len(pl):
                sid, stype, _ver = pl[off], pl[off + 1], pl[off + 2]
                if stype == 0 and sid:
                    if sid != self.ctrl_session:
                        self.log.log(f"# session Control del peer: {sid:#04x} (antes {self.ctrl_session:#04x})")
                    self.ctrl_session = sid
                elif stype == 1:
                    self.ft_session = sid
                elif stype == 2:
                    self.ea_link_session = sid
                off += 3
        # log de la tabla completa de sesiones adoptadas
        ft = getattr(self, "ft_session", None)
        ea = getattr(self, "ea_link_session", None)
        self.log.log(f"# tabla de sesiones del SYN: Control={self.ctrl_session:#04x}"
                     f" FileTransfer={ft:#06x}" if ft is not None else
                     f"# tabla de sesiones del SYN: Control={self.ctrl_session:#04x}"
                     " FileTransfer=None")
        if ea is None:
            self.log.log("# aviso: el SYN del peer no declara sesion EA link (tipo 2)")
        else:
            self.log.log(f"# sesion EA link del peer: {ea:#04x}")

    # -- datos con ACK + retransmisión ----------------------------------------
    def send_data(self, payload: bytes, session=None):
        session = self.ctrl_session if session is None else session
        # C3: DATA = 0x40 puro (bit 0x08 es SLP/Device-Sleep, NO "sesion"):
        # orangecar packet.rs L180-191 documenta el 0x48 como bug de iap2-rs
        # ("catplay and the real car both send 0x40"). El bare-ACK sin
        # payload usa 0x40 puro (sin cambio).
        pkt = Pkt(PT_ACK, seq=self.seq, ack=self.ack, session=session,
                  payload=payload)
        raw = pkt.encode()
        self.last_sent_seq = self.seq
        for retx in range(RETX_MAX + 1):
            self.tr.write(raw)
            self.log.hex("TX>", raw, f"DATA sess={session:02x} retx={retx}")
            end = time.time() + self.retx_timeout_s
            while time.time() < end:
                r = self._pump(0.25)
                if r is None:
                    continue
                self._echo_detects(r)
                if r.ptype == PT_RST:
                    raise LinkResetError("RST durante DATA")
                if r.ptype == PT_ACK and r.ack == self.seq:
                    if r.payload:  # ACK con payload = trae mensaje del peer pegado
                        if r.seq == (self.ack + 1) & 0xFF:
                            self.ack = r.seq
                        self.pending.append(r)
                        self.send_ack_only()
                        self.log.log("# mensaje del peer llego pegado a nuestro ACK — encolado")
                    self.seq = (self.seq + 1) & 0xFF
                    return ("acked", None)
                if r.ctrl & EAK_BIT and r.ctrl & PT_ACK:
                    # C2: EAK llega como ACK|EAK (0x60): retransmitir ya
                    self.log.log("# EAK del peer — retransmito")
                    break
                if r.payload and r.ptype in (PT_ACK, 0x00):
                    # R3: DATA entrante con ack != seq: NO descartar — encolar y ACK
                    if r.seq == self.ack:
                        self.send_ack_only()   # duplicado: solo re-ACK
                        continue
                    if r.seq == (self.ack + 1) & 0xFF:
                        self.ack = r.seq
                    self.pending.append(r)
                    self.send_ack_only()
                    continue
                if r.ptype in (PT_SYN, PT_SYNACK):
                    self.log.log("# peer re-negocia en pleno flujo — reiniciando link")
                    raise ConnectionError("renegociacion")
        raise TimeoutError(f"DATA sin ACK tras {RETX_MAX} retransmisiones")

    def send_ack_only(self):
        # bare-ACK (0x40): MISMO seq que el ultimo DATA enviado (last_sent_seq)
        # — un ACK-only no consume numero de secuencia (orangecar link.rs).
        p = Pkt(PT_ACK, seq=self.last_sent_seq, ack=self.ack)
        self.tr.write(p.encode())
        self.log.hex("TX>", p.encode(), "ACK-only")

    def recv(self, timeout):
        """Espera un DATA del peer; lo ACKea. Devuelve Pkt con payload o None."""
        if self.pending:
            return self.pending.pop(0)
        end = time.time() + timeout
        while time.time() < end:
            pkt = self._pump(min(0.5, end - time.time()))
            if pkt is None:
                continue
            self._echo_detects(pkt)
            if pkt.ptype == PT_RST:
                self.log.log("# HU mando RST — link cerrado por el peer")
                raise LinkResetError("RST del peer")
            if pkt.ptype == PT_EAK or (pkt.ctrl & EAK_BIT and pkt.ctrl & PT_ACK):
                continue  # EAK sin payload: nada que entregar
            if pkt.payload and pkt.ptype in (PT_ACK, 0x00):
                if pkt.seq == (self.ack + 1) & 0xFF:
                    self.ack = pkt.seq
                    self.send_ack_only()
                    return pkt
                if pkt.seq == self.ack:
                    self.send_ack_only()      # duplicado: re-ACK y seguir
                    continue
                # fuera de orden: encolar (R3) y ACKear
                self.pending.append(pkt)
                self.send_ack_only()
                continue
        return None


# ----------------------------------------------------------------------------
# Orquestación de sesión Control
# ----------------------------------------------------------------------------
class DeviceSession:
    def __init__(self, link, log):
        self.link, self.log = link, log
        self.received = []  # (ts, msg_id, params)
        self.asm = ControlAssembler()
        # eap_analisis §2.2: protocolos EAP anunciados por la HU en su 1D01
        # [(proto_id, name, match_action, native_transport)]
        self.ea_protocols = []
        # listas de la 1D01: mensajes que la HU acepta del Device (0x0007)
        # y que envia (0x0006)
        self.msgs_from_device = None   # lista u16 o None si no la declaró
        self.msgs_to_device = None

    def _send_ctl(self, msg_id, params=None, note=""):
        raw = control_msg(msg_id, params)
        self.log.hex("TX>", raw, f"ctl {MSG_NAMES.get(msg_id, hex(msg_id))} {note}")
        return self.link.send_data(raw)

    def _recv_ctl(self, timeout):
        """C5: reensambla multi-paquete y procesa multiples mensajes; filtra
        por session Control."""
        end = time.time() + timeout
        while True:
            for r in self.asm.drain():
                self.log.log(f"# <= {MSG_NAMES.get(r[0], hex(r[0]))} "
                             f"params={[(hex(p), d[:40].hex()) for p, d in r[1]]}")
                self.received.append((time.time(), r[0], r[1]))
                return r
            if time.time() >= end:
                return None
            pkt = self.link.recv(min(0.5, end - time.time()))
            if pkt is None:
                continue
            if pkt.session != self.link.ctrl_session:
                self.log.log(f"# DATA de sesion no-Control (sess={pkt.session:02x}, "
                             f"esperaba {self.link.ctrl_session:02x}): "
                             f"{len(pkt.payload)}B — ignorado")
                continue
            self.asm.push(pkt.payload)

    def _wait_ctl(self, timeout, wanted):
        """Itera _recv_ctl hasta llegar uno de los msg_id deseados (C5)."""
        end = time.time() + timeout
        while time.time() < end:
            r = self._recv_ctl(max(0.2, end - time.time()))
            if r is None:
                return None
            if r[0] in wanted:
                return r
        return None

    def identify(self):
        """StartIdentification -> (IdentificationInformation) -> IdentificationAccepted."""
        self._send_ctl(M_START_IDENT)
        r = self._wait_ctl(ID_TIMEOUT_S, (M_IDENT_INFO, M_START_IDENT))
        if r is None:
            self.log.log("# identificacion: la HU no respondio a StartIdentification")
            return False
        if r[0] == M_IDENT_INFO:
            self._parse_ident(r[1])
            # contestamos Accepted aunque la info sea rara: queremos trafico
            self._send_ctl(M_IDENT_ACCEPTED)
            return True
        if r[0] == M_START_IDENT:
            # la HU hace de "dispositivo": le enviamos nuestra IdentificationInformation
            self.log.log("# la HU mando StartIdentification — respondemos IdentificationInformation")
            r2 = self._wait_ctl(ID_TIMEOUT_S, (M_IDENT_INFO,))
            if r2 is not None and r2[0] == M_IDENT_INFO:
                self._parse_ident(r2[1])
            self._send_ctl(M_IDENT_INFO, [
                (0x0000, sparam("iPhone")),
                (0x0001, sparam("iPhone8,1")),
                (0x0002, sparam("Apple Inc.")),
                (0x0003, sparam(SERIAL)),
                (0x0004, sparam("15.0.2")),
                (0x0005, sparam("1.0.0")),
                (0x0008, bytes([0x01])),
            ], note="(rol invertido)")
            r = self._wait_ctl(ID_TIMEOUT_S, (M_IDENT_ACCEPTED, M_IDENT_INFO))
            return r is not None
        # cualquier otra cosa: la logueamos y seguimos
        return True

    # eap_analisis §2.2: parseo de la IdentificationInformation de la HU -------
    def _parse_ident(self, params):
        """Extrae de la 1D01: protocolos EAP (param 0x000A, sub-TLVs) y las
        listas de mensajes 0x0006/0x0007 (u16 BE)."""
        for pid, data in params:
            if pid == 0x000A:
                # sub-TLVs: 0x0000 proto_id u8 / 0x0001 nombre / 0x0002
                # match_action u8 / 0x0003 native_transport u16 opcional
                proto_id, name, match_action, native = None, "", 0, None
                off = 0
                while off + 4 <= len(data):
                    slen = struct.unpack(">H", data[off:off + 2])[0]
                    if slen < 4 or off + slen > len(data):
                        break
                    sid = struct.unpack(">H", data[off + 2:off + 4])[0]
                    val = data[off + 4:off + slen]
                    if sid == 0x0000 and val:
                        proto_id = val[0]
                    elif sid == 0x0001:
                        name = val.rstrip(b"\x00").decode("utf-8", "replace")
                    elif sid == 0x0002 and val:
                        match_action = val[0]
                    elif sid == 0x0003 and len(val) >= 2:
                        native = struct.unpack(">H", val[:2])[0]
                    off += slen
                if proto_id is not None:
                    self.ea_protocols.append((proto_id, name, match_action, native))
                    self.log.log(f"# EAP protocolo anunciado: id={proto_id:#04x} "
                                 f"name='{name}' match_action={match_action} "
                                 f"native_transport={native if native is None else hex(native)}")
            elif pid in (0x0006, 0x0007):
                ids = [struct.unpack(">H", data[i:i + 2])[0]
                       for i in range(0, len(data) - 1, 2)]
                if pid == 0x0006:
                    self.msgs_to_device = ids
                    self.log.log(f"# 1D01 0x0006 (msgs enviados por la HU): "
                                 f"{[hex(m) for m in ids]}")
                else:
                    self.msgs_from_device = ids
                    self.log.log(f"# 1D01 0x0007 (msgs aceptados del Device): "
                                 f"{[hex(m) for m in ids]}")
        if self.ea_protocols:
            self.log.log(f"# protocolos EAP totales: "
                         f"{[(hex(p), n) for p, n, _, _ in self.ea_protocols]}")

    # eap_analisis §2.2: helpers EAP (EA00/EA01 por Control, datos por 0x0C)
    def start_ea(self, proto_id, ea_sid):
        """0xEA00 StartExternalAccessoryProtocolSession (Source::Device):
        param 0x0000 = proto_id u8, param 0x0001 = ea_sid u16 BE."""
        return self._send_ctl(0xEA00, [(0x0000, bytes([proto_id])),
                                       (0x0001, struct.pack(">H", ea_sid))],
                              note=f"proto={proto_id:#04x} ea_sid={ea_sid:#06x}")

    def stop_ea(self, ea_sid):
        """0xEA01 StopExternalAccessoryProtocolSession: param 0x0000 = ea_sid u16 BE."""
        return self._send_ctl(0xEA01, [(0x0000, struct.pack(">H", ea_sid))],
                              note=f"ea_sid={ea_sid:#06x}")

    def send_ea_data(self, ea_sid, data):
        """Datos de aplicacion por la sesion de enlace EA (0x0C): cada
        datagrama lleva el ea_sid u16 BE como prefijo obligatorio."""
        if self.link.ea_link_session is None:
            raise ConnectionError("sin sesion EA link (tipo 2) en el SYN del peer")
        return self.link.send_data(struct.pack(">H", ea_sid) + data,
                                   session=self.link.ea_link_session)

    def authenticate(self):
        """0xAA00 -> cert -> 0xAA02 challenge -> respuesta -> 0xAA05 (MockMFi NO necesario)."""
        self._send_ctl(M_REQUEST_CERT)
        r = self._wait_ctl(ID_TIMEOUT_S, (M_AUTH_CERT,))
        if r is None or r[0] != M_AUTH_CERT:
            self.log.log("# sin AuthenticationCertificate (la HU puede no pedir auth)")
            return False
        challenge = os.urandom(32)
        self._send_ctl(M_CHALLENGE, [(0x0000, challenge)])
        r = self._wait_ctl(ID_TIMEOUT_S, (M_CHALLENGE_RESP,))
        if r is not None and r[0] == M_CHALLENGE_RESP:
            self._send_ctl(M_AUTH_SUCCEEDED)
            self.log.log("# AuthenticationSucceeded enviado (aceptamos sin verificar)")
            return True
        self.log.log("# sin AuthenticationResponse; enviamos AuthenticationSucceeded igualmente")
        self._send_ctl(M_AUTH_SUCCEEDED)
        return False

    def post_auth_burst(self):
        """eap_analisis §2.1: respetar la lista 0x0007 (MessagesReceivedFromDevice)
        de la 1D01 — esta HU solo declaro 4E09."""
        ts = int(time.time())
        allowed = self.msgs_from_device   # None = la HU no declaró lista
        def send_if(mid, params):
            if allowed is None or mid in allowed:
                self._send_ctl(mid, params)
            else:
                self.log.log(f"# {MSG_NAMES.get(mid, hex(mid))} omitido: la HU no "
                             f"lo declaro en 0x0007 (MessagesReceivedFromDevice)")
        send_if(M_DEV_INFO_UPDATE, [(0x0000, sparam("iPhone"))])
        send_if(M_DEV_LANG_UPDATE, [(0x0000, sparam("en"))])
        send_if(M_DEV_TIME_UPDATE, [
            (0x0000, struct.pack(">Q", ts)),
            (0x0001, struct.pack(">H", 0)),
            (0x0002, bytes([0])),
        ])


# ----------------------------------------------------------------------------
# Audio UAC1 (informe sesion5 §2/§6): cargar usb_f_uac1 y configurar por
# CONFIGFS. usb_f_uac1 NO tiene module_params: modprobe A SECAS y los valores
# (p_chmask/p_srate/p_ssize/c_*/p_mute_present/p_volume_*) van a los atributos
# configfs de la instancia (UAC1_CFGFS_ATTRS).
#
# UN SOLO RATE = 44100 (informe sesion5-dlt §2: el DLT de la HU mostro
# "cannot set freq 48000 to ep 0x1/0x82" y la HU desmonto/re-enumero 0,25 s
# despues; el multi-rate 44100,48000 del f_uac1 NO lo honra el host). La propia
# app Denso configura su salida a 44100 (XML IPOD_AUDIO_DEFAULT_SAMPLE=44100),
# asi que anunciar solo 44100 es lo correcto; si un host pidiera 48000 igual,
# f_uac1 con un solo rate declarado responde con STALL limpio de clase en vez
# de corromper el estado del stream (que es lo que mato el hw_params del
# snd-usb-audio de la HU).
#
# FEATURE UNIT con min/max/res VALIDOS (mismo DLT: "cannot get min/max values
# for control 2 (id 5)/(id 6)" — el feature-unit no exponia rangos). El kernel
# 6.18 (verificado con `strings usb_f_uac1.ko.xz` en la Pi) soporta
# p_mute_present/p_volume_present/p_volume_min/p_volume_max/p_volume_res;
# unidades del driver = dB en 1/256 (f_uac1/u_uac1.h: UAC1_DEF_MIN_DB
# -100*256, UAC1_DEF_MAX_DB 0, UAC1_DEF_RES_DB 256, s16, formato 8.8 del UAC1).
# Valores ESTANDAR kernel: mute=1, volume=1, min=-25600 (-100 dB), max=0
# (0 dB), res=256 (1 dB). En kernels SIN esos atributos, _try_w es tolerante:
# el FU queda ausente (limitacion documentada; el aviso queda en el log).
# Capture OFF (c_chmask=0): sin EP isoc OUT del host al gadget.
# ----------------------------------------------------------------------------
UAC1_MODULE = "usb_f_uac1"
UAC1_CFGFS_ATTRS = (("p_chmask", "3"), ("p_srate", "44100"), ("p_ssize", "2"),
                    ("c_chmask", "0"), ("c_srate", "44100"), ("c_ssize", "2"),
                    ("p_mute_present", "1"), ("p_volume_present", "1"),
                    ("p_volume_min", "-25600"), ("p_volume_max", "0"),
                    ("p_volume_res", "256"))
UAC1_SRATES = ("44100",)   # UN SOLO rate (informe sesion5 §6): nada de multi
UAC1_REQNUM_ATTRS = ("req_number", "c_req_num")   # kernel nuevo / kernel viejo

# ----------------------------------------------------------------------------
# --msc-lun (OPCIONAL, default OFF): funcion mass_storage DENTRO de la config 2
# para la hipotesis de la llave composite f1 (soft_vup ve el stick mientras la sesion iPod).
# OFF -> setup_gadget NO crea/linkea nada MSC (gadget byte-identico).
# Limitacion documentada: f_mass_storage configfs NO admite serial/VID/PID
# propios (no hay atributos vendor/product/serial en la funcion); los
# descriptores de device siguen siendo 05AC:12A8. La deteccion del updater
# la llave composite depende del REPRO_MNG.csv del MEDIO (LUN0), no del VID/PID.
# ----------------------------------------------------------------------------
MSC_MODULE = "usb_f_mass_storage"
MSC_FUNC = "mass_storage.usb0"
MSC_LUN = 0


def msc_image_mounted(lun_file: str):
    """Devuelve el mountpoint si la imagen LUN esta montada en la Pi (prohibido:
    la HU la monta como medio — doble montaje NTFS = corruption). None si libre."""
    try:
        real = os.path.realpath(lun_file)
        for line in open("/proc/mounts"):
            parts = line.split()
            if len(parts) >= 3 and parts[2] != "functionfs" and \
                    (parts[1] == lun_file or os.path.realpath(parts[1]) == real):
                return parts[1]
    except OSError:
        pass
    return None


def setup_msc_function(log, funcs: str, lun_file: str):
    """Crea functions/mass_storage.usb0 con LUN0=lun_file, removable=1 (la HU
    espera medio removible), nofua=1 (NTFS sin FUA forzado), stall=0.
    Devuelve el nombre de la funcion o None (y NO toca nada configfs)."""
    if not os.path.isfile(lun_file):
        log.log(f"ERROR: --msc-lun {lun_file}: no existe — MSC OFF")
        return None
    mnt = msc_image_mounted(lun_file)
    if mnt:
        log.log(f"ERROR: --msc-lun {lun_file} montado en {mnt} — desmontar "
                 "antes de activar el flag (la HU monta la LUN como medio)")
        return None
    rc = os.system(f"modprobe {MSC_MODULE} 2>/dev/null")
    if not _module_loaded(MSC_MODULE):
        log.log(f"# aviso: modprobe {MSC_MODULE} fallo (rc={rc}); MSC OFF")
        return None
    fn = f"{funcs}/{MSC_FUNC}"
    os.makedirs(fn, exist_ok=True)
    w(f"{fn}/stall", "0")
    lun = f"{fn}/lun.{MSC_LUN}"
    w(f"{lun}/file", lun_file)
    w(f"{lun}/removable", "1")
    w(f"{lun}/nofua", "1")
    log.log(f"# MSC configfs: {MSC_FUNC} LUN{MSC_LUN} file={lun_file} "
            "removable=1 nofua=1 stall=0 (serial/VID/PID: limitacion f_mass_"
            "storage, sin attrs por funcion; deteccion updater = REPRO_MNG.csv)")
    return MSC_FUNC


def uac1_modprobe_cmd() -> str:
    # modprobe A SECAS: con args puede fallar y caer silenciosamente al
    # audio FFS legacy (que falla SET_CUR). Los valores van por configfs.
    return f"modprobe {UAC1_MODULE}"


def _module_loaded(mod: str) -> bool:
    return os.path.exists(f"/sys/module/{mod}")


def ensure_uac1_module(log) -> bool:
    """P2: carga usb_f_uac1 A SECAS (sin module_params: no los tiene); los
    valores de §2.4 se fijan escribiendo los atributos configfs de la
    instancia uac1.<n> en setup_gadget. Si ya esta cargado, rmmod antes
    (tolerante: si falla puede estar en uso). Devuelve True si quedo cargado."""
    if _module_loaded(UAC1_MODULE):
        if os.system(f"rmmod {UAC1_MODULE} 2>/dev/null") != 0:
            log.log(f"# aviso: rmmod {UAC1_MODULE} fallo (en uso?) — sigue "
                    "cargado con sus params; configfs fija los valores por instancia")
    rc = os.system(uac1_modprobe_cmd() + " 2>/dev/null")
    if not _module_loaded(UAC1_MODULE):
        log.log(f"# aviso: '{uac1_modprobe_cmd()}' no cargo el modulo (rc={rc}); "
                "config 2 caera a audio FFS vacio")
        return False
    return True


def _try_w(path, val) -> bool:
    """Escribe un atributo configfs; False si no existe o falla (tolerante)."""
    try:
        w(path, val)
        return True
    except OSError:
        return False


# ----------------------------------------------------------------------------
# opcion (b) — keepalive de audio UAC1 (anti-aparque, spec Opus #7)
#
# Con el UAC1 a 44100 el f_uac1 del gadget crea una tarjeta de sonido EN LA PI
# (la HU la abre como hw:1,0). Hay que ALIMENTAR SILENCIO a esa tarjeta para
# que los pulls isocronos IN tengan datos cuando la HU abra el stream.
# ----------------------------------------------------------------------------
UAC1_SILENCE_PROC = None


def uac1_card_index():
    """Índice de la tarjeta que crea usb_f_uac1 en la PI (None si no hay)."""
    try:
        txt = open("/proc/asound/cards").read()
    except OSError:
        return None
    # lineas: " 1 [ UAC1        ]: USB-Audio - UAC1 Gadget"
    m = re.search(r"^\s*(\d+)\s*\[\s*(UAC1|Gadget)", txt, re.M | re.I)
    return int(m.group(1)) if m else None


def start_uac1_silence(log):
    """Arranca (idempotente) `aplay` alimentando zeros al PCM del UAC1.
    Devuelve True si el keepalive queda corriendo. Tolerante: sin tarjeta,
    sin aplay o sin ALSA solo loguea el aviso — NUNCA crash."""
    global UAC1_SILENCE_PROC
    if UAC1_SILENCE_PROC is not None and UAC1_SILENCE_PROC.poll() is None:
        return True                      # ya corriendo (idempotente)
    idx = uac1_card_index()
    if idx is None:
        # normal en VM/banco: la tarjeta solo existe con el gadget ligado
        log.log("# UAC1 keepalive: sin tarjeta usb_f_uac1 en "
                 "/proc/asound/cards — nada que alimentar")
        return False
    if shutil.which("aplay") is None:
        # alternativa documentada (pendiente de verificacion en banco):
        # hilo Python escribiendo zeros al PCM de /dev/snd (open
        # /dev/snd/pcmC{idx}D0p O_WRONLY + zeros por always) — si aplay
        # faltara en la Pi, sustituir aqui.
        log.log("# UAC1 keepalive: aplay no disponible — alternativa: hilo "
                "Python con zeros al PCM de /dev/snd (ver NOTES_MULTICONFIG)")
        return False
    try:
        UAC1_SILENCE_PROC = subprocess.Popen(
            ["aplay", "-q", "-f", "S16_LE", "-r", "44100", "-c", "2",
             "-D", f"hw:{idx},0", "/dev/zero"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        log.log(f"# UAC1 keepalive: fallo al arrancar aplay ({e}) — aviso, "
                "no crash; los pulls isoc IN podrian quedarse sin datos")
        return False
    log.log(f"# UAC1 keepalive: alayando silencio S16_LE/44100/2ch a "
            f"hw:{idx},0 (pid {UAC1_SILENCE_PROC.pid})")
    return True


def stop_uac1_silence(log):
    """Kill limpio del keepalive (llamado desde cleanup)."""
    global UAC1_SILENCE_PROC
    if UAC1_SILENCE_PROC is None:
        return
    try:
        UAC1_SILENCE_PROC.terminate()
        UAC1_SILENCE_PROC.wait(timeout=2)
        log.log("# UAC1 keepalive: aplay detenido")
    except Exception:
        try:
            UAC1_SILENCE_PROC.kill()
        except Exception:
            pass
    UAC1_SILENCE_PROC = None


def _write_nb(fd, data, timeout=0.4):
    """os.write tolerante a EAGAIN para fds IN abiertos con O_NONBLOCK (P5):
    reintentos cortos durante 'timeout' (<0.5 s) para que ep0 nunca quede
    desatendido mas de ~500 ms si el host tarda en hacer poll del IN."""
    end = time.time() + timeout
    while True:
        try:
            return os.write(fd, data)
        except BlockingIOError:
            if time.time() >= end:
                # benigno: el host no hace poll del IN todavia (sin config o
                # sin trafico) — tratarlo como enlace caido, no como crash
                raise ConnectionError("escritura IN sin poll del host (EAGAIN)")
            time.sleep(0.01)


# ----------------------------------------------------------------------------
# Setup configfs (idéntico al sniffer verificado)
# ----------------------------------------------------------------------------
def w(path, data):
    with open(path, "wb") as f:
        f.write(data if isinstance(data, (bytes, bytearray)) else str(data).encode())


# ----------------------------------------------------------------------------
# Descriptores de un iPhone real (receta orangecar carplay/src/usb/ffs.rs,
# byte-identica a su probe hardware-proven). El kernel (f_fs) renumera las
# IFs (usb_interface_id) y autoconfigura las direcciones de endpoint al bind,
# asi que los numeros/direcciones del blob son orientativos; el ORDEN define
# que fd es cada ep (ep1..epN por aparicion).
# ----------------------------------------------------------------------------
def _iface(num, alt, neps, cls, sub, proto, iiface=0):
    return bytes([9, 0x04, num, alt, neps, cls, sub, proto, iiface])


def _ep(addr, attr, mps, interval):
    return bytes([7, 0x05, addr, attr]) + struct.pack("<H", mps) + bytes([interval])


def _bulk(addr, hs):
    return _ep(addr, 0x02, 512 if hs else 64, 0)


def _intr(addr, hs):
    return _ep(addr, 0x03, 64, 7 if hs else 8)


def _hid_desc():
    # 09 21 11 01 00 01 22 D0 00: HID 1.11, un report descriptor de 208 B
    return bytes([9, 0x21, 0x11, 0x01, 0x00, 0x01, 0x22]) + struct.pack("<H", len(HID_REPORT))


def g_ptp(n, hs):
    """IF PTP/MTP still-image 06/01/01: bulk OUT + bulk IN + interrupt IN."""
    return [_iface(n, 0, 3, 0x06, 0x01, 0x01), _bulk(0x02, hs),
            _bulk(0x81, hs), _intr(0x83, hs)]


def g_amd(n, hs):
    """Apple USB Multiplexor FF/FE/02 (LA interface iAP2): bulk OUT + bulk IN.
    iInterface = string 1 ("Apple USB Multiplexor")."""
    return [_iface(n, 0, 2, 0xFF, 0xFE, 0x02, 1), _bulk(0x04, hs), _bulk(0x85, hs)]


def g_eth(n, hs):
    """Apple USB Ethernet (ipheth FF/FD/01): alt 0 vacia, alt 1 bulk IN/OUT."""
    return [_iface(n, 0, 0, 0xFF, 0xFD, 0x01), _iface(n, 1, 2, 0xFF, 0xFD, 0x01),
            _bulk(0x86, hs), _bulk(0x05, hs)]


def g_hid(n, hs):
    """IF HID 03/00/00 + interrupt IN mps 64 (config 2, modo iPod)."""
    return [_iface(n, 0, 1, 0x03, 0x00, 0x00), _hid_desc(), _intr(0x83, hs)]


def g_audio_legacy(n, hs):
    """Audio UAC1 'vacio' si f_uac1 no esta disponible (FFS rechaza los
    descriptores de clase 0x24): AC 01/01/00 + AS 01/02/00 alt0/alt1 isoc IN."""
    return [_iface(n, 0, 0, 0x01, 0x01, 0x00), _iface(n + 1, 0, 0, 0x01, 0x02, 0x00),
            _iface(n + 1, 1, 1, 0x01, 0x02, 0x00), _ep(0x81, 0x05, 192, 1)]


# grupos de IF por config (la config 2 depende de f_uac1; ver setup_gadget)
CONFIG_GROUPS = {1: [g_ptp], 3: [g_ptp, g_amd], 4: [g_ptp, g_amd, g_eth]}


def build_ffs_descs(groups):
    """Blob FunctionFS v2 (magic 3, flags 0xC3) con sets FS + HS."""
    def build(hs):
        chunks, n = [], 0
        for g in groups:
            cs = g(n, hs)
            chunks += cs
            # R6: solo las IF con alt=0 consumen bInterfaceNumber (los alt!=0
            # comparten el numero de la IF base)
            n += sum(1 for c in cs if c[1] == 0x04 and c[3] == 0)
        return chunks
    fs, hs = build(False), build(True)
    fsb, hsb = b"".join(fs), b"".join(hs)
    total = 20 + len(fsb) + len(hsb)
    return struct.pack("<IIIII", FFS_DESC_MAGIC, total, FFS_FLAGS,
                       len(fs), len(hs)) + fsb + hsb


def build_ffs_strings(text="Apple USB Multiplexor"):
    """Bundle de strings FFS: 1 lang (0x0409) + 1 string; hace falta >=1 string
    para que la instancia llegue a ACTIVE (orangecar §1.4)."""
    s = text.encode() + b"\x00"
    return struct.pack("<IIII", FFS_STR_MAGIC, 16 + 2 + len(s), 1, 1) + \
        struct.pack("<H", 0x0409) + s


# ----------------------------------------------------------------------------
# Descubrimiento dinámico del par bulk AMD en cada instancia FFS (sin
# hardcodear índices): el nº de fichero ep (ep1..epN) sigue el orden de
# aparición de los descriptores de endpoint en el blob; la posición del par
# de g_amd se deriva del propio blob, y cada fichero se clasifica con el
# ioctl FUNCTIONFS_ENDPOINT_DESC (bulk = bmAttributes&3==2; IN/OUT por
# bEndpointAddress&0x80). Si el ioctl falla, fallback a los índices clásicos
# (FALLBACK_AMD_EP) que históricamente funcionaron en c3/c4.
# ----------------------------------------------------------------------------
def _classify_ep_desc(desc):
    """Desc (9 B) de FUNCTIONFS_ENDPOINT_DESC -> 'o'|'i'|None (solo bulk)."""
    if len(desc) < 4 or (desc[3] & 0x03) != 0x02:
        return None
    return "i" if desc[2] & 0x80 else "o"


def amd_ep_files(groups):
    """Índices (1-based, nº de fichero epN) del par bulk OUT/IN de la IF AMD
    según el orden de aparición en el blob (ep1..epN por aparición, regla del
    kernel f_fs). Recorre los chunks de cada grupo contando EPs; dentro de
    g_amd el primer EP es OUT y el segundo IN (blob declarado por nosotros).
    Devuelve (out_idx, in_idx) o (None, None) si el grupo no está."""
    idx, out_i, in_i = 1, None, None
    for g in groups:
        chunks = g(0, True)
        if g is g_amd:
            for c in chunks:
                if c[1] == 0x05:
                    if out_i is None:
                        out_i = idx
                    elif in_i is None:
                        in_i = idx
                    idx += 1
        else:
            idx += sum(1 for c in chunks if c[1] == 0x05)
    return out_i, in_i


def discover_amd_eps(open_ep, ep_desc, log, candidates, fallback=(4, 5)):
    """Abre y clasifica el par bulk AMD. open_ep(name)->fd; ep_desc(fd)->9 B
    (FUNCTIONFS_ENDPOINT_DESC) o lanza OSError; candidates: nombres de ep
    (p.ej. ('ep2','ep3')) derivados del blob. Devuelve (fd_out, fd_in) o
    (None, None).

    ep_desc=None -> confiar en el orden del blob (candidates[0]=OUT,
    candidates[1]=IN). OBLIGATORIO antes de bind del UDC: el ioctl
    FUNCTIONFS_ENDPOINT_DESC BLOQUEA en ffs_epfile_wait_ep hasta que el
    endpoint esta enabled (gadget configurado por el host) — llamarlo con el
    gadget sin bindear es un deadlock (bug de banco 13-dic).
    """
    if ep_desc is None:
        fds = []
        for name in candidates:
            try:
                fds.append(open_ep(name))
            except OSError:
                break
        if len(fds) == len(candidates):
            log.log("# par bulk AMD por posicion del blob "
                    f"(OUT={candidates[0]} IN={candidates[1]}, sin ioctl)")
            return fds[0], fds[1]
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass
        # cosmético 3: sin ep_desc no hay clasificacion posible — salir
        # limpio en vez de caer al bloque de ioctl (TypeError: None callable)
        return None, None
    got = {}
    for name in candidates:
        try:
            fd = open_ep(name)
        except OSError:
            break
        try:
            kind = _classify_ep_desc(ep_desc(fd))
        except OSError:
            kind = None
        if kind in ("o", "i") and kind not in got:
            got[kind] = fd
        else:
            try:
                os.close(fd)
            except OSError:
                pass
    if "o" in got and "i" in got:
        log.log(f"# par bulk AMD descubierto por descriptor "
                f"(OUT={candidates[0]} IN={candidates[1]} via ioctl)")
        return got["o"], got["i"]
    for fd in got.values():
        try:
            os.close(fd)
        except OSError:
            pass
    fo, fi = f"ep{fallback[0]}", f"ep{fallback[1]}"
    try:
        epo, epi = open_ep(fo), open_ep(fi)
    except OSError as e:
        log.log(f"# ERROR: par bulk AMD inaccesible (fallback {fo}/{fi}): {e}")
        return None, None
    log.log(f"# ioctl de ep no clasifico; AMD por fallback {fo}(OUT)/{fi}(IN)")
    return epo, epi


# ----------------------------------------------------------------------------
# P1: descubrimiento del endpoint INT IN del HID en la config 2 (el camino
# iAP2-sobre-HID de bajada). Mismo metodo que el par AMD: la posicion se
# deriva del propio blob (g_hid declara UN endpoint, interrupt IN 0x83) y el
# ioctl FUNCTIONFS_ENDPOINT_DESC lo verifica. Tolerante: sin HID no hay
# iAP2-sobre-HID, pero el bulk sigue intacto.
# ----------------------------------------------------------------------------
def _is_int_in(desc) -> bool:
    """Desc (blob chunk o ioctl 9 B): endpoint interrupt IN
    (bmAttributes&3==3 y bEndpointAddress&0x80)."""
    return len(desc) >= 4 and (desc[3] & 0x03) == 0x03 and bool(desc[2] & 0x80)


def hid_ep_files(groups):
    """Indice (1-based, fichero epN) del INT IN de g_hid segun el orden de
    aparicion en el blob (regla ep1..epN de f_fs). None si no hay g_hid."""
    idx, in_i = 1, None
    for g in groups:
        chunks = g(0, True)
        if g is g_hid:
            for c in chunks:
                if c[1] == 0x05:            # solo los EP consumen numeracion
                    if _is_int_in(c):
                        in_i = idx
                    idx += 1
        else:
            idx += sum(1 for c in chunks if c[1] == 0x05)
    return in_i


def discover_hid_in_ep(open_ep, ep_desc, log, ep_name):
    """Abre y clasifica el INT IN del HID. Devuelve fd o None (HID iAP2 off).

    ep_desc=None -> confiar en la posicion del blob (antes del bind del UDC
    el ioctl FUNCTIONFS_ENDPOINT_DESC bloquea en ffs_epfile_wait_ep — ver
    discover_amd_eps).
    """
    if not ep_name:
        log.log("# aviso: el blob no declara INT IN de HID; iAP2-sobre-HID OFF")
        return None
    try:
        fd = open_ep(ep_name)
    except OSError as e:
        log.log(f"# aviso: no se pudo abrir {ep_name} ({e}); iAP2-sobre-HID OFF")
        return None
    if ep_desc is None:
        log.log(f"# HID INT IN (iAP2-sobre-HID) por posicion del blob "
                f"({ep_name}, sin ioctl)")
        return fd
    try:
        if _is_int_in(ep_desc(fd)):
            log.log(f"# HID INT IN (iAP2-sobre-HID) descubierto "
                    f"por descriptor ({ep_name} via ioctl)")
            return fd
    except OSError:
        # sin ioctl: confio en la posicion del blob (nuestro blob declara ahi
        # justo el int IN de g_hid y nada mas)
        log.log(f"# ioctl no clasifico {ep_name}; confio en el blob "
                "-> HID INT IN")
        return fd
    try:
        os.close(fd)
    except OSError:
        pass
    log.log(f"# aviso: {ep_name} no es interrupt IN; iAP2-sobre-HID OFF")
    return None


def free_udc():
    base = "/sys/kernel/config/usb_gadget"
    for other in os.listdir(base) if os.path.isdir(base) else []:
        if f"{base}/{other}" == BASE:
            continue
        try:
            w(f"{base}/{other}/UDC", "")
        except OSError:
            pass


def unmount_all_ffs():
    """Desmonta TODAS las instancias functionfs del sistema (pueden quedar de
    ejecuciones anteriores del sniffer/responder con otros nombres)."""
    try:
        for line in open("/proc/mounts"):
            parts = line.split()
            if len(parts) >= 3 and parts[2] == "functionfs":
                os.system(f"umount {parts[1]} 2>/dev/null")
    except OSError:
        pass


def cleanup(log):
    # cosmético 5: orden orangecar gadget.rs — primero desligar el UDC,
    # LUEGO quitar symlinks y desmontar FFS
    stop_uac1_silence(log)    # opcion (b): kill limpio del keepalive de audio
    if os.path.isdir(BASE):
        try:
            w(f"{BASE}/UDC", "")
        except OSError:
            pass
        time.sleep(0.2)
    unmount_all_ffs()
    time.sleep(0.3)
    for cfg in range(1, 5):
        os.system(f"umount {FFS_MOUNT_PREFIX}-c{cfg} 2>/dev/null")
    if not os.path.isdir(BASE):
        return
    os.system(f"rm -f {BASE}/configs/c.*/ffs.* {BASE}/configs/c.*/uac1.* "
              f"{BASE}/configs/c.*/mass_storage.* 2>/dev/null")
    for _ in range(15):
        try:
            funcs = f"{BASE}/functions"
            for sub in os.listdir(funcs) if os.path.isdir(funcs) else []:
                os.rmdir(f"{funcs}/{sub}")
            for cfg in range(1, 5):
                os.system(f"rmdir {BASE}/configs/c.{cfg}/strings/0x409 "
                          f"{BASE}/configs/c.{cfg} 2>/dev/null")
            os.system(f"rmdir {BASE}/strings/0x409/pad {BASE}/strings/0x409 2>/dev/null")
            os.rmdir(BASE)
            # --msc-lun: rmmod limpio de usb_f_mass_storage ya sin instancias
            # (tolerante: si fallo, quedo cargado inerte, no rompe el proximo run)
            os.system(f"rmmod {MSC_MODULE} 2>/dev/null")
            return
        except OSError:
            time.sleep(1)
    os.system(f"rmmod {MSC_MODULE} 2>/dev/null")
    log.log("# aviso: no se pudo desmontar el gadget viejo del todo")


def setup_gadget(log, msc_lun=None):
    """Gadget iPhone REAL de 4 configs (variant 7 PLAN_COCHE, receta orangecar
    §1.2 hardware-proven): una instancia FunctionFS por config, f_uac1 para el
    audio de la config 2. La IF AMD FF/FE/02 (iAP2) vive en las configs 2
    (UAC1-kernel + HID + AMD, como un iPhone real), 3 y 4, con el par bulk
    localizado dinámicamente por descriptor en cada instancia.
    --msc-lun: añade mass_storage.usb0 a la config 2, enlazada SIEMPRE al
    FINAL (tras uac1 y ffs.c2) para NO alterar la numeración de interfaces
    que la HU ya conoce (el orden de los symlinks fija usb_interface_id)."""
    os.system("modprobe libcomposite 2>/dev/null; modprobe usb_f_fs 2>/dev/null")
    have_uac1 = ensure_uac1_module(log)   # P2: modprobe con params §2.4

    os.makedirs(f"{BASE}/strings/0x409", exist_ok=True)
    w(f"{BASE}/idVendor", "0x05AC")
    w(f"{BASE}/idProduct", "0x12A8")
    w(f"{BASE}/bcdUSB", "0x0200")
    w(f"{BASE}/bcdDevice", BCD_DEVICE)      # 0x0226: dump iPhone 11/12
    w(f"{BASE}/bDeviceClass", "0x00")
    w(f"{BASE}/bDeviceSubClass", "0x00")
    w(f"{BASE}/bDeviceProtocol", "0x00")
    w(f"{BASE}/strings/0x409/manufacturer", MANUFACTURER)
    w(f"{BASE}/strings/0x409/product", PRODUCT)
    w(f"{BASE}/strings/0x409/serialnumber", SERIAL)
    # string extra: empuja iConfiguration a indice 5, como un iPhone real
    os.makedirs(f"{BASE}/strings/0x409/pad", exist_ok=True)
    w(f"{BASE}/strings/0x409/pad/s", "Apple Mobile Device")

    for cfg, label in CONFIG_LABELS.items():
        os.makedirs(f"{BASE}/configs/c.{cfg}/strings/0x409", exist_ok=True)
        w(f"{BASE}/configs/c.{cfg}/strings/0x409/configuration", label)
        w(f"{BASE}/configs/c.{cfg}/bmAttributes", "0xC0")
        w(f"{BASE}/configs/c.{cfg}/MaxPower", "500")

    funcs = f"{BASE}/functions"
    os.makedirs(funcs, exist_ok=True)
    # nombre UNICO por ejecucion: esquiva instancias ffs zombies del kernel
    # (EBUSY invisible para listdir tras runs anteriores)
    stamp = int(time.time() * 10) % 10**7
    while os.path.exists(f"{funcs}/ffs.c1s{stamp}") and stamp < 10**7 - 1:
        stamp += 1

    # audio UAC1 de la config 2 via f_uac1 del kernel (orangecar: las IF 0/1
    # de audio con descriptores de clase conformes; FFS no puede con 0x24).
    # sesion5 §6: UN SOLO rate (44100) + feature unit con mute/volume y
    # min/max/res validos (UAC1_CFGFS_ATTRS). _try_w es tolerante por attr:
    # en un kernel sin p_volume_* queda sin FU (aviso arriba documentado).
    uac1 = None
    if have_uac1:
        try:
            uac1 = f"uac1.ios{stamp}"
            os.makedirs(f"{funcs}/{uac1}")
            conf = []
            for attr, val in UAC1_CFGFS_ATTRS:
                if _try_w(f"{funcs}/{uac1}/{attr}", val):
                    conf.append(f"{attr}={val}")
            for attr in UAC1_REQNUM_ATTRS:
                if _try_w(f"{funcs}/{uac1}/{attr}", "2"):
                    conf.append(f"{attr}=2")
                    break
            log.log("# f_uac1 configfs: " + " ".join(conf))
        except OSError as e:
            log.log(f"# aviso: f_uac1 no disponible ({e}); config 2 con audio FFS vacio")
            uac1 = None
    else:
        log.log("# aviso: modulo usb_f_uac1 no disponible; "
                "config 2 con audio FFS vacio")

    insts = {}
    # --msc-lun: crear la funcion mass_storage ANTES de los enlaces (para
    # enlazarla al final de c2). Con flag OFF: None, CERO cambios configfs.
    msc = setup_msc_function(log, funcs, msc_lun) if msc_lun else None
    for cfg in CONFIG_LABELS:
        inst = f"c{cfg}s{stamp}"
        if os.path.exists(f"{funcs}/ffs.{inst}"):
            log.log("ERROR: no hay nombre ffs libre")
            sys.exit(1)
        os.makedirs(f"{funcs}/ffs.{inst}")
        insts[cfg] = {"inst": inst, "label": CONFIG_LABELS[cfg],
                      "ep0": None, "epo": None, "epi": None, "epi_hid": None}
        # enlaces en orden = orden de IF en la config (uac1 antes del HID en c2)
        if cfg == 2 and uac1:
            os.symlink(f"{funcs}/{uac1}", f"{BASE}/configs/c.2/{uac1}")
        os.symlink(f"{funcs}/ffs.{inst}", f"{BASE}/configs/c.{cfg}/ffs.{inst}")
        # MSC ULTIMO en c2: las IFs 0..3 (uac1 0/1 + HID 2 + AMD 3) quedan
        # intactas y la IF 4 es la nueva bulk del MSC — la HU no la renumera.
        if cfg == 2 and msc:
            os.symlink(f"{funcs}/{msc}", f"{BASE}/configs/c.2/{msc}")

    # montar las 4 instancias ANTES de abrir ep0 (pitfall verificado del sniffer)
    for cfg, d in insts.items():
        mnt = f"{FFS_MOUNT_PREFIX}-c{cfg}"
        os.makedirs(mnt, exist_ok=True)
        if not os.path.ismount(mnt) and \
                os.system(f"mount -t functionfs {d['inst']} {mnt}") != 0:
            log.log(f"ERROR: no se pudo montar functionfs c{cfg}")
            sys.exit(1)

    # descriptores + strings a cada ep0 ANTES de ligar el UDC
    groups_by_cfg = dict(CONFIG_GROUPS)
    # config 2 ~iPhone real: audio (uac1 kernel o legacy FFS) + HID + AMD
    groups_by_cfg[2] = [g_hid, g_amd] if uac1 else [g_audio_legacy, g_hid, g_amd]
    for cfg, d in insts.items():
        d["ep0"] = fd = os.open(f"{FFS_MOUNT_PREFIX}-c{cfg}/ep0", os.O_RDWR)
        os.write(fd, build_ffs_descs(groups_by_cfg[cfg]))
        os.write(fd, build_ffs_strings())
    time.sleep(0.3)
    for cfg, d in insts.items():
        if open(f"{funcs}/ffs.{d['inst']}/ready").read().strip() != "1":
            log.log(f"ERROR: ffs c{cfg} no paso a ready")
            sys.exit(1)

    # IF AMD de las configs 2/3/4: par bulk localizado DINAMICAMENTE (posición
    # derivada del blob + clasificación bulk OUT/IN via FUNCTIONFS_ENDPOINT_DESC,
    # con fallback a los índices clásicos ep4/ep5 — o ep2/ep3 en c2 — si el
    # ioctl falla)
    for cfg in IAP_CFGS:
        mnt = f"{FFS_MOUNT_PREFIX}-c{cfg}"
        co, ci = amd_ep_files(groups_by_cfg[cfg])

        def open_ep(name, _mnt=mnt):
            # O_NONBLOCK obligatorio: los ep FFS BLOQUEAN en read/ioctl hasta
            # que el endpoint esta enabled (gadget configurado); sin host,
            # os.read se cuelga en ffs_epfile_wait_ep (bug de banco 13-dic).
            return os.open(f"{_mnt}/{name}", os.O_RDWR | os.O_NONBLOCK)

        def ep_desc(fd):
            buf = bytearray(9)
            fcntl.ioctl(fd, FFS_IOC_ENDPOINT_DESC, buf, True)
            return bytes(buf)

        insts[cfg]["epo"], insts[cfg]["epi"] = discover_amd_eps(
            open_ep, None, log, (f"ep{co}", f"ep{ci}"),
            FALLBACK_AMD_EP[cfg])
        if insts[cfg]["epo"] is None:
            log.log(f"ERROR: sin par bulk AMD en c{cfg}")
            sys.exit(1)

    # P1: INT IN del HID en c2 (el camino de subida iAP2-sobre-HID): fichero
    # ep derivado del blob (con uac1 kernel es el PRIMER ep FFS; en el
    # fallback legacy es el segundo tras el isoc de audio) y verificado con
    # el ioctl de descriptor. Tolerante: si falta, iAP2 solo por bulk.
    hid_idx = hid_ep_files(groups_by_cfg[2])
    mnt2 = f"{FFS_MOUNT_PREFIX}-c2"

    def open_ep_hid(name, _mnt=mnt2):
        return os.open(f"{_mnt}/{name}", os.O_RDWR | os.O_NONBLOCK)

    def ep_desc_hid(fd):
        buf = bytearray(9)
        fcntl.ioctl(fd, FFS_IOC_ENDPOINT_DESC, buf, True)
        return bytes(buf)

    insts[2]["epi_hid"] = discover_hid_in_ep(
        open_ep_hid, None, log, f"ep{hid_idx}" if hid_idx else None)

    udcs = sorted(os.listdir("/sys/class/udc"))
    if not udcs:
        log.log("ERROR: no hay UDC")
        sys.exit(1)
    # P5: los EPs IN (bulk epi y INT IN del HID) con O_NONBLOCK + escrituras
    # tolerantes a EAGAIN (_write_nb) — un os.write() bloqueante antes de que
    # el host haga poll del IN dejaria ep0 desatendido indefinidamente.
    for cfg in IAP_CFGS:
        for key in ("epi", "epi_hid"):
            fd = insts[cfg].get(key)
            if fd is not None:
                fcntl.fcntl(fd, fcntl.F_SETFL,
                            fcntl.fcntl(fd, fcntl.F_GETFL) | os.O_NONBLOCK)
    w(f"{BASE}/UDC", udcs[0])
    log.log(f"# gadget iPhone 4-configs ligado a {udcs[0]}: {MANUFACTURER} {PRODUCT} "
            f"05ac:12a8 bcdDevice {BCD_DEVICE}; configs: "
            + ", ".join(f"c{c}='{CONFIG_LABELS[c]}'" for c in sorted(CONFIG_LABELS))
            + (f"; MSC LUN{MSC_LUN}={msc_lun} en c2 ({msc})" if msc else ""))
    return insts


# ----------------------------------------------------------------------------
# Bucle principal
# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default="logs")
    ap.add_argument("--sim", metavar="HOST:PORT", help="transporte TCP contra fake_hu.py")
    ap.add_argument("--rounds", type=int, default=0, help="0 = infinitas")
    ap.add_argument("--pause", type=float, default=5.0, help="pausa entre rondas (s)")
    ap.add_argument("--proactive", action="store_true",
                    help="B3: enviar DETECT/SYN proactivos tras ENABLE sin "
                         "esperar al host (experimentacion; por defecto en rol "
                         "Device se espera el DETECT del host)")
    gp = ap.add_mutually_exclusive_group()
    gp.add_argument("--carplay-no", dest="carplay", action="store_const",
                    const="no",
                    help="respuesta a la pregunta vendor C0 53 ('tienes "
                         "CarPlay?') = 00 00 00 00: iPhone real en modo iPod. "
                         "Es el VALOR POR DEFECTO: evita que la HU dispare el "
                         "flujo CarPlay/role-switch que el responder no puede "
                         "cumplir (informe §2.4/P3)")
    gp.add_argument("--carplay-yes", dest="carplay", action="store_const",
                    const="yes",
                    help="respuesta a C0 53 = 01 00 00 00: publicita CarPlay "
                         "(comportamiento pre-13-dic; solo para probar si la "
                         "HU solo despierta con capacidad declarada)")
    ap.add_argument("--eap-probe", action="store_true",
                    help="eap_analisis §2.2: espera 3 s post-auth y recorre "
                         "0xEA00 -> escucha 8 s -> 0xEA01 -> pausa 1.5 s por "
                         "cada protocolo EAP anunciado (ea_sids 0x0001/2/3)")
    ap.add_argument("--eap-hold", metavar="HEX_PROTO_ID", default=None,
                    help="abre UN protocolo EAP (p.ej. 0x22) con ea_sid=0x0001 "
                         "y lo mantiene indefinidamente para navegar menus de "
                         "la HU con el canal vivo")
    ap.add_argument("--eap-send", metavar="HEXFRAME", default=None,
                    help="INYECTAR activamente (build #8): frame de app en "
                         "hex (p.ej. '00A50B01...') enviado por la sesion de "
                         "enlace EA (0x0C) tras cada EA00 del barrido "
                         "--eap-probe (o del --eap-hold); la reaccion de la HU "
                         "queda en el log (EA<) y en su DLT. Implica barrido "
                         "si no se da --eap-hold")
    ap.add_argument("--msc-lun", metavar="FICHERO", default=None,
                    help="(OPCIONAL, default OFF) imagen p.ej. "
                         "toyo_ntfs.img como LUN0 de una funcion "
                         "mass_storage.usb0 añadida al FINAL de la config 2 "
                         "(tras uac1/ffs.c2, para no renumerar las IFs que la "
                         "HU ya conoce): prueba la llave composite f1, soft_vup viendo "
                         "el stick con la sesion iPod activa. La imagen debe "
                         "estar DESMONTADA de la Pi (la HU la monta como medio)")
    args = ap.parse_args()
    carplay_cap = CARPLAY_CAP_YES if args.carplay == "yes" else CARPLAY_CAP_NO
    eap_hold = None
    if args.eap_hold is not None:
        eap_hold = int(args.eap_hold, 16)
        if eap_hold == 0:
            ap.error("--eap-hold 0x0000 prohibido (ea_sid/proto 0 reservado)")
    eap_send = None
    if args.eap_send is not None:
        try:
            eap_send = bytes.fromhex(args.eap_send.replace(" ", ""))
        except ValueError:
            ap.error(f"--eap-send '{args.eap_send}': hex invalido")
        if not eap_send:
            ap.error("--eap-send: frame vacio")
        if eap_hold is None:
            args.eap_probe = True   # inyeccion implica barrido salvo --eap-hold

    log = Logger(args.logs)
    log.log(f"# ep0 C0 53 -> {carplay_cap.hex()} "
            f"({'--carplay-yes' if args.carplay == 'yes' else '--carplay-no (default iPod limpio)'})")

    if args.sim:
        host, port = args.sim.split(":")
        tr = SimTransport(host, int(port))
    else:
        cleanup(log)
        time.sleep(0.5)
        free_udc()
        time.sleep(0.5)
        insts = setup_gadget(log, msc_lun=args.msc_lun)
        tr = FfsTransport(insts, log, carplay_cap=carplay_cap)

    rnd = 0
    try:
        while args.rounds == 0 or rnd < args.rounds:
            rnd += 1
            log.log(f"===== ronda {rnd} =====")
            try:
                run_round(tr, log, proactive=(True if args.proactive else None),
                          eap_probe=args.eap_probe, eap_hold=eap_hold,
                          eap_send=eap_send)
            except LinkResetError as e:
                # C2: un RST resetea SOLO el link — sin rearmar el gadget
                log.log(f"# RST del peer ({e}) — link reseteado, sin tocar el gadget")
            except ConnectionError as e:
                log.log(f"# enlace caido: {e} — rearmando gadget en 2 s")
                time.sleep(2)
                if not args.sim:
                    try:
                        tr.close()
                    except OSError:
                        pass
                    cleanup(log)
                    time.sleep(0.5)
                    free_udc()
                    time.sleep(0.5)
                    # opcion (b): NINGUN sys.exit (p.ej. "no hay nombre ffs
                    # libre" si el rearme choca con el SUSPEND/DISABLE de la
                    # HU) puede matar el proceso — rearmar con reintentos.
                    while True:
                        try:
                            insts = setup_gadget(log, msc_lun=args.msc_lun)
                            tr = FfsTransport(insts, log, carplay_cap=carplay_cap)
                            break
                        except SystemExit as se:
                            log.log(f"# rearm fallo (sys.exit {se.code}) — "
                                    "reintento en 5 s (escucha eterna, "
                                    "proceso vivo)")
                            time.sleep(5)
            except TimeoutError as e:
                log.log(f"# timeout: {e}")
            if args.rounds == 0 or rnd < args.rounds:
                # R4: atender ep0 durante la pausa entre rondas
                end = time.time() + args.pause
                while time.time() < end:
                    if isinstance(tr, FfsTransport):
                        tr.read(0.2)
                    else:
                        time.sleep(min(0.2, end - time.time()))
                        break
    except KeyboardInterrupt:
        log.log("# Ctrl-C")
    finally:
        tr.close()
        if not args.sim:
            cleanup(log)
    return 0


def run_round(tr, log, proactive=None, eap_probe=False, eap_hold=None,
              eap_send=None):
    link = Link(tr, log, proactive=proactive)
    if not link.negotiate():
        log.log("# negociacion fallida (HU muda) — ver PLAN_COCHE.md variantes")
        return
    sess = DeviceSession(link, log)
    if not sess.identify():
        log.log("# identificacion no completada")
    else:
        log.log("# identificacion OK")
        try:
            sess.authenticate()
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# auth abortada: {e}")
        try:
            sess.post_auth_burst()
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# post-auth burst abortado: {e}")
    if eap_probe or eap_hold is not None:
        try:
            _eap_phase(sess, log, eap_probe=eap_probe, eap_hold=eap_hold,
                       eap_send=eap_send)
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# fase EAP abortada: {e}")
            return
    # fase escucha: loguear todo lo que venga, para siempre
    log.log("# en escucha pasiva (log de todo el trafico entrante)...")
    asm = ControlAssembler()
    while True:
        # opcion (b): escucha ETERNA. Cualquier fallo de TX/transporte con el
        # bus en SUSPEND/DISABLE (la HU aparca el iPod ~10 s tras post-auth)
        # se loguea y se SIGUE. Solo ENODEV real (VBUS fuera, marcado por
        # FfsTransport en vbus_gone) cierra la ronda (main rearma el gadget).
        try:
            # eap_analisis §2.1 (PRIORIDAD MAXIMA): drenar link.pending ANTES
            # de _pump. Los paquetes de pending ya fueron ACKeados por
            # send_data(): NO re-ACKear ni descartarlos por pkt.seq == link.ack.
            from_pending = False
            if link.pending:
                pkt = link.pending.pop(0)
                from_pending = True
                log.log(f"# drenando pending: {repr(pkt)} (seq ya ACKeado)")
            elif isinstance(tr, FfsTransport):
                # C1: TODO el trafico pasa por _pump (resync del padding 0x00
                # y manejo de RST/DETECT/SYN), no por decode directo del rxbuf.
                pkt = link._pump(0.3)
                if pkt is None:
                    continue
            else:
                pkt = link.recv(10.0)
                if pkt is None:
                    continue
            if pkt.ptype == PT_DETECT:
                link._echo_detects(pkt)   # R1: unico eco, nunca el eco del eco
                continue
            if pkt.ptype == PT_RST:
                log.log("# HU mando RST — reset de SOLO el link (C2)")
                raise LinkResetError("RST del peer en escucha pasiva")
            if pkt.ptype in (PT_SYN, PT_SYNACK):
                log.log("# el peer re-negocia en la fase pasiva — reiniciando link")
                raise LinkResetError("renegociacion en escucha pasiva")
            if not pkt.payload:
                continue
            _passive_process(link, tr, sess, asm, pkt, from_pending, log)
        except ConnectionError as e:
            if getattr(tr, "vbus_gone", False):
                raise                       # VBUS de verdad fuera: cerrar ronda
            log.log(f"# TX fallo con el bus SUSPENDido/DISABLEado "
                    f"(HU aparco el iPod): {e} — escucha ETERNA, sigo")
        except (TimeoutError, OSError, ValueError) as e:
            log.log(f"# escucha: error de iteracion ({type(e).__name__}: {e}) "
                    "descartado — sigo")


def _passive_process(link, tr, sess, asm, pkt, from_pending, log):
    """Una iteracion de la escucha pasiva (ACK + dump + respuestas). Puede
    lanzar ConnectionError/TimeoutError si el TX falla con el bus en
    SUSPEND/DISABLE (HU aparca el iPod): el llamador lo loguea y sigue
    (escucha ETERNA) salvo que sea VBUS fuera de verdad."""
    # ACK del DATA entrante (semantica de recv, con dedupe R3) — salvo
    # que venga de pending (ya ACKeado por send_data)
    if not from_pending and pkt.ptype in (PT_ACK, 0x00):
        if pkt.seq == (link.ack + 1) & 0xFF:
            link.ack = pkt.seq
        elif pkt.seq == link.ack:
            link.send_ack_only()      # duplicado
            return
        link.send_ack_only()
    # eap_analisis §2.2: volcado completo de sesiones no-Control
    if pkt.session != link.ctrl_session:
        _dump_nonctrl_session(link, pkt)
        return
    asm.push(pkt.payload)
    for msg_id, params in asm.drain():
        log.log(f"# <= {MSG_NAMES.get(msg_id, hex(msg_id))} "
                f"params={[(hex(p), d[:40].hex()) for p, d in params]}")
        # C6: responder a las suscripciones post-auth de la HU
        for rid, rparams in subscription_replies(msg_id, params):
            sess._send_ctl(rid, rparams)


def _dump_nonctrl_session(link, pkt):
    """eap_analisis §2.2: hexdump SIN truncar de sesiones EA (0x0C) y FT (0x0B)."""
    if pkt.session == link.ea_link_session and len(pkt.payload) >= 2:
        ea_sid = struct.unpack(">H", pkt.payload[:2])[0]
        app = pkt.payload[2:]
        ascii_ = "".join(c if 32 <= ord(c) < 127 else "." for c in
                         app.decode("utf-8", "replace"))
        link.log.hex("EA<", app, f"link_sess={pkt.session:02x} "
                     f"ea_sid={ea_sid:#06x} ascii={ascii_!r}")
    elif pkt.session == link.ft_session and len(pkt.payload) >= 2:
        ft_id, op = pkt.payload[0], pkt.payload[1]
        link.log.hex("FT<", pkt.payload, f"link_sess={pkt.session:02x} "
                     f"ft_id={ft_id} op={op}")
    else:
        link.log.hex("SES<", pkt.payload, f"sesion no-Control desconocida "
                     f"sess={pkt.session:02x}")


def _eap_listen(sess, seconds, tag):
    """Bucle de escucha EAP: atiende pending + Control + EA/FT, loguea todo."""
    link = sess.link
    end = time.time() + seconds
    while time.time() < end:
        if link.pending:
            pkt = link.pending.pop(0)
        else:
            pkt = link._pump(0.3)
            if pkt is None:
                continue
            if pkt.ptype in (PT_ACK, 0x00) and pkt.payload:
                # ACK del DATA entrante (semantica de recv, con dedupe R3)
                if pkt.seq == (link.ack + 1) & 0xFF:
                    link.ack = pkt.seq
                elif pkt.seq == link.ack:
                    link.send_ack_only()   # duplicado
                    continue
                link.send_ack_only()
        if pkt.ptype == PT_RST:
            raise LinkResetError("RST durante escucha EAP")
        if pkt.ptype in (PT_SYN, PT_SYNACK):
            raise LinkResetError("renegociacion durante escucha EAP")
        if not pkt.payload:
            continue
        # opcion (b): escucha ETERNA tambien en EAP — un fallo de TX con el
        # bus en SUSPEND/DISABLE (HU aparca) se loguea y se sigue; solo
        # ENODEV real (VBUS fuera) sale.
        try:
            if pkt.session != link.ctrl_session:
                _dump_nonctrl_session(link, pkt)
                continue
            sess.asm.push(pkt.payload)
            for msg_id, params in sess.asm.drain():
                sess.log.log(f"# [EAP {tag}] <= {MSG_NAMES.get(msg_id, hex(msg_id))} "
                             f"params={[(hex(p), d[:40].hex()) for p, d in params]}")
                for rid, rparams in subscription_replies(msg_id, params):
                    sess._send_ctl(rid, rparams)
        except ConnectionError as e:
            if getattr(link.tr, "vbus_gone", False):
                raise
            sess.log.log(f"# TX fallo con el bus SUSPENDido/DISABLEado "
                         f"(HU aparco): {e} — escucha EAP ETERNA, sigo")
        except (TimeoutError, OSError, ValueError) as e:
            sess.log.log(f"# escucha EAP: error de iteracion "
                         f"({type(e).__name__}: {e}) descartado — sigo")


def _eap_send_frame(sess, log, ea_sid, data):
    """Build #8: inyeccion activa del primer frame de app por la sesion de
    enlace EA (0x0C). La reaccion de la HU (si la hay) la loguea la escucha
    como EA< y ademas queda en el DLT de la HU (iap2_service enruta el
    datagrama a la app del protocolo)."""
    log.log(f"# EA> INYECCION ea_sid={ea_sid:#06x} {len(data)}B: {data.hex()}")
    try:
        sess.send_ea_data(ea_sid, data)
        log.log("# EA> datagrama enviado por 0x0C (ACK del link en el log)")
    except (TimeoutError, ConnectionError, LinkResetError) as e:
        log.log(f"# EA> INYECCION fallo: {type(e).__name__}: {e} — sigo")


def _eap_phase(sess, log, eap_probe=False, eap_hold=None, eap_send=None):
    """eap_analisis §2.2: --eap-probe (barrido secuencial) y --eap-hold;
    build #8: --eap-send inyecta <data> tras cada EA00."""
    if not sess.ea_protocols:
        log.log("# sin protocolos EAP anunciados por la HU (param 0x000A)")
        return
    if sess.link.ea_link_session is None:
        log.log("# aviso: el SYN del peer no declara sesion EA (tipo 2); "
                "los datos de aplicacion no podran salir por link")
    # espera inicial: dejar que la HU estabilice (suscripciones post-auth)
    log.log(f"# EAP: espera post-auth de 3.0 s (drenando pending)")
    _eap_listen(sess, 3.0, "warmup")
    if eap_hold is not None:
        proto_id = eap_hold
        entry = next((p for p in sess.ea_protocols if p[0] == proto_id), None)
        name = entry[1] if entry else "?"
        log.log(f"# EAP hold: abriendo proto {proto_id:#04x} ({name}) "
                "indefinidamente")
        sess.start_ea(proto_id, 0x0001)
        if eap_send is not None:
            _eap_send_frame(sess, log, 0x0001, eap_send)
        _eap_listen(sess, 1e9, "hold")
        return
    # --eap-probe: barrido secuencial con ea_sids 0x0001/2/3 (nunca 0x0000)
    for i, (proto_id, name, _ma, _nt) in enumerate(sess.ea_protocols):
        ea_sid = i + 1                    # 0x0001, 0x0002, 0x0003...
        log.log(f"# EAP probe: EA00 proto={proto_id:#04x} ({name}) "
                f"ea_sid={ea_sid:#06x}")
        try:
            sess.start_ea(proto_id, ea_sid)
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# EA00 fallo para {name}: {e}")
            continue
        if eap_send is not None:
            _eap_send_frame(sess, log, ea_sid, eap_send)
        _eap_listen(sess, 8.0, f"probe {name}")
        try:
            sess.stop_ea(ea_sid)
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# EA01 fallo para {name}: {e}")
        time.sleep(1.5)
    log.log("# EAP probe terminado para todos los protocolos anunciados")


if __name__ == "__main__":
    sys.exit(main())
