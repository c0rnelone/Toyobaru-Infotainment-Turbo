#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
dlt_parser.py — Parser for the Denso CP1 head-unit "DLT" log files (DN_IPOD / DN_TEL).

============================================================================
 WHAT THIS IS
============================================================================
The GR86 / Denso CP1 head unit exports diagnostic logs as files named
``DN_<domain>.<n>.dlt`` (e.g. ``DN_IPOD.15.dlt``, ``DN_TEL.385.dlt``).  They
are usually described as "DLT" (Diagnostic Log and Trace, the AUTOSAR/GENIVI/
COVESA standard), and they reuse the ``DLT\\x01`` magic — **but the byte layout
is NOT the standard COVESA DLT wire/storage format.**  It is a Denso
proprietary *per-record* storage variant.  This was reverse-engineered
byte-by-byte from the session-5 export (96 files, ~24 MB, 2026-12-13).

Verified facts about the real format (vs. the generic DLT hypothesis):
  * There is NO per-message HTYP / standard-header / extended-header.
  * There is NO zlib compression anywhere (tested: 0 decompressible streams).
    The payload is a *structured binary* argument list, which is why ``strings``
    finds almost nothing: the interesting values live in typed records.
  * Every record is prefixed by its own ``DLT\\x01`` magic (not once per file).

============================================================================
 VERIFIED RECORD LAYOUT  (little-endian unless noted)
============================================================================
  off  size  field
  ---  ----  -----------------------------------------------------------
   0    4    magic  "DLT\\x01"
   4    4    u32    wall-clock seconds (Unix).  UNRELIABLE across boots:
              the HU boots with clock=2018-01-01 and jumps when GPS/NTP syncs.
              Monotonic *within* a boot/file.  (see .timestamp / .mono_ok)
   8    4    u32    microseconds within the second  (0 .. 999999)
  12    4    char   ECU id  = "ECU2"
  16    1    char   0x3D marker ('=')
  17    2    u16    sequence number (resets at each logging-session boundary)
  19    1    char   subtype/level byte (varies: 'G','f','8','<', ...)
  20    4    char   ECU id repeated = "ECU2"
  24    2    u16    0x0000
  26    2    u16be  "X" session/group id  (echoed byte-swapped as u16le at
              payload[3:5]); constant within a burst
  28    6    bytes  assorted (28:30 increments slowly; 30:32 fast counter;
              32:34 == 0x41 0x06 for IPOD, 0x41 0x02 for TEL/TRIM)
  34    9    char   app-id / context, 9 bytes.  Observed values:
              "DIPD2IPDC" (iPod/iAP2 stack), "TELS2TL1C" (tel stack),
              "TRIM2TRMC" (trim)
  43    ...  payload  (see below)

  Header is a FIXED 43 bytes.  payload = record[43:].

============================================================================
 PAYLOAD LAYOUT
============================================================================
  payload[0:3]   = 00 00 00
  payload[3:5]   = u16le  "X"  (byte-swapped echo of header[26:28])
  payload[5:8]   = 00 00 00
  payload[8]     = fmt   (0x02 = plain text, 0x04 = typed-entry list)
  payload[9:13]  = sub-fields; payload[11:13] = u16le length of the data that
                   follows for fmt=0x02 (and for some fmt=0x04 text records)
  payload[13:]   = data

  fmt = 0x02 (only app "TRIM2TRMC"):  data is a NUL-terminated text string.
  fmt = 0x04 (everything else):       data is a list of typed entries:

        04 00 00  <NN:u16le>  <LL:u8>  <data: LL bytes>   (repeated)

      NN = event/parameter type id, LL = data length.  The data of many
      entries is itself a set of NUL-terminated ASCII strings (USB vid/pid,
      ALSA device, device name, serial...).  Entry framing is only reliable
      when aligned; .texts() below therefore also scans the raw payload for
      printable runs, which never desyncs.

  NOTE: NN ids are Denso-internal.  Without the vendor message catalog they
  cannot be mapped to source-code log strings; the broker's EAP/iAP2 text
  ("Received iAP2StartExternalAccessoryProtocolSession", etc.) is NOT present
  in these files in any form (verified by exhaustive fragment search).

