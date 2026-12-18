# Hardware & interfaces — living doc

Current state of the physical/interface knowledge: USB/iAP2 behaviour, the units observed in the project, and the access posture differences between builds. Deep dives are the dated notes in this folder (evidence log at the bottom).

## Verified state [V]

### USB / iAP2 interface (live sessions with a custom gadget)
- A gadget emulating an Apple iPhone (`05ac:12a8`) makes the HU complete the **whole iAP2 handshake by itself** (DETECT → MFi auth challenge/response → device info → playback buttons). No iPod screen needed.
- **Session sustainability:** the ~10 s drops were a UAC1 problem — the HU's `snd-usb-audio` fails when the interface announces 48000 Hz without min/max. Fix: UAC1 at **44100 only** + feature-unit with valid min/max. With that + a bus-suspend-immune responder + fake library + audio keepalive, sessions sustained 190 s and the HU processed the library up to `Play`.
- **EAP is a strict per-build whitelist** (this unit announces 0x21 NaviCon, 0x22 aha base, 0x23 aha prot0; the set varies by market/build). Unannounced ids are rejected at app level. The link-level ACK is **not** an oracle — it arrives for every id; only the DLT log discriminates.
- **Verdict: iAP2/EAP is not an installation channel** — broker without write access + updater without an iAP2 hook + strict whitelist.
- **Composite behaviour:** after an iPod/iAP2 session the same gadget re-enumerates as MSC and the updater picks it up (mounts `/media/usb-sda1-*`, reads the CSV and domain folders). This is the mechanism a commercial accessory-key product uses. The base package is **not** the blocker: the US v14 CSV covers the EU assy family (4 rows → `TG7CMM`), so a cross-flash needs a custom package with a one-field MSOC edit (`TG7CMM`→`TG1CMM`) + the `TG1CMM` payload — gates pass. What remains open is **everything after install** (STC confirm, MET link, tuner DAB/SXM, units/language) and the real unit dump: [crossflash preflight](../updater/2026-12-17-crossflash-us-eu-preflight.md) (incl. its correction), [US v14 gate parity](../updater/2026-12-17-us-tg1cmm-v14-updater-gate-parity.md).
- Platform (from the firmware itself): ADIT `gr-mrb-64` on **Intel x86-64**, QNX hypervisor, guest kernel `4.9.52-i915-gvt_qnx` — not Renesas R-Car.
- **Debug console (UART):** the CP1.5 rootfs ships `agetty --autologin root` on `ttySC0` → passwordless root shell. The **US build ships the serial root console disabled** (correction to the CP1.5 assumption).

### Access posture — US build vs CP1.5 [V/I]
- US build: sshd on :5657 with an empty-password account; world-writable service scripts + CA stores (configuration-level privesc chain); `eth_debug` network fully plumbed but gated on the kenpro boot factor; CarPlay-WiFi AP never starts on stock. Full detail: [us-gr86-access-posture-vs-cp15](2026-12-17-us-gr86-access-posture-vs-cp15.md).

### Units observed in the project
| Unit | Region | HU software | Notes |
|---|---|---|---|
| GR86 (reference) | Europe | `TG7CMM130-680` | NAVI + CLARION; read from System Information menu + DLT |
| GR86 (collaborator A) | unknown (Spanish UI) | `T41CMM121-870` | v10 — the most update-behind unit known; best live test of the detection path |

Mapping against T-SB-0110-24 Rev1 (thresholds, OTA ladder): [observed-hu-software-versions](2026-12-15-observed-hu-software-versions.md).
Community registry of observed/bench-tested versions — add your unit with a PR: [version-matrix.md](version-matrix.md).

## Open questions [GAP]
- Collaborator A: model year / registration country / navigation presence.
- ~~SOS/eCall antenna fault~~ — **out of scope** (project decision 2026-12-18): eCall/SOS diagnostics are handled in a separate project; this repo does not track them. (Historical note: the DTC lives in the DCM's ECU, not the HU.)

## Tools
- `tools/iap-responder/` — iAP2 device-side responder (stdlib-only) + `fake_hu.py` loopback + framing test suite (clean-environment run: PR #61; the suite runs in CI on every PR — `.github/workflows/offline-tests.yml`, PR #72).

## Evidence log
- 2026-12-13 [iAP2 interface behaviour](2026-12-13-iap2-interface-behaviour.md)
- 2026-12-15 [observed HU software versions](2026-12-15-observed-hu-software-versions.md)
- 2026-12-17 [US access posture vs CP1.5](2026-12-17-us-gr86-access-posture-vs-cp15.md)
