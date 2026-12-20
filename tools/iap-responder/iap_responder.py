#!/usr/bin/env python3
"""iAP2 responder/initiator — DEVICE side (iPhone role) against the GR86 Denso CP1 HU.

The HU (IpodSvc Denso) enumerates our gadget 05AC:12A8 but does NOT speak first:
iAP2 sessions are initiated by the device. This script configures the gadget of the
"iPhone real" with 4 configs (PTP / audio+HID / PTP+AMD / AMD+Ethernet, variant 7
of PLAN_COCHE, orangecar recipe §1.2 hardware-proven), STARTS the link
layer iAP2 (DETECT/SYN -> SYN|ACK -> ACK), opens the Control session and sends
StartIdentification -> IdentificationAccepted -> auth (0xAA00/02/05) -> burst
post-auth (4E09/4E0A/4E0B), LOGGING byte by byte everything the HU replies.

Format source: usenocturne/iap2-rs (src/packet.rs, src/link.rs,
src/session/control.rs) + sbuysse/orangecar docs/protocol.md (real capture
byte-level against an HU). Rule: if orangecar and iap2-rs disagree, iap2-rs wins.

iAP2 transport: AMD bulk (configs 2/3/4) AND, in config 2, iAP2-over-HID:
SET_REPORT (0x21 0x09) via ep0 -> rxbuf; each packet goes out framed by the
INT IN 0x83 (tx). Report format, link bits and input report table
copied from podbox firmware/usbstack/usb_iap2.c (tested against real
cars). Active path = the one that first receives host traffic; in c2 the
TX default is HID (what real iPhones do).

Flags:
  --carplay-no  (DEFAULT) answer the vendor question C0 53 with
                00 00 00 00 (real iPhone in iPod mode; the HU does not trigger the
                CarPlay/role-switch flow we cannot fulfill)
  --carplay-yes answer C0 53 with 01 00 00 00 (old behavior)

Modos:
  (default)  gadget FunctionFS real (root, dtoverlay=dwc2,dr_mode=peripheral)
  --sim HOST:PORT  TCP transport against fake_hu.py (test without hardware)

Usage on the Pi:  sudo python3 iap_responder.py --logs logs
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
# USB gadget (copied and adapted from iap_sniff.py, verified live on Dec 12)
# ----------------------------------------------------------------------------
GADGET_NAME = "iap-sniff"          # same name: reuses the gadget already known by the HU
BASE = f"/sys/kernel/config/usb_gadget/{GADGET_NAME}"
MANUFACTURER = "Apple Inc."
PRODUCT = "iPhone"
SERIAL = "H04SNIFF0000001"         # fake on purpose: do NOT use a real serial

SYN_TIMEOUT_S = 3.0                # wait for SYN|ACK before retrying SYN
SYN_RETRIES = 10                    # ~30 s of persistence per round
ID_TIMEOUT_S = 8.0                  # identification budget
RETX_TIMEOUT_S = 1.0                # DATA retransmit without ACK
RETX_MAX = 10
READ_TIMEOUT_S = 1.0

CTRL_SESSION = 0x01                # Control session (table of our SYN)
# B3: listen window for the host DETECT/SYN after ENABLE (Device role).
DEVICE_DETECT_WAIT_S = 12.0       # ~10-15 s; then ONE proactive attempt

# ----------------------------------------------------------------------------
# Gadget "iPhone real": 4 configs (variant 7 of PLAN_COCHE, orangecar
# recipe §1.2/§1.4 hardware-proven against an HU). Architecture: configfs with ONE
# FunctionFS instance PER CONFIG (ffs.c1..c4) — the FFS blob can only declare
# interfaces, not full configs; f_uac1 (kernel) provides audio IFs 0/1 of
# config 2. The AMD IF FF/FE/02 (iAP2 bulk, same ep fds ep0/bulkOUT/bulkIN)
# lives in configs 2 (alongside UAC1+HID, like a REAL iPhone — the Denso HU
# picks c2 and its iPod app requires the iAP2 IF INSIDE), 3 and 4; the transport follows
# FFS ENABLE/DISABLE events to know which config the HU picked and log it.
# ------------------------------------------------------------------------------
BCD_DEVICE = "0x0226"              # dump LSUSB iPhone 11/12 (target)
FFS_MOUNT_PREFIX = "/dev/ffs-iap"   # instances at f"{FFS_MOUNT_PREFIX}-cN"
FFS_DESC_MAGIC = 3                  # FunctionFS v2
FFS_STR_MAGIC = 2
FFS_FLAGS = 0xC3                    # HAS_FS|HAS_HS|ALL_CTRL_RECIP|CONFIG0_SETUP
IAP_CFGS = (2, 3, 4)                # configs carrying the AMD IF FF/FE/02
# Fallback ep files if the discovery ioctl fails: indexes per
# the FFS blob layout of each config (c2: HID int + AMD bulk -> ep2/ep3;
# c3/c4: 3 PTP eps + AMD -> ep4/ep5).
FALLBACK_AMD_EP = {2: (2, 3), 3: (4, 5), 4: (4, 5)}
# FUNCTIONFS_ENDPOINT_DESC = _IOR('g', 130, struct usb_endpoint_descriptor):
# copies 9 B (bLength bDescType bEndpointAddress bmAttributes wMaxPacketSize(2)
# bInterval bRefresh bSynchAddress); we care about bEndpointAddress (offset 2,
# bit 0x80 = IN) and bmAttributes (offset 3, bits 0-1: 2 = bulk).
FFS_IOC_ENDPOINT_DESC = 0x80096782
CONFIG_LABELS = {1: "PTP", 2: "iPod USB Interface",
                 3: "PTP + Apple Mobile Device",
                 4: "PTP + Apple Mobile Device + Apple USB Ethernet"}

# HID report descriptor of a real iPhone (used by config 2).
# Copied byte by byte from orangecar carplay/src/usb/ffs.rs (HID_REPORT), which in turn
# read it from a commercial adapter in iPhone mode (05ac:12a8): 12 reports
# Input ids 0x01..0x0c (5..767 B) and 9 Output ids 0x0d..0x15 (5..255 B), page
# vendor 0xFF00 — the iAP2-over-HID transport of iPod mode.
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
    raise ValueError(f"HID_REPORT corrupt: {len(HID_REPORT)} B (must be 208)")


# ----------------------------------------------------------------------------
# iAP2-over-HID (config 2) — report format copied from podbox
# firmware/usbstack/usb_iap2.c + iap/libiap/spec/hid.h (struct IAPHIDReport,
# link control bits and in_hs table; firmware tested against real Mazda CX-5,
# Lexus RX and Golf VII). Each report —via the INT IN (device->host) or
# via the data stage of a SET_REPORT class (0x21/0x09) (host->device)— carries:
#   [report_id][link_control][data up to the declared length, 00 padding]
# link_control: bit0 Continue (continues previous packet), bit1 MoreToFollow.
# ----------------------------------------------------------------------------
HID_LINK_CONT = 0x01
HID_LINK_MORE = 0x02

# Input reports (device->host) like the in_hs table of podbox usb_iap2.c:
# (report_id, bytes from report_id inclusive of link_control). They match the
# first 7 Input reports of the HID_REPORT above (5,9,13,17,25,49,95 B).
HID_IN_SIZES_HS = ((0x01, 0x05), (0x02, 0x09), (0x03, 0x0D), (0x04, 0x11),
                   (0x05, 0x19), (0x06, 0x31), (0x07, 0x5F))

# Answers to the vendor question C0 53 ("tienes CarPlay?" / "do you have CarPlay?"):
# podbox observed: a REAL iPhone answers four zeros to a car in mode
# iPod; orangecar uses 01 00 00 00 to force the host CarPlay flow.
CARPLAY_CAP_NO = b"\x00\x00\x00\x00"   # clean iPod mode (P3, DEFAULT)
CARPLAY_CAP_YES = b"\x01\x00\x00\x00"  # advertises CarPlay (previous behavior)


def hid_tx_frames(packet: bytes, table=HID_IN_SIZES_HS):
    """Splits a link packet into HID reports, replicating send_next() of
    podbox usb_iap2.c: the smallest report that contains it (size >= n+1
    due to the link_control byte); if none fits, parts by the largest.
    link_control: Continue from the 2nd report on, MoreToFollow on all
    but the last. Zero padding up to the declared length."""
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
    """Reassembles SET_REPORT data stages into link packets. Podbox
    (usb_iap2_report) reads them as [report_id][link_control][data]. There are
    hosts that omit the report_id of the stage (it already goes in wValue); at packet
    start (Continue bit clean) the strip is fixed where FF 5A
    or FF 55 appears (B4: the DETECT FF 55 02 00 EE 10 must not be amputated) and is
    kept for continuation reports."""

    def __init__(self):
        self.strip = 2
        self.more = False   # the previous report declared MoreToFollow

    def feed(self, report: bytes) -> bytes:
        if len(report) < 2:
            return b""
        # cosmetic 2: the Continue bit rules BEFORE looking for sync, but ONLY
        # if the PREVIOUS report declared MoreToFollow (otherwise the sync byte
        # 0xFF (which has bit 0x01) would trigger a false CONT).
        if self.more and self.strip in (1, 2) and \
                (report[self.strip - 1] & HID_LINK_CONT):
            out = report[self.strip:]
            self.more = bool(report[self.strip - 1] & HID_LINK_MORE)
            return out
        if report[2:4] in (b"\xff\x5a", b"\xff\x55"):
            self.strip = 2              # layout podbox: [id][ctl][FF 5A/55 ...]
            out = report[2:]
        elif report[:2] in (b"\xff\x5a", b"\xff\x55"):
            self.strip = 0              # raw packet without prefixes (sticky)
            out = report
        elif report[1:3] in (b"\xff\x5a", b"\xff\x55") and report[0] <= 0x03:
            self.strip = 1              # [id][FF 5A/55 ...] or [ctl][FF 5A/55 ...]
            out = report[1:]
        elif self.strip in (1, 2):
            # no visible sync: the Continue bit goes after the report_id (or in byte
            # 0 if the host sends no report_id); no CONT = new start
            if not (report[self.strip - 1] & HID_LINK_CONT):
                self.strip = 2          # start without sync: podbox default
            out = report[self.strip:]
        else:
            out = report[self.strip:]
        lc = report[self.strip - 1] if len(report) > self.strip - 1 else 0
        self.more = bool(lc & HID_LINK_MORE)
        return out


def ep0_in_reply(bm, req, wv, wi, wl, carplay_cap=CARPLAY_CAP_NO):
    """PURE table of answers to IN setups via ep0 (orangecar recipe §1.5 +
    GET_REPORT->zeros from podbox). Returns (bytes|None, note); None = stall."""
    if bm == 0x81 and req == 0x06 and (wv >> 8) == 0x22:
        return HID_REPORT[:wl], "descriptor HID report (208 B)"
    if bm == 0xA1 and req == 0x01:
        return b"\x00" * min(wl, 4096), "HID GET_REPORT -> zeros"
    if bm == 0xC0 and req == 0x53:
        return carplay_cap[:wl], f"CarPlay capability -> {carplay_cap[:wl].hex()}"
    if bm == 0xC0 and req == 0x45:
        return b"\x01"[:wl], "usbmuxd GET_MODE -> 01"
    return None, "unknown IN -> stall"


# ----------------------------------------------------------------------------
# iAP2 framing (link layer) — exact semantics of iap2-rs/src/packet.rs
# ----------------------------------------------------------------------------
SYNC = b"\xff\x5a"
HDR_LEN = 9
# C2: RST is bit 4 (0x10) — PT_RST=0xA0 came from the inherited iap2-rs bug.
# EAK arrives as ACK|EAK = 0x60; compare by bit 0x20 (EAK_BIT).
PT_SYN, PT_SYNACK, PT_ACK, PT_RST = 0x80, 0xC0, 0x40, 0x10
PT_EAK, EAK_BIT = 0x60, 0x20
PT_SUSPEND, PT_SUSPACK, PT_DETECT = 0xE0, 0xF0, 0xEE
# R8: maximum admissible frame length (negotiated maxRecvLen 0x1000 + slack)
MAX_FRAME = HDR_LEN + 0x1000 + 1
# DETECT iAP2 = FF 55 02 00 EE 10 (same format as the iAP1 probe), ground
# truth in the three references: podbox probe[], orangecar IAP2_DETECT and
# iap2-rs iap1_check. The earlier FF 5A "detect" was junk: it does NOT exist.
IAP1_PROBE = bytes([0xFF, 0x55, 0x02, 0x00, 0xEE, 0x10])   # historical alias
DETECT_PKT = bytes([0xFF, 0x55, 0x02, 0x00, 0xEE, 0x10])


def cksum8(data: bytes) -> int:
    """8-bit two's complement checksum: sum(covered)+ck == 0 (mod 256)."""
    return (-sum(data)) & 0xFF