============================================================================
 USAGE
============================================================================
  Library:
      from dlt_parser import parse_file, iter_records, file_stats
      for rec in iter_records(open("DN_IPOD.15.dlt","rb").read()):
          print(rec.when(), rec.appid, rec.texts())
      st = file_stats(parse_file("DN_IPOD.15.dlt"))

  CLI:
      python3 dlt_parser.py DN_IPOD.15.dlt --stats
      python3 dlt_parser.py DN_*.dlt --grep 05ac --timeline
      python3 dlt_parser.py DN_IPOD.15.dlt --json out.jsonl

  Pure Python standard library (struct, re, zlib, datetime, json, glob).
============================================================================
"""
from __future__ import annotations
import re, struct, sys, json, glob, datetime, argparse

MAGIC = b"DLT\x01"
HDRLEN = 43
APPIDS = {b"DIPD2IPDC": "iPod/iAP2 stack", b"TELS2TL1C": "tel stack",
          b"TRIM2TRMC": "trim"}
# header bytes that must hold for a candidate record start to be accepted
_ECU1, _ECU2, _MARK = b"ECU2", b"ECU2", 0x3D

class Record:
    __slots__ = ("off","raw","sec","us","seq","sub","X","mid","appid","appid_name",
                 "fmt","payload","_texts")
    def __init__(self, off, raw):
        self.off = off
        self.raw = raw
        self.sec  = struct.unpack_from("<I", raw, 4)[0]
        self.us   = struct.unpack_from("<I", raw, 8)[0]
        self.seq  = struct.unpack_from("<H", raw, 17)[0]
        self.sub  = raw[19]
        self.X    = struct.unpack_from(">H", raw, 26)[0]
        self.mid  = raw[28:34]
        self.appid = raw[34:43]
        self.appid_name = APPIDS.get(self.appid, self.appid.decode("latin1"))
        self.payload = raw[HDRLEN:]
        self.fmt = self.payload[8] if len(self.payload) > 8 else None
        self._texts = None
    def when(self):
        """Best-effort wall-clock datetime (UTC). Unreliable across boots."""
        try:
            return datetime.datetime.fromtimestamp(self.sec, datetime.UTC) \
                   + datetime.timedelta(microseconds=self.us)
        except (OverflowError, OSError, ValueError):
            return None
    def mono_us(self):
        """Monotonic-ish microsecond value (sec*1e6+us) for ordering."""
        return self.sec * 1_000_000 + self.us
    def texts(self):
        """Printable ASCII runs (>=3 chars) found anywhere in the payload."""
        if self._texts is None:
            out = []
            for m in re.finditer(rb"[\x20-\x7e]{3,}", self.payload):
                s = m.group().decode("ascii")
                if s not in ("ECU2",) and not s.startswith(("DIPD2","TELS2","TRIM2")):
                    out.append(s)
            self._texts = out
        return self._texts
    def entries(self):
        """Yield (NN, data) typed entries from payload[13:] (best effort)."""
        body = self.payload[13:]
        i, n = 0, len(body)
        while i < n - 5:
            if body[i:i+3] == b"\x04\x00\x00":
                nn = struct.unpack_from("<H", body, i+3)[0]
                ll = body[i+5]
                if i + 6 + ll <= n:
                    yield nn, body[i+6:i+6+ll]
                    i += 6 + ll
                    continue
            i += 1
    def __repr__(self):
        w = self.when()
        ws = w.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] if w else "?"
        return (f"<Record @{self.off} {ws} app={self.appid_name} seq={self.seq} "
                f"fmt={self.fmt and hex(self.fmt)} texts={self.texts()[:4]}>")

def _header_ok(raw):
    """Validate a candidate record start; used for resync."""
    if len(raw) < HDRLEN + 1:
        return False
    return (raw[12:16] == _ECU1 and raw[16] == _MARK and raw[20:24] == _ECU2
            and all(32 <= c < 127 for c in raw[34:43]))

def iter_records(data, resync=True):
    """Yield Record objects from a bytes buffer.

    Splits on the DLT\\x01 magic.  With resync=True a candidate whose fixed
    header does not validate is treated as a false magic inside a payload and
    skipped (the bytes stay attached to the previous record).
    """
    offs = [m.start() for m in re.finditer(re.escape(MAGIC), data)]
    offs.append(len(data))
    prev_bad = 0
    for i in range(len(offs) - 1):
        raw = data[offs[i]:offs[i+1]]
        if not _header_ok(raw):
            if resync:
                prev_bad += 1
                continue
            # keep going anyway; caller sees a possibly-garbage record
        yield Record(offs[i], raw)

def parse_file(path, resync=True):
    with open(path, "rb") as fh:
        return list(iter_records(fh.read(), resync=resync))

def file_stats(records):
    from collections import Counter
    apps = Counter(r.appid_name for r in records)
    fmts = Counter(r.fmt for r in records)
    text_recs = sum(1 for r in records if r.texts())
    secs = [r.sec for r in records]
    return {
        "n_records": len(records),
        "apps": dict(apps),
        "fmt": {hex(k) if k is not None else None: v for k, v in fmts.items()},
        "records_with_text": text_recs,
        "sec_min": min(secs) if secs else None,
        "sec_max": max(secs) if secs else None,
        "time_start": datetime.datetime.fromtimestamp(min(secs), datetime.UTC).isoformat() if secs else None,
        "time_end": datetime.datetime.fromtimestamp(max(secs), datetime.UTC).isoformat() if secs else None,
    }

def main():
    ap = argparse.ArgumentParser(description="Denso CP1 DLT parser")
    ap.add_argument("files", nargs="+", help=".dlt files (globs ok)")
    ap.add_argument("--stats", action="store_true", help="print per-file stats")
    ap.add_argument("--grep", help="only print records whose payload contains PATTERN")
    ap.add_argument("--timeline", action="store_true", help="sort+print time-ordered text events")
    ap.add_argument("--json", help="write decoded records to a JSONL file")
    args = ap.parse_args()

    files = []
    for pat in args.files:
        files.extend(sorted(glob.glob(pat)) if any(c in pat for c in "*?[") else [pat])

    all_recs = []
    for fn in files:
        recs = parse_file(fn)
        all_recs.extend(recs)
        if args.stats:
            print(f"# {fn}: {json.dumps(file_stats(recs))}")
        if args.json:
            with open(args.json, "a") as out:
                for r in recs:
                    out.write(json.dumps({
                        "file": fn, "off": r.off, "sec": r.sec, "us": r.us,
                        "seq": r.seq, "appid": r.appid.decode("latin1"),
                        "fmt": r.fmt, "texts": r.texts(),
                    }) + "\n")

    if args.grep:
        pat = args.grep.encode()
        for r in all_recs:
            if pat in r.payload:
                w = r.when()
                print(f"{w:%Y-%m-%d %H:%M:%S.%f}"[:-3] if w else "?",
                      r.appid_name, r.texts())
    if args.timeline:
        evs = [(r.mono_us(), r) for r in all_recs if r.texts()]
        evs.sort(key=lambda x: x[0])
        for _, r in evs:
            w = r.when()
            print(f"{w:%Y-%m-%d %H:%M:%S.%f}"[:-3] if w else "?",
                  f"seq={r.seq:<4}", r.appid_name, r.texts())
    if not (args.stats or args.grep or args.timeline or args.json):
        for r in all_recs[:50]:
            print(r)

if __name__ == "__main__":
    main()