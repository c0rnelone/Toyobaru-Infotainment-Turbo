# iAP2 framing test suite — clean-environment run (2026-12-18)

Reproducible run of `test_framing.py` (the 336-test offline suite for the iAP2 responder)
per issue #36: dependency versions, exact commands and results, on synthetic inputs only
(no hardware, no unit, no private traces — the peer is `fake_hu.py` and the device serial
is a deliberate fake).

## Environment

| Item | Value |
|---|---|
| OS | Linux 7.0.0-48-generic (x86_64) |
| Python | 3.14.9 |
| Dependencies | **stdlib only** (`os`, `struct`, `subprocess`, `sys`, `time`, `threading`, `socket`) — no third-party packages |
| Duration | ~52 s |

## Commands

```sh
cd tools/iap-responder
python3 test_framing.py                     # standard run
env -i PATH=/usr/bin:/bin HOME=/tmp python3 test_framing.py   # clean environment (no inherited env)
```

## Results

Three runs (standard, clean-environment, timed) — identical outcome:

```
=== 336 ok, 0 failures ===
```

- Exit code 0 on every run.
- Coverage: iAP2 framing (SYN/SYNACK/ACK/EAK/RST, checksums), link-layer negotiation,
  control messages and parameters, IDENT handshake (0x36/0x37/0x3A), the 4 USB
  configurations (c1–c4, full- and high-speed descriptor variants), HID link framing and
  retries, EAP sessions, MSC (mass-storage LUN), SUSPEND/RESUME.
- **Negative-input coverage** (malformed / truncated synthetic inputs, controlled errors):
  corrupt packet header rejected, corrupt payload rejected, truncated `wLength` responses,
  HID packets split across broken reads, broken INT-IN endpoint (EPIPE → bulk fallback,
  no exception), negotiate surviving a broken probe. All asserted `ok`.
- End-to-end check: the responder completes the full iAP2 handshake against the simulated
  peer (`fake_hu.py`) — `E2E OK`.

## Reproducing

Any Linux host with Python 3 (3.x, stdlib only) reproduces the run above. The suite never
touches USB hardware, the filesystem outside the working directory, or the network loopback
beyond the simulated peer socket.