class LinkResetError(Exception):
    """Peer RST: reset of ONLY the link layer (does NOT rearm the USB gadget)."""


class Pkt:
    """iAP2 link layer packet (FF 5A ...)."""

    def __init__(self, ctrl=0, seq=0, ack=0, session=0, payload=b""):
        self.ctrl, self.seq, self.ack = ctrl, seq, ack
        self.session, self.payload = session, payload

    @property
    def ptype(self) -> int:
        # B1: 0xEE (DETECT) must NOT be masked with 0xF0 (would give 0xE0=SLP);
        # iap2-rs packet.rs checks value == 0xEE before & 0xF0.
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
        """Returns (Pkt, consumed) or raises ValueError. Buf starts at FF 5A.
        R8: validates total and header checksum BEFORE waiting for more bytes
        (podbox usb_iap2.c L656-672: an FF 5A FF FF in junk must not leave
        the parser waiting for 65535 B)."""
        if len(buf) < 6 or buf[:2] != SYNC:
            raise ValueError("invalid sync")
        total = struct.unpack(">H", buf[2:4])[0]
        if total < 6 or total > MAX_FRAME:
            raise ValueError(f"total {total} out of range")
        ctrl = buf[4]
        if ctrl == PT_DETECT and total == 6:
            return Pkt(PT_DETECT, seq=buf[5]), 6
        if total < HDR_LEN:
            raise ValueError(f"total {total} < header")
        if len(buf) >= 9 and (sum(buf[:9]) & 0xFF) != 0:
            raise ValueError(f"header cksum bad: {sum(buf[:9]) & 0xFF:#x}")
        if len(buf) < total:
            raise ValueError(f"incomplete: want {total}, have {len(buf)}")
        pl_end = total - 1 if total > HDR_LEN else HDR_LEN
        payload = buf[HDR_LEN:pl_end]
        if payload and (sum(buf[HDR_LEN:total]) & 0xFF) != 0:
            raise ValueError(f"payload cksum bad: {sum(buf[HDR_LEN:total]) & 0xFF:#x}")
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
    """Link params table in iap2-rs style (spec: maxCumAcks <= maxOutstanding):
    ver=1, maxOutstanding=5, maxRecvLen=0x1000, retransmitTimeout=1500 ms,
    cumAckTimeout=73 ms, maxRetx=30, maxCumAcks=3, sessions:
      (ctrl_session, type 0 Control, v2) and (ft_session, type 1 FileTransfer, v1).
    """
    p = bytes([0x01, 0x05]) + struct.pack(">H", 0x1000) + struct.pack(">HH", 1500, 73)
    p += bytes([30, 3])
    p += bytes([ctrl_session, 0x00, 0x02, ft_session, 0x01, 0x01])
    return p


def counter_propose(syn_payload: bytes) -> bytes:
    """C4: mirror SYN|ACK of the peer SYN (orangecar link.rs L1414-1428):
    copies peer timings and session table (including EAP, type 2) and only
    adjusts OURS: maxOutstanding -> 0x7F and maxRecvLen -> 0xFFFF."""
    p = bytearray(syn_payload)
    if len(p) < 10:
        return bytes(p)      # too short: echo as-is rather than corrupt
    p[1] = 0x7F             # our max outstanding
    p[2:4] = b"\xff\xff"    # our max recv length
    return bytes(p)


def negotiated_retx_ms(syn_payload: bytes, default_ms: int) -> int:
    """R3: adopt the retransmitTimeout proposed by the peer in its SYN
    (bytes 4..5), like orangecar negotiated_retransmit_ms."""
    if len(syn_payload) < 6:
        return default_ms
    proposed = struct.unpack(">H", syn_payload[4:6])[0]
    if proposed == 0:
        return default_ms
    return max(20, min(proposed, 65535))


# ----------------------------------------------------------------------------
# Control session messages (40 40 LL LL MM MM params)
#    param: LL LL (len incl. these 4) II II data
# ----------------------------------------------------------------------------
def control_msg(msg_id: int, params=None) -> bytes:
    """params: list of (param_id, data)."""
    body = struct.pack(">H", msg_id)
    for pid, data in (params or []):
        body += struct.pack(">HH", 4 + len(data), pid) + data
    return b"\x40\x40" + struct.pack(">H", 4 + len(body)) + body


def parse_control(payload: bytes):
    """Returns (msg_id, [(param_id, data)...]) or None if it does not fit."""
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
    """iAP2 string: UTF-8 with NUL terminator."""
    return text.encode() + b"\x00"


# Relevant message IDs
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
             # eap_analisis §2.2: Apple catalog names (carplayd spec.rs)
             0x6800: "StartHID", 0x6801: "DeviceHIDReport",
             0x6802: "AccessoryHIDReport", 0x6803: "StopHID",
             0xAE03: "PowerSourceUpdate", 0xDA02: "StopUSBDeviceModeAudio",
             0xEA00: "StartExternalAccessoryProtocolSession",
             0xEA01: "StopExternalAccessoryProtocolSession",
             0xEA02: "RequestAppLaunch",
             0xEA03: "StatusExternalAccessoryProtocolSession"}


# option (b): generic track of the minimal anti-park library
FAKE_TRACK_PID = 0x0000000000000001
FAKE_TRACK_TITLE = "Track 1"
FAKE_TRACK_DURATION_MS = 240000


# ----------------------------------------------------------------------------
# C5: multi-packet Control reassembler (orangecar control.rs L131-187).
# A Control message (40 40 LL LL ...) may split into several link
# packets (e.g. a ~908 B 0xAA01 certificate): the payload accumulates per
# Control session and is parsed only when 'total' is complete. A link
# packet may also carry SEVERAL Control messages glued together.
# ----------------------------------------------------------------------------
class ControlAssembler:
    def __init__(self):
        self.buf = b""

    def push(self, payload):
        if payload:
            self.buf += payload

    def next_message(self):
        """Returns (msg_id, params) of the next complete message or None.
        If the buffer does not start with 40 40 or declares an impossible length,
        it is discarded (resync), like orangecar's Err()."""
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
            return None        # incomplete: wait for another link packet
        msg = parse_control(self.buf[:total])
        self.buf = self.buf[total:]
        return msg

    def drain(self):
        """Extracts ALL complete messages from the buffer."""
        out = []
        while True:
            m = self.next_message()
            if m is None:
                return out
            out.append(m)


def inner_tlv(pid, data):
    """Inner CSM TLV: [u16 len BE][u16 id BE][value], len = 4 + value."""
    return struct.pack(">HH", 4 + len(data), pid) + data


def subscription_replies(msg_id, params=None):
    """C6: answers to the HU post-auth subscriptions (formats of
    orangecar control.rs subscription_replies + podbox). Returns a list
    of (msg_id, params) to send; empty = ACK only.

    eap_analisis §2.1: receives the params of the incoming message to:
      - 0x4E03: echo the REAL u16 of param 0x0000
        (BluetoothTransportComponentIdentifier; podbox usb_iap2_control.c
        L2026-2029), not a hardcoded 1.
      - 0x5000: empty CsmStrings carry 1 NUL byte (b"\\x00"), not b""
        (orangecar control.rs L852-860).
      - 0xAE00: answer the attributes the HU asked for (0,1,4,5,6; podbox
        usb_iap2_control.c L659-687).
    """
    params = params or []
    u32 = lambda v: struct.pack(">I", v)
    u16 = lambda v: struct.pack(">H", v)

    # ---- option (b): minimal anti-park library --------------------
    # The HU parks the iPod if the library is empty and/or NowPlaying does not
    # say "Playing". One generic track suffices (podbox usb_iap2_control.c:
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
        # catplay CSM NowPlayingUpdate: 0x0000=MediaItemAttributes group,
        # 0x0001=PlaybackAttributes group (nested, NOT top-level params).
        # PlaybackAttributes: 0=status (Playing=1, catplay PlaybackStatus),
        # 1=elapsed ms, 2=queue index, 3=queue count, 7=app name, 0x10=bundle.
        playback = (inner_tlv(0x0000, b"\x01") +          # status = Playing
                    inner_tlv(0x0001, u32(0)) +             # elapsed ms
                    inner_tlv(0x0002, u32(0)) +             # queue index
                    inner_tlv(0x0003, u32(1)) +             # queue count = 1
                    # empty CsmString = 1 NUL byte (orangecar control.rs
                    # L852-860): empty app/bundle like the reference iPhone.
                    inner_tlv(0x0007, b"\x00") +
                    inner_tlv(0x0010, b"\x00"))
        return [(0x5001, [(0x0000, media_item_group()),
                          (0x0001, playback)])]
    if msg_id == 0xAE00:   # StartPowerUpdates -> PowerUpdate with the
        # attributes requested by the HU (sesion13: 0,1,4,5,6)
        want = {p for p, _ in params}
        out = []
        if 0x0000 not in want or not params:
            # no attribute list: answer the minimal pair (max current +
            # will_charge)
            return [(0xAE01, [(0x0000, u16(1000)), (0x0001, b"\x01")])]
        if 0 in want:
            out.append((0x0000, u16(1000)))   # max current drawn mA (1000=1500 for 1.5A)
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
        grp = (inner_tlv(0x0000, b"iPhone\x00") +          # name
               inner_tlv(0x0001, b"1\x00") +               # id "1"
               inner_tlv(0x0002, b"\x00"))                 # type LocalDevice
        return [(0x4C01, [(0x0000, grp)])]
    if msg_id == 0x4C03:   # StartMediaLibraryUpdates -> 4C04
        # option (b): NOT empty library — 1 generic track so the HU does not
        # park the iPod. catplay CSM MediaLibraryUpdate: 0x0000=uid (echo of
        # our "1"), 0x0001=revision (new => full update),
        # 0x0002=grupos MediaItem (zero_or_more), 0x0006=reset flag (one,
        # required), 0x0007=progress 0-100 (podbox: "the last carries the
        # revision and 7, the progress, 100").
        return [(0x4C04, [(0x0000, b"1\x00"),
                          (0x0001, b"2\x00"),
                          (0x0002, media_item_group()),
                          (0x0006, b"\x01"),
                          (0x0007, b"\x64")])]
    if msg_id == 0x4E03:   # StartBluetoothConnectionUpdates -> 4E04
        # echo the REAL u16 of received param 0x0000 (this HU sends 0x0000)
        comp = next((d for p, d in params if p == 0x0000), None)
        if comp is None:
            comp = u16(1)          # fallback: historical value
        elif len(comp) == 1:
            comp = u16(comp[0])    # lone u8 -> normalize to u16
        return [(0x4E04, [(0x0000, comp), (0x0001, b"")])]  # empty = no profile
    if msg_id == 0x4154:   # StartCallStateUpdates -> CallStateUpdate
        return [(0x4155, [(0x0002, b"\x00")])]
    if msg_id == 0x4170:   # StartListUpdates -> ListUpdate
        return [(0x4171, [(0x0000, b"\x01"), (0x0002, u16(0))])]
    if msg_id == 0xDA00:   # StartUSBDeviceModeAudio -> DA01 (podbox L570-589)
        return [(0xDA01, [(0x0000, bytes([7])),      # rates[] index: 44100
                          (0x0001, u32(0)), (0x0002, u32(0))])]
    if msg_id in (0x6800, 0x6801, 0x6802, 0x6803):
        # eap_analisis §2.3: HID messages are Source::Accessory (HU->Device);
        # the correct answer is ONLY the link-layer ACK.
        return []
    if msg_id == 0x4E0C:   # DeviceUUIDUpdate: accept (ACK only)
        return []
    if msg_id == 0x4300:   # CarPlayAvailability: never available
        return [(0x4300, [(0x0000, inner_tlv(0x0000, b"\x00")),
                          (0x0001, inner_tlv(0x0000, b"\x00"))])]
    return []


# ----------------------------------------------------------------------------
# Transports
# ----------------------------------------------------------------------------
class Transport:
    def read(self, timeout): raise NotImplementedError
    def write(self, data): raise NotImplementedError
    def close(self): pass


class FfsTransport(Transport):
    """Multi-instance FunctionFS of the 4-config gadget.

    One ep0 per config (all 4 must stay open: closing one unbinds the
    gadget). The bulk pair of the AMD IF (FF/FE/02) exists in configs 2, 3 and
    4, located by dynamic discovery (FUNCTIONFS_ENDPOINT_DESC) at
    mount; written to the instance the HU has ENABLE-d (FFS events
    ENABLE/DISABLE arrive via ep0, orangecar recipe §1.4) with fallback to
    the rest. If the HU picks config 1 (PTP, no iAP2 FFS IF), it is logged.
    """

    FF_EVT = {0: "BIND", 1: "UNBIND", 2: "ENABLE", 3: "DISABLE",
              4: "SETUP", 5: "SUSPEND", 6: "RESUME"}

    def __init__(self, insts, log, carplay_cap=CARPLAY_CAP_NO):
        self.log = log
        self.insts = insts            # {cfg: {ep0, epo, epi, epi_hid, label, enabled}}
        self.active = None            # cfg with the AMD IF active (2, 3 or 4)
        self.fd2 = {}                  # fd -> ("ep0", cfg) — ONLY ep0 (B2)
        self.carplay_cap = carplay_cap
        self.hid_asm = HidRxAsm()      # SET_REPORT (ep0) -> link bytes
        self.tx_path = None            # None = bulk path; ("hid", cfg) = INT IN
        self.tx_decided = False        # the host already chose a path with traffic
        self.rxstash = []              # iAP2 payloads pending (B4)
        self.bulk_q = []               # [(cfg, bytes)] from the bulk reader thread (B2b)
        self._bulk_lock = threading.Lock()
        # option (b): ETERNAL listen — bus SUSPEND (HU parks the iPod)
        # NEVER closes the round; only a real ENODEV (VBUS gone) closes it.
        self.vbus_gone = False
        for cfg, d in insts.items():
            d["enabled"] = False
            self.fd2[d["ep0"]] = ("ep0", cfg)
            # B2: FunctionFS ep files do NOT implement .poll(): putting
            # epo in select() makes select report it always-ready
            # (DEFAULT_POLLMASK) -> busy-spin and ep0 freeze. The bulk OUT
            # is drained by non-blocking reads only when enabled.

    def _ep0_fds(self):
        return list(self.fd2)

    def read(self, timeout):
        """Returns ("bulk"|"hid", bytes) or (None, None); ep0 setups/events are
        handled in here (orangecar-style answer table
        §1.5). A SET_REPORT with iAP2 traffic comes out as ("hid", payload)
        so the Link puts it in the same rxbuf as bulk."""
        if self.rxstash:
            return self.rxstash.pop(0)
        return self._read_once(timeout)

    def _start_bulk_reader(self, cfg):
        """B2b: DEDICATED reader thread per bulk OUT. FunctionFS ep files
        do not implement poll (select reports them always-ready) and their read
        SYNCHRONOUS queues a URB and BLOCKS in wait_for_completion even if the fd
        carries O_NONBLOCK — reading them from the ep0 thread freezes the whole gadget
        (bench bug of Dec 13: ep0 wedge, -110 on the whole bus)."""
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
            # bulk OUT: queue fed by dedicated reader threads (B2b);
            # NEVER direct os.read here (freezes ep0 — see _start_bulk_reader)
            with self._bulk_lock:
                item = self.bulk_q.pop(0) if self.bulk_q else None
            if item is not None:
                cfg, data = item
                if not self.tx_decided:
                    self.tx_path, self.tx_decided = None, True
                    self.log.log(f"# host traffic via bulk c{cfg} -> TX via bulk")
                return "bulk", data
            # ep0: FFS events and setups (reads of exactly 12 B)
            ready, _, _ = select.select(self._ep0_fds(), [], [], 0.05)
            for fd in ready:
                try:
                    ev = os.read(fd, 12)      # cosmetic 4: exactly 12 B
                except OSError as e:
                    if e.errno == errno.ENODEV:
                        # option (b): ENODEV = VBUS really gone / fd
                        # closed — the ONLY legitimate exit of the round.
                        self.vbus_gone = True
                        raise ConnectionError(
                            "VBUS gone / HU disconnected (ENODEV)") from e
                    # ESHUTDOWN/ECONNRESET/...: the HU suspended the bus
                    # (SUSPEND) or disabled the config (parked the iPod) —
                    # NOT VBUS gone: log it and keep serving ep0.
                    self.log.log(f"# ep0 read c{self.fd2[fd][1]} failed "
                                 f"errno={e.errno} (bus SUSPEND/DISABLE, "
                                 f"not fatal): {e} — still listening")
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
                self.log.log(f"# FFS c{cfg}: ep0 read with {len(data)} B "
                             "stray (not a 12 B event) — ignored")
            return
        ev = data[:12]
        t = int.from_bytes(ev[8:12], "little")
        if t == 4:      # FUNCTIONFS_SETUP: setup in bytes 0..7
            return self._handle_setup(cfg, ev[:8])
        if t == 2:      # ENABLE: the HU just selected THIS config
            self._on_enable(cfg)
        elif t == 3:    # DISABLE
            self._on_disable(cfg)
        elif t == 5:    # SUSPEND: the HU suspends the bus (parks the iPod)
            # option (b): NEVER close because of this — log and keep serving ep0.
            self.log.log(f"# FFS c{cfg} ({self.insts[cfg]['label']}): "
                         "USB bus SUSPEND — ETERNAL listen, still "
                         "serving ep0")
        elif t == 6:    # RESUME: reactivate the bulk reader (it died with the
            # SUSPEND's ESHUTDOWN) so as not to lose RX after the bus wakes up
            self.log.log(f"# FFS c{cfg} ({self.insts[cfg]['label']}): "
                         "bus RESUME — bulk reader reactivated")
            self._start_bulk_reader(cfg)
        else:
            self.log.log(f"# FFS c{cfg} ({self.insts[cfg]['label']}): "
                         f"evento {self.FF_EVT.get(t, hex(t))}")
        return

    def _on_enable(self, cfg):
        d = self.insts[cfg]
        d["enabled"] = True
        self.tx_decided = False
        # B2b: the bulk OUT reader in its own thread (never in ep0's)
        self._start_bulk_reader(cfg)
        if cfg in IAP_CFGS:
            self.active = cfg
            self.log.log(f"# HU selected config {cfg} '{d['label']}' -> "
                         "iAP2 IF (AMD FF/FE/02) ACTIVE")
        if cfg == 2:
            # option (b): feed silence to the f_uac1 UAC1 card
            # (the HU opens it as hw:N,0) after the first c2 ENABLE —
            # tolerant: without card/aplay it only logs the warning.
            start_uac1_silence(self.log)
        if cfg == 2 and d.get("epi_hid") is not None:
            # P1: in config 2 the TX default is HID (INT IN 0x83) — the
            # path of real iPhones and podbox; bulk stays listening
            # and takes over if the host speaks bulk first (active path).
            self.tx_path = ("hid", cfg)
            self.log.log("# TX iAP2 via HID by default (INT IN 0x83); "
                         "AMD bulk listening")
        else:
            self.tx_path = None
            if cfg not in IAP_CFGS:
                self.log.log(f"# HU selected config {cfg} '{d['label']}' WITHOUT "
                             "iAP2 FFS interface nor iAP2 HID — iAP2 not "
                             "available on this config")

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
                    self.log.log(f"# HU disabled config {cfg}: the FFS iAP2 IF "
                                 f"is now on config {self.active}")
                else:
                    self.log.log(f"# HU disabled config {cfg}: NO config "
                                 "with FFS iAP2 IF selected")

    def _handle_setup(self, cfg, s):
        """orangecar §1.5 answer table (ground truth against HU).
        Returns ("hid", payload) when a SET_REPORT carried a link
        packet (iAP2-over-HID) that must go to the Link rxbuf; None if it was
        control only."""
        bm, req = s[0], s[1]
        wv, wi, wl = struct.unpack("<HHH", s[2:8])
        self.log.hex("EP0<", s, f"c{cfg} setup bm={bm:02x} req={req:02x} "
                     f"wv={wv:04x} wi={wi:04x} wl={wl}")
        if bm & 0x80:  # IN: answer with data
            reply, note = ep0_in_reply(bm, req, wv, wi, wl, self.carplay_cap)
            if reply is not None:
                self._ep0_write(cfg, reply)
                self.log.log(f"# EP0> {note}")
            else:
                # unknown IN: stall with a read(0) (orangecar recipe)
                self._ep0_read(cfg, 0)
                self.log.log(f"# EP0 unknown IN -> stall (c{cfg})")
            return
        # HID class OUT: SET_REPORT = data stage with an iAP2 report (P1).
        if bm == 0x21 and req == 0x09 and wl:
            report = self._ep0_read(cfg, wl)
            self.log.hex("EP0<", report, f"c{cfg} SET_REPORT (HID) wv={wv:04x}")
            payload = self.hid_asm.feed(report)
            if payload:
                if self.tx_path != ("hid", cfg):
                    self.tx_path, self.tx_decided = ("hid", cfg), True
                    self.log.log(f"# host traffic via HID c{cfg} -> TX via HID")
                return ("hid", payload)
            self.log.log(f"# SET_REPORT c{cfg} without payload (empty data stage)")
            return
        # OUT: log + complete data/status stage with ONE single read
        if req == 0x51:
            self.log.log(f"# Apple 0x51 role-switch wValue={wv} "
                         + ("(the HU wants us to be HOST — not implemented, ACK only)" if wv
                            else "(stay device)"))
        elif req == 0x40:
            self.log.log(f"# Apple charging 0x40 wValue={wv} wIndex={wi} -> ACK")
        if wl:
            data = self._ep0_read(cfg, wl)
            self.log.hex("EP0<", data, f"c{cfg} OUT data stage (iAP2 over HID?)")
        else:
            self._ep0_read(cfg, 0)      # status stage of OUT with wLength 0

    def _ep0_write(self, cfg, data):
        try:
            os.write(self.insts[cfg]["ep0"], data)
        except OSError as e:
            self.log.log(f"# ep0 write c{cfg} failed (not fatal): {e}")

    def _ep0_read(self, cfg, n):
        try:
            return os.read(self.insts[cfg]["ep0"], n)
        except OSError as e:
            self.log.log(f"# ep0 read c{cfg} failed (not fatal): {e}")
            return b""

    # -- data: active path (HID on c2 by default, or bulk) -----------------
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
                    self.log.log(f"# HID TX c{cfg} failed ({e}) — retry via bulk")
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
        raise ConnectionError(f"bulk write without an active AMD instance: {last}")

    def is_enabled(self):
        """True if any config with an iAP2 IF is ENABLE (R4)."""
        return any(self.insts.get(c, {}).get("enabled") for c in IAP_CFGS)

    def wait_enabled(self, timeout=60.0):
        """Waits (serving ep0 via read) until the host ENABLEs any config
        with an iAP2 IF (c2/c3/c4). Mandatory before writing anything: an
        os.write to IN with the gadget unconfigured gives EAGAIN forever
        (P5/_write_nb). Returns True/False.
        B4: does NOT discard the read() value — a SET_REPORT arriving alongside
        the ENABLE is stored in rxstash and reaches negotiate()."""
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
# Logger (hexdump with timestamps)
# ----------------------------------------------------------------------------
class Logger:
    def __init__(self, logdir):
        os.makedirs(logdir, exist_ok=True)
        self.path = os.path.join(logdir, f"iap-resp-{time.strftime('%Y%m%d-%H%M%S')}.log")
        self.f = open(self.path, "a", buffering=1)
        self.log(f"# iap_responder start, log -> {self.path}")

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
        # P5/seq: seq of the LAST DATA sent; the bare-ACK (0x40) carries the
        # SAME seq as that DATA, never the next one (real capture orangecar
        # link.rs: "ACK-only: ctrl 0x40 seq 05" followed by "DATA, SAME seq").
        self.last_sent_seq = initial_seq
        self.rxbuf = b""
        self.ctrl_session = CTRL_SESSION
        # eap_analisis §2.2: peer non-Control sessions (adopted from the SYN)
        self.ft_session = None       # type 1 (0x0B on the Denso HU)
        self.ea_link_session = None  # type 2 (0x0C on the Denso HU)
        self.pending = []   # peer messages that arrived glued to one of our ACKs
        # B3/R1: in Device role the HOST originates the DETECT; if we
        # originate one (proactive mode), we must not echo the echo.
        self.detect_originated = False
        # R3: retransmitTimeout adopted from the peer SYN (if it arrives)
        self.retx_timeout_s = RETX_TIMEOUT_S
        self.proactive = proactive            # None=auto, True=force proactive
        self.detect_wait_s = detect_wait_s if detect_wait_s is not None \
            else DEVICE_DETECT_WAIT_S

    # -- raw read with frame reassembly -----------------------------
    def _pump(self, timeout):
        """Reads from the transport, processes detect/probes, returns an iAP2 packet or None."""
        end = time.time() + timeout
        while True:
            # try to parse what is buffered first
            while True:
                # B1: the DETECT (FF 55 02 00 EE 10) is recognized BEFORE
                # looking for FF 5A (orangecar link.rs L888-900) — if it arrives glued
                # or after the ENABLE it must not fall out of the buffer.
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
                    if "incomplete" in str(e):
                        break  # needs more bytes
                    self.log.log(f"# corrupt frame discarded: {e}")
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
                # ep0 (non-iAP2 USB control requests) is logged in the main loop
            if src is None and not data:
                continue
            if src is None:
                return None

    def _echo_detects(self, pkt):
        """R1: ONE single echo of the host DETECT; never echo the echo of a
        DETECT we originated (infinite ping-pong)."""
        if pkt is None or pkt.ptype != PT_DETECT:
            return
        if self.detect_originated:
            self.log.log("# DETECT received after ours (echo of the echo) — not echoed (R1)")
            return
        self.tr.write(DETECT_PKT)
        self.log.hex("TX>", DETECT_PKT, "echo DETECT")

    # -- negociación ----------------------------------------------------------
    def negotiate(self):
        """B3: in Device role NO reference sends proactive DETECT/SYN
        after ENABLE: wait for the host SET_REPORT FF 55 02 00 EE 10 and
        answer with ONE single echo; the host SYN is answered with a mirror SYN|ACK.
        If nothing arrives in ~12 s, ONE proactive attempt (or immediate with
        --proactive / sim transport)."""
        if hasattr(self.tr, "wait_enabled"):
            if not self.tr.wait_enabled():
                self.log.log("# no config ENABLE in 60 s — round without negotiation")
                return False
            if not self.proactive:
                if self._negotiate_passive():
                    return True
                if self.proactive is not None:
                    # explicitly passive mode (--proactive absent in tests):
                    # no proactive attempt
                    return False
                self.log.log(f"# no host DETECT/SYN in {self.detect_wait_s:.0f} s"
                             " — single proactive attempt")
        return self._negotiate_proactive()

    def _negotiate_passive(self):
        """Listens for the host DETECT/SYN (real iPhone role: echoes only)."""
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
                # the host answered before we sent anything: accept
                self.ack = pkt.seq
                self._adopt_syn_params(pkt)
                ackp = Pkt(PT_ACK, seq=self.seq, ack=self.ack)
                self.tr.write(ackp.encode())
                self.seq = (self.seq + 1) & 0xFF
                return True
            if pkt.ptype == PT_RST:
                self.log.log("# host RST during listening — link restart")
                raise LinkResetError("RST in passive listening")
        return False

    def _answer_syn(self, pkt):
        """C4: mirror SYN|ACK of the peer SYN (copy timings/sessions)."""
        self.ack = pkt.seq
        self._adopt_syn_params(pkt)
        base = pkt.payload or build_syn_payload(self.ctrl_session)
        for _ in range(SYN_RETRIES):
            sa = Pkt(PT_SYNACK, seq=self.seq, ack=self.ack,
                     payload=counter_propose(base))
            self.tr.write(sa.encode())
            self.log.hex("TX>", sa.encode(), "SYN|ACK (mirror of the peer SYN)")
            end = time.time() + SYN_TIMEOUT_S
            while time.time() < end:
                p = self._pump(0.5)
                if p is None:
                    continue
                if p.ptype == PT_ACK and p.ack == self.seq:
                    self.seq = (self.seq + 1) & 0xFF
                    return True
                if p.ptype == PT_SYN:      # SYN retransmission: re-answer
                    self.ack = p.seq
                    base = p.payload or base
                    break
                if p.ptype == PT_DETECT:
                    self._echo_detects(p)
                if p.ptype == PT_RST:
                    raise LinkResetError("RST during SYN|ACK")
        return False

    def _negotiate_proactive(self):
        # 1) DETECT (FF 55 02 00 EE 10) + echo (some HUs send it themselves).
        # P4: nice-to-have; a failure or odd echo does not abort the round.
        self.detect_originated = True   # R1: do not echo the echo of OUR detect
        pkt = None
        try:
            self.tr.write(DETECT_PKT)
            self.log.hex("TX>", DETECT_PKT, "DETECT iAP2 (FF 55 02 00 EE 10)")
            pkt = self._pump(0.4)
            self._echo_detects(pkt)
        except OSError as e:
            self.log.log(f"# DETECT without effect ({e}) — continuing with SYN (P4)")
            pkt = None
        # 2) SYN + wait for SYN|ACK with retries
        syn = Pkt(PT_SYN, seq=self.seq, payload=build_syn_payload(self.ctrl_session))
        for attempt in range(1, SYN_RETRIES + 1):
            # R4: re-check enabled before retrying the SYN
            if hasattr(self.tr, "is_enabled") and not self.tr.is_enabled():
                self.log.log("# config no longer ENABLE (host DISABLE) — SYN aborted")
                return False
            self.tr.write(syn.encode())
            self.log.hex("TX>", syn.encode(), f"SYN attempt {attempt}/{SYN_RETRIES}")
            end = time.time() + SYN_TIMEOUT_S
            while time.time() < end:
                pkt = self._pump(0.5)
                if pkt is None:
                    continue
                self._echo_detects(pkt)
                if pkt.ptype == PT_SYNACK:
                    if pkt.ack != self.seq:
                        self.log.log(f"# SYN|ACK with unexpected ack {pkt.ack:02x} (expected {self.seq:02x}), accepting anyway")
                    self.ack = pkt.seq
                    self._adopt_syn_params(pkt)
                    # R2: the final ACK carries the PRIOR self.seq without consuming
                    # sequence (catplay L450): first ACK with current seq,
                    # then seq advances for the first DATA.
                    ackp = Pkt(PT_ACK, seq=self.seq, ack=self.ack)
                    self.tr.write(ackp.encode())
                    self.log.hex("TX>", ackp.encode(), "ACK (link established)")
                    self.seq = (self.seq + 1) & 0xFF
                    return True
                if pkt.ptype == PT_SYN:
                    # the HU also wants to initiate: we answer with a mirroring SYN|ACK
                    self.log.log("# the HU sent SYN (accessory role); answering with mirror SYN|ACK")
                    return self._answer_syn(pkt)
                if pkt.ptype == PT_RST:
                    raise LinkResetError("HU sent RST during negotiation")
            self.log.log(f"# no SYN|ACK after {SYN_TIMEOUT_S:.0f}s, retrying SYN")
        return False

    def _adopt_syn_params(self, pkt):
        """R3: adopts retx timeout and session ids from the peer (Control 0x0A,
        FileTransfer 0x0B, EA link 0x0C — eap_analisis §2.2)."""
        pl = pkt.payload
        if len(pl) >= 10:
            retx_ms = negotiated_retx_ms(pl, int(self.retx_timeout_s * 1000))
            if retx_ms != int(self.retx_timeout_s * 1000):
                self.retx_timeout_s = retx_ms / 1000.0
                self.log.log(f"# retxTimeout adopted from peer: {retx_ms} ms")
            # ver(1) outstanding(1) recvlen(2) retx(2) cumack(2) maxretx(1) cumacks(1)
            off = 10
            while off + 3 <= len(pl):
                sid, stype, _ver = pl[off], pl[off + 1], pl[off + 2]
                if stype == 0 and sid:
                    if sid != self.ctrl_session:
                        self.log.log(f"# peer Control session: {sid:#04x} (was {self.ctrl_session:#04x})")
                    self.ctrl_session = sid
                elif stype == 1:
                    self.ft_session = sid
                elif stype == 2:
                    self.ea_link_session = sid
                off += 3
        # log of the full table of adopted sessions
        ft = getattr(self, "ft_session", None)
        ea = getattr(self, "ea_link_session", None)
        self.log.log(f"# SYN session table: Control={self.ctrl_session:#04x}"
                     f" FileTransfer={ft:#06x}" if ft is not None else
                     f"# SYN session table: Control={self.ctrl_session:#04x}"
                     " FileTransfer=None")
        if ea is None:
            self.log.log("# warning: the peer SYN declares no EA link session (type 2)")
        else:
            self.log.log(f"# peer EA link session: {ea:#04x}")

    # -- data with ACK + retransmission ----------------------------------------
    def send_data(self, payload: bytes, session=None):
        session = self.ctrl_session if session is None else session
        # C3: DATA = pure 0x40 (bit 0x08 is SLP/Device-Sleep, NOT "session"):
        # orangecar packet.rs L180-191 documents 0x48 as an iap2-rs bug
        # ("catplay and the real car both send 0x40"). The bare-ACK without
        # payload uses pure 0x40 (unchanged).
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
                    raise LinkResetError("RST during DATA")
                if r.ptype == PT_ACK and r.ack == self.seq:
                    if r.payload:  # ACK with payload = carries a peer message glued on
                        if r.seq == (self.ack + 1) & 0xFF:
                            self.ack = r.seq
                        self.pending.append(r)
                        self.send_ack_only()
                        self.log.log("# peer message arrived glued to our ACK — queued")
                    self.seq = (self.seq + 1) & 0xFF
                    return ("acked", None)
                if r.ctrl & EAK_BIT and r.ctrl & PT_ACK:
                    # C2: EAK arrives as ACK|EAK (0x60): retransmit now
                    self.log.log("# peer EAK — retransmitting")
                    break
                if r.payload and r.ptype in (PT_ACK, 0x00):
                    # R3: incoming DATA with ack != seq: do NOT discard — queue and ACK
                    if r.seq == self.ack:
                        self.send_ack_only()   # duplicate: re-ACK only
                        continue
                    if r.seq == (self.ack + 1) & 0xFF:
                        self.ack = r.seq
                    self.pending.append(r)
                    self.send_ack_only()
                    continue
                if r.ptype in (PT_SYN, PT_SYNACK):
                    self.log.log("# peer renegotiates mid-flow — restarting link")
                    raise ConnectionError("renegotiation")
        raise TimeoutError(f"DATA without ACK after {RETX_MAX} retransmissions")

    def send_ack_only(self):
        # bare-ACK (0x40): SAME seq as the last DATA sent (last_sent_seq)
        # — an ACK-only does not consume a sequence number (orangecar link.rs).
        p = Pkt(PT_ACK, seq=self.last_sent_seq, ack=self.ack)
        self.tr.write(p.encode())
        self.log.hex("TX>", p.encode(), "ACK-only")

    def recv(self, timeout):
        """Waits for a DATA from the peer; ACKs it. Returns Pkt with payload or None."""
        if self.pending:
            return self.pending.pop(0)
        end = time.time() + timeout
        while time.time() < end:
            pkt = self._pump(min(0.5, end - time.time()))
            if pkt is None:
                continue
            self._echo_detects(pkt)
            if pkt.ptype == PT_RST:
                self.log.log("# HU sent RST — link closed by the peer")
                raise LinkResetError("Peer RST")
            if pkt.ptype == PT_EAK or (pkt.ctrl & EAK_BIT and pkt.ctrl & PT_ACK):
                continue  # EAK without payload: nothing to deliver
            if pkt.payload and pkt.ptype in (PT_ACK, 0x00):
                if pkt.seq == (self.ack + 1) & 0xFF:
                    self.ack = pkt.seq
                    self.send_ack_only()
                    return pkt
                if pkt.seq == self.ack:
                    self.send_ack_only()      # duplicate: re-ACK and continue
                    continue
                # out of order: queue (R3) and ACK
                self.pending.append(pkt)
                self.send_ack_only()
                continue
        return None


# ----------------------------------------------------------------------------
# Control session orchestration
# ----------------------------------------------------------------------------
class DeviceSession:
    def __init__(self, link, log):
        self.link, self.log = link, log
        self.received = []  # (ts, msg_id, params)
        self.asm = ControlAssembler()
        # eap_analisis §2.2: EAP protocols announced by the HU in its 1D01
        # [(proto_id, name, match_action, native_transport)]
        self.ea_protocols = []
        # 1D01 lists: messages the HU accepts from the Device (0x0007)
        # and sends (0x0006)
        self.msgs_from_device = None   # u16 list or None if not declared
        self.msgs_to_device = None

    def _send_ctl(self, msg_id, params=None, note=""):
        raw = control_msg(msg_id, params)
        self.log.hex("TX>", raw, f"ctl {MSG_NAMES.get(msg_id, hex(msg_id))} {note}")
        return self.link.send_data(raw)

    def _recv_ctl(self, timeout):
        """C5: multi-packet reassembly and multiple message processing; filters
        by Control session."""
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
                self.log.log(f"# DATA from a non-Control session (sess={pkt.session:02x}, "
                             f"expected {self.link.ctrl_session:02x}): "
                             f"{len(pkt.payload)}B — ignored")
                continue
            self.asm.push(pkt.payload)

    def _wait_ctl(self, timeout, wanted):
        """Iterates _recv_ctl until one of the wanted msg_ids arrives (C5)."""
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
            self.log.log("# identification: the HU did not answer StartIdentification")
            return False
        if r[0] == M_IDENT_INFO:
            self._parse_ident(r[1])
            # we answer Accepted even if the info is odd: we want traffic
            self._send_ctl(M_IDENT_ACCEPTED)
            return True
        if r[0] == M_START_IDENT:
            # the HU plays "device": we send it our IdentificationInformation
            self.log.log("# the HU sent StartIdentification — answering with IdentificationInformation")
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
            ], note="(inverted role)")
            r = self._wait_ctl(ID_TIMEOUT_S, (M_IDENT_ACCEPTED, M_IDENT_INFO))
            return r is not None
        # anything else: log it and continue
        return True

    # eap_analisis §2.2: parsing of the HU IdentificationInformation -------
    def _parse_ident(self, params):
        """Extracts from the 1D01: EAP protocols (param 0x000A, sub-TLVs) and the
        message lists 0x0006/0x0007 (u16 BE)."""
        for pid, data in params:
            if pid == 0x000A:
                # sub-TLVs: 0x0000 proto_id u8 / 0x0001 name / 0x0002
                # match_action u8 / 0x0003 native_transport u16 optional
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
                    self.log.log(f"# EAP protocol announced: id={proto_id:#04x} "
                                 f"name='{name}' match_action={match_action} "
                                 f"native_transport={native if native is None else hex(native)}")
            elif pid in (0x0006, 0x0007):
                ids = [struct.unpack(">H", data[i:i + 2])[0]
                       for i in range(0, len(data) - 1, 2)]
                if pid == 0x0006:
                    self.msgs_to_device = ids
                    self.log.log(f"# 1D01 0x0006 (msgs sent by the HU): "
                                 f"{[hex(m) for m in ids]}")
                else:
                    self.msgs_from_device = ids
                    self.log.log(f"# 1D01 0x0007 (msgs accepted from the Device): "
                                 f"{[hex(m) for m in ids]}")
        if self.ea_protocols:
            self.log.log(f"# total EAP protocols: "
                         f"{[(hex(p), n) for p, n, _, _ in self.ea_protocols]}")

    # eap_analisis §2.2: EAP helpers (EA00/EA01 via Control, data via 0x0C)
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
        """Application data over the EA link session (0x0C): each
        datagram carries the ea_sid u16 BE as a mandatory prefix."""
        if self.link.ea_link_session is None:
            raise ConnectionError("no EA link session (type 2) in the peer SYN")
        return self.link.send_data(struct.pack(">H", ea_sid) + data,
                                   session=self.link.ea_link_session)

    def authenticate(self):
        """0xAA00 -> cert -> 0xAA02 challenge -> response -> 0xAA05 (MockMFi NOT needed)."""
        self._send_ctl(M_REQUEST_CERT)
        r = self._wait_ctl(ID_TIMEOUT_S, (M_AUTH_CERT,))
        if r is None or r[0] != M_AUTH_CERT:
            self.log.log("# no AuthenticationCertificate (the HU may not request auth)")
            return False
        challenge = os.urandom(32)
        self._send_ctl(M_CHALLENGE, [(0x0000, challenge)])
        r = self._wait_ctl(ID_TIMEOUT_S, (M_CHALLENGE_RESP,))
        if r is not None and r[0] == M_CHALLENGE_RESP:
            self._send_ctl(M_AUTH_SUCCEEDED)
            self.log.log("# AuthenticationSucceeded sent (we accept without verifying)")
            return True
        self.log.log("# no AuthenticationResponse; sending AuthenticationSucceeded anyway")
        self._send_ctl(M_AUTH_SUCCEEDED)
        return False

    def post_auth_burst(self):
        """eap_analisis §2.1: respect the 0x0007 list (MessagesReceivedFromDevice)
        of the 1D01 — this HU only declared 4E09."""
        ts = int(time.time())
        allowed = self.msgs_from_device   # None = the HU declared no list
        def send_if(mid, params):
            if allowed is None or mid in allowed:
                self._send_ctl(mid, params)
            else:
                self.log.log(f"# {MSG_NAMES.get(mid, hex(mid))} omitted: the HU did not "
                             f"declare it in 0x0007 (MessagesReceivedFromDevice)")
        send_if(M_DEV_INFO_UPDATE, [(0x0000, sparam("iPhone"))])
        send_if(M_DEV_LANG_UPDATE, [(0x0000, sparam("en"))])
        send_if(M_DEV_TIME_UPDATE, [
            (0x0000, struct.pack(">Q", ts)),
            (0x0001, struct.pack(">H", 0)),
            (0x0002, bytes([0])),
        ])


# ----------------------------------------------------------------------------
# UAC1 audio (sesion5 report §2/§6): load usb_f_uac1 and configure via
# CONFIGFS. usb_f_uac1 has NO module_params: bare modprobe and the values
# (p_chmask/p_srate/p_ssize/c_*/p_mute_present/p_volume_*) go to the configfs
# attributes of the instance (UAC1_CFGFS_ATTRS).
#
# ONE SINGLE RATE = 44100 (sesion5-dlt report §2: the HU DLT showed
# "cannot set freq 48000 to ep 0x1/0x82" and the HU unmounted/re-enumerated 0.25 s
# later; the f_uac1 multi-rate 44100,48000 is NOT honored by the host). The Denso
# app itself configures its output to 44100 (XML IPOD_AUDIO_DEFAULT_SAMPLE=44100),
# so announcing only 44100 is correct; if a host asked for 48000 anyway,
# f_uac1 with a single declared rate answers with a clean class STALL instead
# of corrupting the stream state (which is what killed the hw_params of the
# HU snd-usb-audio).
#
# FEATURE UNIT with VALID min/max/res (same DLT: "cannot get min/max values
# for control 2 (id 5)/(id 6)" — the feature unit did not expose ranges). The kernel
# 6.18 (verified with `strings usb_f_uac1.ko.xz` on the Pi) supports
# p_mute_present/p_volume_present/p_volume_min/p_volume_max/p_volume_res;
# driver units = dB in 1/256 (f_uac1/u_uac1.h: UAC1_DEF_MIN_DB
# -100*256, UAC1_DEF_MAX_DB 0, UAC1_DEF_RES_DB 256, s16, UAC1 8.8 format).
# STANDARD kernel values: mute=1, volume=1, min=-25600 (-100 dB), max=0
# (0 dB), res=256 (1 dB). On kernels WITHOUT those attributes, _try_w is tolerant:
# the FU stays absent (documented limitation; the warning stays in the log).
# Capture OFF (c_chmask=0): no isoc OUT EP from host to gadget.
# ----------------------------------------------------------------------------
UAC1_MODULE = "usb_f_uac1"
UAC1_CFGFS_ATTRS = (("p_chmask", "3"), ("p_srate", "44100"), ("p_ssize", "2"),
                    ("c_chmask", "0"), ("c_srate", "44100"), ("c_ssize", "2"),
                    ("p_mute_present", "1"), ("p_volume_present", "1"),
                    ("p_volume_min", "-25600"), ("p_volume_max", "0"),
                    ("p_volume_res", "256"))
UAC1_SRATES = ("44100",)   # ONE SINGLE rate (sesion5 report §6): no multi
UAC1_REQNUM_ATTRS = ("req_number", "c_req_num")   # new kernel / old kernel

# ----------------------------------------------------------------------------
# --msc-lun (optional, default OFF): mass_storage function INSIDE config 2
# for the composite key f1 hypothesis (soft_vup sees the stick while the iPod session is active).
# OFF -> setup_gadget creates/links NO MSC anything (byte-identical gadget).
# Documented limitation: f_mass_storage configfs does NOT support serial/VID/PID
# of its own (no vendor/product/serial attributes in the function); the
# device descriptors remain 05AC:12A8. The composite key updater detection
# depends on the MEDIA's REPRO_MNG.csv (LUN0), not on VID/PID.
# ----------------------------------------------------------------------------
MSC_MODULE = "usb_f_mass_storage"
MSC_FUNC = "mass_storage.usb0"
MSC_LUN = 0


def msc_image_mounted(lun_file: str):
    """Returns the mountpoint if the LUN image is mounted on the Pi (forbidden:
    the HU mounts it as media — double NTFS mount = corruption). None if free."""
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
    """Creates functions/mass_storage.usb0 with LUN0=lun_file, removable=1 (the HU
    expects removable media), nofua=1 (NTFS without forced FUA), stall=0.
    Returns the function name or None (and does NOT touch any configfs)."""
    if not os.path.isfile(lun_file):
        log.log(f"ERROR: --msc-lun {lun_file}: does not exist — MSC OFF")
        return None
    mnt = msc_image_mounted(lun_file)
    if mnt:
        log.log(f"ERROR: --msc-lun {lun_file} mounted on {mnt} — unmount "
                 "before enabling the flag (the HU mounts the LUN as media)")
        return None
    rc = os.system(f"modprobe {MSC_MODULE} 2>/dev/null")
    if not _module_loaded(MSC_MODULE):
        log.log(f"# warning: modprobe {MSC_MODULE} failed (rc={rc}); MSC OFF")
        return None
    fn = f"{funcs}/{MSC_FUNC}"
    os.makedirs(fn, exist_ok=True)
    w(f"{fn}/stall", "0")
    lun = f"{fn}/lun.{MSC_LUN}"
    w(f"{lun}/file", lun_file)
    w(f"{lun}/removable", "1")
    w(f"{lun}/nofua", "1")
    log.log(f"# MSC configfs: {MSC_FUNC} LUN{MSC_LUN} file={lun_file} "
            "removable=1 nofua=1 stall=0 (serial/VID/PID: f_mass_"
            "storage limitation, no per-function attrs; updater detection = REPRO_MNG.csv)")
    return MSC_FUNC


def uac1_modprobe_cmd() -> str:
    # bare modprobe: with args it may fail and silently fall back to the
    # legacy FFS audio (which fails SET_CUR). Values go via configfs.
    return f"modprobe {UAC1_MODULE}"


def _module_loaded(mod: str) -> bool:
    return os.path.exists(f"/sys/module/{mod}")


def ensure_uac1_module(log) -> bool:
    """P2: loads usb_f_uac1 bare (no module_params: it has none); the
    §2.4 values are set by writing the configfs attributes of the
    uac1.<n> instance in setup_gadget. If already loaded, rmmod first
    (tolerant: if it fails it may be in use). Returns True if it ended up loaded."""
    if _module_loaded(UAC1_MODULE):
        if os.system(f"rmmod {UAC1_MODULE} 2>/dev/null") != 0:
            log.log(f"# warning: rmmod {UAC1_MODULE} failed (in use?) — still "
                    "loaded with its params; configfs sets the values per instance")
    rc = os.system(uac1_modprobe_cmd() + " 2>/dev/null")
    if not _module_loaded(UAC1_MODULE):
        log.log(f"# warning: '{uac1_modprobe_cmd()}' did not load the module (rc={rc}); "
                "config 2 will fall back to empty FFS audio")
        return False
    return True


def _try_w(path, val) -> bool:
    """Writes a configfs attribute; False if it does not exist or fails (tolerant)."""
    try:
        w(path, val)
        return True
    except OSError:
        return False


# ----------------------------------------------------------------------------
# option (b) — UAC1 audio keepalive (anti-park, Opus spec #7)
#
# With UAC1 at 44100 the gadget f_uac1 creates a sound card ON THE PI
# (the HU opens it as hw:1,0). We must FEED SILENCE to that card so the
# isochronous IN pulls have data when the HU opens the stream.
# ----------------------------------------------------------------------------
UAC1_SILENCE_PROC = None


def uac1_card_index():
    """Index of the card usb_f_uac1 creates on the PI (None if none)."""
    try:
        txt = open("/proc/asound/cards").read()
    except OSError:
        return None
    # lines: " 1 [ UAC1        ]: USB-Audio - UAC1 Gadget"
    m = re.search(r"^\s*(\d+)\s*\[\s*(UAC1|Gadget)", txt, re.M | re.I)
    return int(m.group(1)) if m else None


def start_uac1_silence(log):
    """Starts (idempotent) `aplay` feeding zeros to the UAC1 PCM.
    Returns True if the keepalive stays running. Tolerant: without card,
    without aplay or without ALSA it only logs the warning — NEVER crash."""
    global UAC1_SILENCE_PROC
    if UAC1_SILENCE_PROC is not None and UAC1_SILENCE_PROC.poll() is None:
        return True                      # already running (idempotent)
    idx = uac1_card_index()
    if idx is None:
        # normal on VM/bench: the card only exists with the gadget bound
        log.log("# UAC1 keepalive: no usb_f_uac1 card in "
                 "/proc/asound/cards — nothing to feed")
        return False
    if shutil.which("aplay") is None:
        # documented alternative (pending bench verification):
        # Python thread writing zeros to the /dev/snd PCM (open
        # /dev/snd/pcmC{idx}D0p O_WRONLY + zeros via always) — if aplay
        # is ever missing on the Pi, replace here.
        log.log("# UAC1 keepalive: aplay not available — alternative: Python "
                "thread with zeros to the /dev/snd PCM (see NOTES_MULTICONFIG)")
        return False
    try:
        UAC1_SILENCE_PROC = subprocess.Popen(
            ["aplay", "-q", "-f", "S16_LE", "-r", "44100", "-c", "2",
             "-D", f"hw:{idx},0", "/dev/zero"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        log.log(f"# UAC1 keepalive: failed to start aplay ({e}) — warning, "
                "no crash; isoc IN pulls could run out of data")
        return False
    log.log(f"# UAC1 keepalive: playing silence S16_LE/44100/2ch to "
            f"hw:{idx},0 (pid {UAC1_SILENCE_PROC.pid})")
    return True


def stop_uac1_silence(log):
    """Clean kill of the keepalive (called from cleanup)."""
    global UAC1_SILENCE_PROC
    if UAC1_SILENCE_PROC is None:
        return
    try:
        UAC1_SILENCE_PROC.terminate()
        UAC1_SILENCE_PROC.wait(timeout=2)
        log.log("# UAC1 keepalive: aplay stopped")
    except Exception:
        try:
            UAC1_SILENCE_PROC.kill()
        except Exception:
            pass
    UAC1_SILENCE_PROC = None


def _write_nb(fd, data, timeout=0.4):
    """EAGAIN-tolerant os.write for IN fds opened with O_NONBLOCK (P5):
    short retries during 'timeout' (<0.5 s) so ep0 is never left
    unserved for more than ~500 ms if the host is slow to poll IN."""
    end = time.time() + timeout
    while True:
        try:
            return os.write(fd, data)
        except BlockingIOError:
            if time.time() >= end:
                # benign: the host does not poll IN yet (no config or
                # no traffic) — treat it as a dropped link, not as a crash
                raise ConnectionError("IN write without host poll (EAGAIN)")
            time.sleep(0.01)


# ----------------------------------------------------------------------------
# configfs setup (identical to the verified sniffer)
# ----------------------------------------------------------------------------
def w(path, data):
    with open(path, "wb") as f:
        f.write(data if isinstance(data, (bytes, bytearray)) else str(data).encode())


# ----------------------------------------------------------------------------
# Descriptors of a real iPhone (orangecar carplay/src/usb/ffs.rs recipe,
# byte-identical to its hardware-proven probe). The kernel (f_fs) renumbers the
# IFs (usb_interface_id) and auto-configures endpoint addresses at bind,
# so the numbers/addresses in the blob are indicative; the ORDER defines
# which fd each ep is (ep1..epN by appearance).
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
    # 09 21 11 01 00 01 22 D0 00: HID 1.11, one 208 B report descriptor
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
    """Apple USB Ethernet (ipheth FF/FD/01): alt 0 empty, alt 1 bulk IN/OUT."""
    return [_iface(n, 0, 0, 0xFF, 0xFD, 0x01), _iface(n, 1, 2, 0xFF, 0xFD, 0x01),
            _bulk(0x86, hs), _bulk(0x05, hs)]


def g_hid(n, hs):
    """IF HID 03/00/00 + interrupt IN mps 64 (config 2, iPod mode)."""
    return [_iface(n, 0, 1, 0x03, 0x00, 0x00), _hid_desc(), _intr(0x83, hs)]


def g_audio_legacy(n, hs):
    """'Empty' UAC1 audio if f_uac1 is not available (FFS rejects the
    0x24 class descriptors): AC 01/01/00 + AS 01/02/00 alt0/alt1 isoc IN."""
    return [_iface(n, 0, 0, 0x01, 0x01, 0x00), _iface(n + 1, 0, 0, 0x01, 0x02, 0x00),
            _iface(n + 1, 1, 1, 0x01, 0x02, 0x00), _ep(0x81, 0x05, 192, 1)]


# IF groups per config (config 2 depends on f_uac1; see setup_gadget)
CONFIG_GROUPS = {1: [g_ptp], 3: [g_ptp, g_amd], 4: [g_ptp, g_amd, g_eth]}


def build_ffs_descs(groups):
    """FunctionFS v2 blob (magic 3, flags 0xC3) with FS + HS sets."""
    def build(hs):
        chunks, n = [], 0
        for g in groups:
            cs = g(n, hs)
            chunks += cs
            # R6: only IFs with alt=0 consume bInterfaceNumber (alt!=0
            # share the number of the base IF)
            n += sum(1 for c in cs if c[1] == 0x04 and c[3] == 0)
        return chunks
    fs, hs = build(False), build(True)
    fsb, hsb = b"".join(fs), b"".join(hs)
    total = 20 + len(fsb) + len(hsb)
    return struct.pack("<IIIII", FFS_DESC_MAGIC, total, FFS_FLAGS,
                       len(fs), len(hs)) + fsb + hsb


def build_ffs_strings(text="Apple USB Multiplexor"):
    """FFS strings bundle: 1 lang (0x0409) + 1 string; >=1 string is needed
    for the instance to reach ACTIVE (orangecar §1.4)."""
    s = text.encode() + b"\x00"
    return struct.pack("<IIII", FFS_STR_MAGIC, 16 + 2 + len(s), 1, 1) + \
        struct.pack("<H", 0x0409) + s


# ----------------------------------------------------------------------------
# Dynamic discovery of the AMD bulk pair in each FFS instance (without
# hardcoding indexes): the ep file number (ep1..epN) follows the order of
# endpoint descriptor appearance in the blob; the position of the pair
# of g_amd is derived from the blob itself, and each file is classified with the
# FUNCTIONFS_ENDPOINT_DESC ioctl (bulk = bmAttributes&3==2; IN/OUT by
# bEndpointAddress&0x80). If the ioctl fails, fallback to the classic indexes
# (FALLBACK_AMD_EP) that historically worked on c3/c4.
# ----------------------------------------------------------------------------
def _classify_ep_desc(desc):
    """Desc (9 B) of FUNCTIONFS_ENDPOINT_DESC -> 'o'|'i'|None (bulk only)."""
    if len(desc) < 4 or (desc[3] & 0x03) != 0x02:
        return None
    return "i" if desc[2] & 0x80 else "o"


def amd_ep_files(groups):
    """Indexes (1-based, epN file number) of the AMD IF bulk OUT/IN pair
    per the order of appearance in the blob (ep1..epN by appearance, f_fs
    kernel rule). Walks the chunks of each group counting EPs; inside
    g_amd the first EP is OUT and the second IN (blob declared by us).
    Returns (out_idx, in_idx) or (None, None) if the group is not present."""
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
    """Opens and classifies the AMD bulk pair. open_ep(name)->fd; ep_desc(fd)->9 B
    (FUNCTIONFS_ENDPOINT_DESC) or raises OSError; candidates: ep names
    (e.g. ('ep2','ep3')) derived from the blob. Returns (fd_out, fd_in) or
    (None, None).

    ep_desc=None -> trust the blob order (candidates[0]=OUT,
    candidates[1]=IN). MANDATORY before UDC bind: the ioctl
    FUNCTIONFS_ENDPOINT_DESC BLOCKS in ffs_epfile_wait_ep until the
    endpoint is enabled (gadget configured by the host) — calling it with the
    gadget unbound is a deadlock (bench bug of Dec 13).
    """
    if ep_desc is None:
        fds = []
        for name in candidates:
            try:
                fds.append(open_ep(name))
            except OSError:
                break
        if len(fds) == len(candidates):
            log.log("# AMD bulk pair by blob position "
                    f"(OUT={candidates[0]} IN={candidates[1]}, no ioctl)")
            return fds[0], fds[1]
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass
        # cosmetic 3: without ep_desc no classification is possible — exit
        # cleanly instead of falling into the ioctl block (TypeError: None callable)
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
        log.log(f"# AMD bulk pair discovered by descriptor "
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
        log.log(f"# ERROR: AMD bulk pair inaccessible (fallback {fo}/{fi}): {e}")
        return None, None
    log.log(f"# ep ioctl did not classify; AMD via fallback {fo}(OUT)/{fi}(IN)")
    return epo, epi


# ----------------------------------------------------------------------------
# P1: discovery of the HID INT IN endpoint on config 2 (the
# iAP2-over-HID downlink path). Same method as the AMD pair: the position is
# derived from the blob itself (g_hid declares ONE endpoint, interrupt IN 0x83) and the
# FUNCTIONFS_ENDPOINT_DESC ioctl verifies it. Tolerant: without HID there is no
# iAP2-over-HID, but bulk remains intact.
# ----------------------------------------------------------------------------
def _is_int_in(desc) -> bool:
    """Desc (blob chunk or ioctl 9 B): interrupt IN endpoint
    (bmAttributes&3==3 and bEndpointAddress&0x80)."""
    return len(desc) >= 4 and (desc[3] & 0x03) == 0x03 and bool(desc[2] & 0x80)


def hid_ep_files(groups):
    """Index (1-based, epN file) of the g_hid INT IN per the order of
    appearance in the blob (f_fs ep1..epN rule). None if there is no g_hid."""
    idx, in_i = 1, None
    for g in groups:
        chunks = g(0, True)
        if g is g_hid:
            for c in chunks:
                if c[1] == 0x05:            # only EPs consume numbering
                    if _is_int_in(c):
                        in_i = idx
                    idx += 1
        else:
            idx += sum(1 for c in chunks if c[1] == 0x05)
    return in_i


def discover_hid_in_ep(open_ep, ep_desc, log, ep_name):
    """Opens and classifies the HID INT IN. Returns fd or None (HID iAP2 off).

    ep_desc=None -> trust the blob position (before UDC bind
    the FUNCTIONFS_ENDPOINT_DESC ioctl blocks in ffs_epfile_wait_ep — see
    discover_amd_eps).
    """
    if not ep_name:
        log.log("# warning: the blob declares no HID INT IN; iAP2-over-HID OFF")
        return None
    try:
        fd = open_ep(ep_name)
    except OSError as e:
        log.log(f"# warning: could not open {ep_name} ({e}); iAP2-over-HID OFF")
        return None
    if ep_desc is None:
        log.log(f"# HID INT IN (iAP2-over-HID) by blob position "
                f"({ep_name}, no ioctl)")
        return fd
    try:
        if _is_int_in(ep_desc(fd)):
            log.log(f"# HID INT IN (iAP2-over-HID) discovered "
                    f"by descriptor ({ep_name} via ioctl)")
            return fd
    except OSError:
        # no ioctl: I trust the blob position (our blob declares exactly
        # the g_hid int IN there and nothing more)
        log.log(f"# ioctl did not classify {ep_name}; trusting the blob "
                "-> HID INT IN")
        return fd
    try:
        os.close(fd)
    except OSError:
        pass
    log.log(f"# warning: {ep_name} is not interrupt IN; iAP2-over-HID OFF")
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
    """Unmounts ALL functionfs instances on the system (they may remain from
    previous sniffer/responder runs with other names)."""
    try:
        for line in open("/proc/mounts"):
            parts = line.split()
            if len(parts) >= 3 and parts[2] == "functionfs":
                os.system(f"umount {parts[1]} 2>/dev/null")
    except OSError:
        pass


def cleanup(log):
    # cosmetic 5: orangecar gadget.rs order — first unbind the UDC,
    # THEN remove symlinks and unmount FFS
    stop_uac1_silence(log)    # option (b): clean kill of the audio keepalive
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
            # --msc-lun: clean rmmod of usb_f_mass_storage now without instances
            # (tolerant: if it fails, it stays loaded inert, does not break the next run)
            os.system(f"rmmod {MSC_MODULE} 2>/dev/null")
            return
        except OSError:
            time.sleep(1)
    os.system(f"rmmod {MSC_MODULE} 2>/dev/null")
    log.log("# warning: could not fully unmount the old gadget")


def setup_gadget(log, msc_lun=None):
    """REAL 4-config iPhone gadget (variant 7 PLAN_COCHE, orangecar
    recipe §1.2 hardware-proven): one FunctionFS instance per config, f_uac1 for the
    config 2 audio. The AMD IF FF/FE/02 (iAP2) lives in configs 2
    (UAC1-kernel + HID + AMD, like a real iPhone), 3 and 4, with the bulk pair
    located dynamically by descriptor in each instance.
    --msc-lun: adds mass_storage.usb0 to config 2, ALWAYS linked at the
    END (after uac1 and ffs.c2) so as NOT to alter the interface numbering
    the HU already knows (symlink order fixes usb_interface_id)."""
    os.system("modprobe libcomposite 2>/dev/null; modprobe usb_f_fs 2>/dev/null")
    have_uac1 = ensure_uac1_module(log)   # P2: modprobe with §2.4 params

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
    # extra string: pushes iConfiguration to index 5, like a real iPhone
    os.makedirs(f"{BASE}/strings/0x409/pad", exist_ok=True)
    w(f"{BASE}/strings/0x409/pad/s", "Apple Mobile Device")

    for cfg, label in CONFIG_LABELS.items():
        os.makedirs(f"{BASE}/configs/c.{cfg}/strings/0x409", exist_ok=True)
        w(f"{BASE}/configs/c.{cfg}/strings/0x409/configuration", label)
        w(f"{BASE}/configs/c.{cfg}/bmAttributes", "0xC0")
        w(f"{BASE}/configs/c.{cfg}/MaxPower", "500")

    funcs = f"{BASE}/functions"
    os.makedirs(funcs, exist_ok=True)
    # UNIQUE name per run: dodges zombie kernel ffs instances
    # (EBUSY invisible to listdir after previous runs)
    stamp = int(time.time() * 10) % 10**7
    while os.path.exists(f"{funcs}/ffs.c1s{stamp}") and stamp < 10**7 - 1:
        stamp += 1

    # config 2 UAC1 audio via kernel f_uac1 (orangecar: audio IFs 0/1
    # with conforming class descriptors; FFS cannot do 0x24).
    # sesion5 §6: ONE SINGLE rate (44100) + feature unit with mute/volume and
    # valid min/max/res (UAC1_CFGFS_ATTRS). _try_w is tolerant per attr:
    # on a kernel without p_volume_* it stays without FU (warning documented above).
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
            log.log(f"# warning: f_uac1 not available ({e}); config 2 with empty FFS audio")
            uac1 = None
    else:
        log.log("# warning: usb_f_uac1 module not available; "
                "config 2 with empty FFS audio")

    insts = {}
    # --msc-lun: create the mass_storage function BEFORE the links (to
    # link it at the end of c2). With flag OFF: None, ZERO configfs changes.
    msc = setup_msc_function(log, funcs, msc_lun) if msc_lun else None
    for cfg in CONFIG_LABELS:
        inst = f"c{cfg}s{stamp}"
        if os.path.exists(f"{funcs}/ffs.{inst}"):
            log.log("ERROR: no free ffs name")
            sys.exit(1)
        os.makedirs(f"{funcs}/ffs.{inst}")
        insts[cfg] = {"inst": inst, "label": CONFIG_LABELS[cfg],
                      "ep0": None, "epo": None, "epi": None, "epi_hid": None}
        # links in order = IF order in the config (uac1 before HID on c2)
        if cfg == 2 and uac1:
            os.symlink(f"{funcs}/{uac1}", f"{BASE}/configs/c.2/{uac1}")
        os.symlink(f"{funcs}/ffs.{inst}", f"{BASE}/configs/c.{cfg}/ffs.{inst}")
        # MSC LAST on c2: IFs 0..3 (uac1 0/1 + HID 2 + AMD 3) stay
        # intact and IF 4 is the new MSC bulk — the HU does not renumber it.
        if cfg == 2 and msc:
            os.symlink(f"{funcs}/{msc}", f"{BASE}/configs/c.2/{msc}")

    # mount the 4 instances BEFORE opening ep0 (verified sniffer pitfall)
    for cfg, d in insts.items():
        mnt = f"{FFS_MOUNT_PREFIX}-c{cfg}"
        os.makedirs(mnt, exist_ok=True)
        if not os.path.ismount(mnt) and \
                os.system(f"mount -t functionfs {d['inst']} {mnt}") != 0:
            log.log(f"ERROR: could not mount functionfs c{cfg}")
            sys.exit(1)

    # descriptors + strings to each ep0 BEFORE binding the UDC
    groups_by_cfg = dict(CONFIG_GROUPS)
    # config 2 ~real iPhone: audio (uac1 kernel or legacy FFS) + HID + AMD
    groups_by_cfg[2] = [g_hid, g_amd] if uac1 else [g_audio_legacy, g_hid, g_amd]
    for cfg, d in insts.items():
        d["ep0"] = fd = os.open(f"{FFS_MOUNT_PREFIX}-c{cfg}/ep0", os.O_RDWR)
        os.write(fd, build_ffs_descs(groups_by_cfg[cfg]))
        os.write(fd, build_ffs_strings())
    time.sleep(0.3)
    for cfg, d in insts.items():
        if open(f"{funcs}/ffs.{d['inst']}/ready").read().strip() != "1":
            log.log(f"ERROR: ffs c{cfg} did not reach ready")
            sys.exit(1)

    # AMD IF of configs 2/3/4: bulk pair located DYNAMICALLY (position
    # derived from the blob + bulk OUT/IN classification via FUNCTIONFS_ENDPOINT_DESC,
    # with fallback to the classic ep4/ep5 indexes — or ep2/ep3 on c2 — if the
    # ioctl fails)
    for cfg in IAP_CFGS:
        mnt = f"{FFS_MOUNT_PREFIX}-c{cfg}"
        co, ci = amd_ep_files(groups_by_cfg[cfg])

        def open_ep(name, _mnt=mnt):
            # O_NONBLOCK mandatory: FFS eps BLOCK in read/ioctl until
            # the endpoint is enabled (gadget configured); without host,
            # os.read hangs in ffs_epfile_wait_ep (bench bug of Dec 13).
            return os.open(f"{_mnt}/{name}", os.O_RDWR | os.O_NONBLOCK)

        def ep_desc(fd):
            buf = bytearray(9)
            fcntl.ioctl(fd, FFS_IOC_ENDPOINT_DESC, buf, True)
            return bytes(buf)

        insts[cfg]["epo"], insts[cfg]["epi"] = discover_amd_eps(
            open_ep, None, log, (f"ep{co}", f"ep{ci}"),
            FALLBACK_AMD_EP[cfg])
        if insts[cfg]["epo"] is None:
            log.log(f"ERROR: no AMD bulk pair on c{cfg}")
            sys.exit(1)

    # P1: HID INT IN on c2 (the iAP2-over-HID uplink path): ep file
    # derived from the blob (with uac1 kernel it is the FIRST FFS ep; in the
    # legacy fallback it is the second after the audio isoc) and verified with
    # the descriptor ioctl. Tolerant: if missing, iAP2 via bulk only.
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
        log.log("ERROR: no UDC")
        sys.exit(1)
    # P5: the IN EPs (bulk epi and HID INT IN) with O_NONBLOCK + EAGAIN-tolerant
    # writes (_write_nb) — a blocking os.write() before the host
    # polls IN would leave ep0 unserved indefinitely.
    for cfg in IAP_CFGS:
        for key in ("epi", "epi_hid"):
            fd = insts[cfg].get(key)
            if fd is not None:
                fcntl.fcntl(fd, fcntl.F_SETFL,
                            fcntl.fcntl(fd, fcntl.F_GETFL) | os.O_NONBLOCK)
    w(f"{BASE}/UDC", udcs[0])
    log.log(f"# 4-config iPhone gadget bound to {udcs[0]}: {MANUFACTURER} {PRODUCT} "
            f"05ac:12a8 bcdDevice {BCD_DEVICE}; configs: "
            + ", ".join(f"c{c}='{CONFIG_LABELS[c]}'" for c in sorted(CONFIG_LABELS))
            + (f"; MSC LUN{MSC_LUN}={msc_lun} on c2 ({msc})" if msc else ""))
    return insts


# ----------------------------------------------------------------------------
# Main loop
# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default="logs")
    ap.add_argument("--sim", metavar="HOST:PORT", help="TCP transport against fake_hu.py")
    ap.add_argument("--rounds", type=int, default=0, help="0 = infinite")
    ap.add_argument("--pause", type=float, default=5.0, help="pause between rounds (s)")
    ap.add_argument("--proactive", action="store_true",
                    help="B3: send proactive DETECT/SYN after ENABLE without "
                         "waiting for the host (experimentation; by default in Device "
                         "role the host DETECT is awaited)")
    gp = ap.add_mutually_exclusive_group()
    gp.add_argument("--carplay-no", dest="carplay", action="store_const",
                    const="no",
                    help="answer to the vendor question C0 53 ('tienes "
                         "CarPlay?' / 'do you have CarPlay?') = 00 00 00 00: real iPhone in iPod mode. "
                         "It is the DEFAULT VALUE: avoids the HU triggering the "
                         "CarPlay/role-switch flow the responder cannot "
                         "fulfill (report §2.4/P3)")
    gp.add_argument("--carplay-yes", dest="carplay", action="store_const",
                    const="yes",
                    help="answer to C0 53 = 01 00 00 00: advertises CarPlay "
                         "(pre-Dec-13 behavior; only to test whether the "
                         "HU only wakes up with declared capability)")
    ap.add_argument("--eap-probe", action="store_true",
                    help="eap_analisis §2.2: waits 3 s post-auth and walks "
                         "0xEA00 -> 8 s listen -> 0xEA01 -> 1.5 s pause per "
                         "announced EAP protocol (ea_sids 0x0001/2/3)")
    ap.add_argument("--eap-hold", metavar="HEX_PROTO_ID", default=None,
                    help="opens ONE EAP protocol (e.g. 0x22) with ea_sid=0x0001 "
                         "and keeps it indefinitely to browse HU menus "
                         "with the channel alive")
    ap.add_argument("--eap-send", metavar="HEXFRAME", default=None,
                    help="INJECT actively (build #8): app frame in "
                         "hex (e.g. '00A50B01...') sent via the EA "
                         "link session (0x0C) after each EA00 of the --eap-probe sweep "
                         " (or of --eap-hold); the HU reaction "
                         "stays in the log (EA<) and in its DLT. Implies sweep "
                         "if --eap-hold is not given")
    ap.add_argument("--msc-lun", metavar="FILE", default=None,
                    help="(optional, default OFF) image e.g. "
                         "toyo_ntfs.img as LUN0 of a function "
                         "mass_storage.usb0 added at the END of config 2 "
                         "(after uac1/ffs.c2, to not renumber the IFs the "
                         "HU already knows): tests the composite key f1, soft_vup seeing "
                         "the stick with the iPod session active. The image must "
                         "be UNMOUNTED from the Pi (the HU mounts it as media)")
    args = ap.parse_args()
    carplay_cap = CARPLAY_CAP_YES if args.carplay == "yes" else CARPLAY_CAP_NO
    eap_hold = None
    if args.eap_hold is not None:
        eap_hold = int(args.eap_hold, 16)
        if eap_hold == 0:
            ap.error("--eap-hold 0x0000 forbidden (ea_sid/proto 0 reserved)")
    eap_send = None
    if args.eap_send is not None:
        try:
            eap_send = bytes.fromhex(args.eap_send.replace(" ", ""))
        except ValueError:
            ap.error(f"--eap-send '{args.eap_send}': invalid hex")
        if not eap_send:
            ap.error("--eap-send: empty frame")
        if eap_hold is None:
            args.eap_probe = True   # injection implies sweep unless --eap-hold

    log = Logger(args.logs)
    log.log(f"# ep0 C0 53 -> {carplay_cap.hex()} "
            f"({'--carplay-yes' if args.carplay == 'yes' else '--carplay-no (default clean iPod)'})")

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
            log.log(f"===== round {rnd} =====")
            try:
                run_round(tr, log, proactive=(True if args.proactive else None),
                          eap_probe=args.eap_probe, eap_hold=eap_hold,
                          eap_send=eap_send)
            except LinkResetError as e:
                # C2: an RST resets ONLY the link — without rearming the gadget
                log.log(f"# peer RST ({e}) — link reset, gadget untouched")
            except ConnectionError as e:
                log.log(f"# link down: {e} — rearming gadget in 2 s")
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
                    # option (b): NO sys.exit (e.g. "no free ffs
                    # name" if the rearm collides with the HU SUSPEND/DISABLE)
                    # can kill the process — rearm with retries.
                    while True:
                        try:
                            insts = setup_gadget(log, msc_lun=args.msc_lun)
                            tr = FfsTransport(insts, log, carplay_cap=carplay_cap)
                            break
                        except SystemExit as se:
                            log.log(f"# rearm failed (sys.exit {se.code}) — "
                                    "retry in 5 s (eternal listen, "
                                    "process alive)")
                            time.sleep(5)
            except TimeoutError as e:
                log.log(f"# timeout: {e}")
            if args.rounds == 0 or rnd < args.rounds:
                # R4: serve ep0 during the pause between rounds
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
        log.log("# negotiation failed (silent HU) — see PLAN_COCHE.md variants")
        return
    sess = DeviceSession(link, log)
    if not sess.identify():
        log.log("# identification not completed")
    else:
        log.log("# identification OK")
        try:
            sess.authenticate()
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# auth aborted: {e}")
        try:
            sess.post_auth_burst()
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# post-auth burst aborted: {e}")
    if eap_probe or eap_hold is not None:
        try:
            _eap_phase(sess, log, eap_probe=eap_probe, eap_hold=eap_hold,
                       eap_send=eap_send)
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# EAP phase aborted: {e}")
            return
    # listen phase: log everything that comes, forever
    log.log("# in passive listen (logging all incoming traffic)...")
    asm = ControlAssembler()
    while True:
        # option (b): ETERNAL listen. Any TX/transport failure with the
        # bus in SUSPEND/DISABLE (the HU parks the iPod ~10 s after post-auth)
        # is logged and we CONTINUE. Only a real ENODEV (VBUS gone, flagged by
        # FfsTransport in vbus_gone) closes the round (main rearms the gadget).
        try:
            # eap_analisis §2.1 (MAXIMUM PRIORITY): drain link.pending BEFORE
            # _pump. Pending packets were already ACKed by
            # send_data(): do NOT re-ACK or discard them by pkt.seq == link.ack.
            from_pending = False
            if link.pending:
                pkt = link.pending.pop(0)
                from_pending = True
                log.log(f"# draining pending: {repr(pkt)} (seq already ACKed)")
            elif isinstance(tr, FfsTransport):
                # C1: ALL traffic goes through _pump (0x00 padding resync
                # and RST/DETECT/SYN handling), not by direct rxbuf decode.
                pkt = link._pump(0.3)
                if pkt is None:
                    continue
            else:
                pkt = link.recv(10.0)
                if pkt is None:
                    continue
            if pkt.ptype == PT_DETECT:
                link._echo_detects(pkt)   # R1: single echo, never the echo of the echo
                continue
            if pkt.ptype == PT_RST:
                log.log("# HU sent RST — reset of ONLY the link (C2)")
                raise LinkResetError("Peer RST in passive listening")
            if pkt.ptype in (PT_SYN, PT_SYNACK):
                log.log("# the peer renegotiates in the passive phase — restarting link")
                raise LinkResetError("renegotiation in passive listening")
            if not pkt.payload:
                continue
            _passive_process(link, tr, sess, asm, pkt, from_pending, log)
        except ConnectionError as e:
            if getattr(tr, "vbus_gone", False):
                raise                       # VBUS really gone: close round
            log.log(f"# TX failed with the bus SUSPENDed/DISABLEed "
                    f"(HU parked the iPod): {e} — ETERNAL listen, I continue")
        except (TimeoutError, OSError, ValueError) as e:
            log.log(f"# listen: iteration error ({type(e).__name__}: {e}) "
                    "discarded — continuing")


def _passive_process(link, tr, sess, asm, pkt, from_pending, log):
    """One iteration of the passive listen (ACK + dump + answers). May
    raise ConnectionError/TimeoutError if TX fails with the bus in
    SUSPEND/DISABLE (HU parks the iPod): the caller logs it and continues
    (ETERNAL listen) unless it is VBUS really gone."""
    # ACK of the incoming DATA (recv semantics, with R3 dedupe) — unless
    # it comes from pending (already ACKed by send_data)
    if not from_pending and pkt.ptype in (PT_ACK, 0x00):
        if pkt.seq == (link.ack + 1) & 0xFF:
            link.ack = pkt.seq
        elif pkt.seq == link.ack:
            link.send_ack_only()      # duplicate
            return
        link.send_ack_only()
    # eap_analisis §2.2: full dump of non-Control sessions
    if pkt.session != link.ctrl_session:
        _dump_nonctrl_session(link, pkt)
        return
    asm.push(pkt.payload)
    for msg_id, params in asm.drain():
        log.log(f"# <= {MSG_NAMES.get(msg_id, hex(msg_id))} "
                f"params={[(hex(p), d[:40].hex()) for p, d in params]}")
        # C6: answer the HU post-auth subscriptions
        for rid, rparams in subscription_replies(msg_id, params):
            sess._send_ctl(rid, rparams)


def _dump_nonctrl_session(link, pkt):
    """eap_analisis §2.2: UNtruncated hexdump of EA (0x0C) and FT (0x0B) sessions."""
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
        link.log.hex("SES<", pkt.payload, f"unknown non-Control session "
                     f"sess={pkt.session:02x}")


def _eap_listen(sess, seconds, tag):
    """EAP listen loop: serves pending + Control + EA/FT, logs everything."""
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
                # ACK of the incoming DATA (recv semantics, with R3 dedupe)
                if pkt.seq == (link.ack + 1) & 0xFF:
                    link.ack = pkt.seq
                elif pkt.seq == link.ack:
                    link.send_ack_only()   # duplicate
                    continue
                link.send_ack_only()
        if pkt.ptype == PT_RST:
            raise LinkResetError("RST during EAP listen")
        if pkt.ptype in (PT_SYN, PT_SYNACK):
            raise LinkResetError("renegotiation during EAP listen")
        if not pkt.payload:
            continue
        # option (b): ETERNAL listen also in EAP — a TX failure with the
        # bus in SUSPEND/DISABLE (HU parks) is logged and continued; only
        # a real ENODEV (VBUS gone) exits.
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
            sess.log.log(f"# TX failed with the bus SUSPENDed/DISABLEed "
                         f"(HU parked): {e} — ETERNAL EAP listen, I continue")
        except (TimeoutError, OSError, ValueError) as e:
            sess.log.log(f"# EAP listen: iteration error "
                         f"({type(e).__name__}: {e}) discarded — continuing")


def _eap_send_frame(sess, log, ea_sid, data):
    """Build #8: active injection of the first app frame via the EA
    link session (0x0C). The HU reaction (if any) is logged by the listen
    as EA< and also stays in the HU DLT (iap2_service routes the
    datagram to the protocol app)."""
    log.log(f"# EA> INJECTION ea_sid={ea_sid:#06x} {len(data)}B: {data.hex()}")
    try:
        sess.send_ea_data(ea_sid, data)
        log.log("# EA> datagram sent via 0x0C (link ACK in the log)")
    except (TimeoutError, ConnectionError, LinkResetError) as e:
        log.log(f"# EA> INJECTION failed: {type(e).__name__}: {e} — continuing")


def _eap_phase(sess, log, eap_probe=False, eap_hold=None, eap_send=None):
    """eap_analisis §2.2: --eap-probe (sequential sweep) and --eap-hold;
    build #8: --eap-send injects <data> after each EA00."""
    if not sess.ea_protocols:
        log.log("# no EAP protocols announced by the HU (param 0x000A)")
        return
    if sess.link.ea_link_session is None:
        log.log("# warning: the peer SYN declares no EA session (type 2); "
                "application data cannot go out via link")
    # initial wait: let the HU stabilize (post-auth subscriptions)
    log.log(f"# EAP: 3.0 s post-auth wait (draining pending)")
    _eap_listen(sess, 3.0, "warmup")
    if eap_hold is not None:
        proto_id = eap_hold
        entry = next((p for p in sess.ea_protocols if p[0] == proto_id), None)
        name = entry[1] if entry else "?"
        log.log(f"# EAP hold: opening proto {proto_id:#04x} ({name}) "
                "indefinitely")
        sess.start_ea(proto_id, 0x0001)
        if eap_send is not None:
            _eap_send_frame(sess, log, 0x0001, eap_send)
        _eap_listen(sess, 1e9, "hold")
        return
    # --eap-probe: sequential sweep with ea_sids 0x0001/2/3 (never 0x0000)
    for i, (proto_id, name, _ma, _nt) in enumerate(sess.ea_protocols):
        ea_sid = i + 1                    # 0x0001, 0x0002, 0x0003...
        log.log(f"# EAP probe: EA00 proto={proto_id:#04x} ({name}) "
                f"ea_sid={ea_sid:#06x}")
        try:
            sess.start_ea(proto_id, ea_sid)
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# EA00 failed for {name}: {e}")
            continue
        if eap_send is not None:
            _eap_send_frame(sess, log, ea_sid, eap_send)
        _eap_listen(sess, 8.0, f"probe {name}")
        try:
            sess.stop_ea(ea_sid)
        except (TimeoutError, ConnectionError, LinkResetError) as e:
            log.log(f"# EA01 failed for {name}: {e}")
        time.sleep(1.5)
    log.log("# EAP probe finished for all announced protocols")


if __name__ == "__main__":
    sys.exit(main())
