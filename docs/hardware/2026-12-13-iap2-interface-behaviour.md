# iAP2 / iPod interface behaviour of the Denso CP1 HU (GR86)

**Reference unit:** Toyota GR86 (Europe), Denso HU `TG7CMM130-680`, project `CP1CCU`.
Findings verified against the HU's own diagnostic logs (DLT) and on-screen behaviour during USB
sessions with a custom USB gadget (Raspberry Pi 4, configfs + FunctionFS, emulating `05ac:12a8` «iPhone»).

---

## 1. The HU completes the full iAP2 handshake with a custom gadget

A USB gadget that emulates an Apple iPhone (`05ac:12a8`) makes the HU complete the **whole iAP2
handshake by itself**, without an iPod screen in between:

- DETECT `FF 55 02 00 EE 10` → MFi/authentication OK (`AuthenticationGetCertificate`, challenge/response)
- `1D01` device-info: the HU announces Control 0x0A v1, FileTransfer 0x0B v1, EAP 0x0C v1
- EA00 opens EAP sessions for the announced protocols
- The HU sends **playback buttons (Consumer Page 0x6802)** — the link sustains bursts of 9 packets

## 2. Session sustainability (root cause of the ~10 s drops)

The shorter runs logged an audio frequency error. Later runs changed the advertised frequency, feature-unit range, responder, media library and keepalive together. The comparison establishes the combined result; individual causes remain unresolved.

With that fix plus a bus-SUSPEND-immune responder, a fake media library (4C01 with one track +
5001 NowPlaying `Playing`) and an audio keepalive (silence via ALSA to `f_uac1`), the `05ac:12a8`
session was sustained for **190 s** (and 101 s on a second pass), with no ~10 s disconnect. The HU
processed the library up to the `Play` state (`ippiAP2Play`). Two warnings remain unaddressed
(`USBDeviceModeAudioInformation: Unknown Parameter ID:1/ID:2`).

## 3. EAP does not install anything (strict whitelist)

- EA00 opens a session for the protocols announced in the 1D01 (on this unit: 0x21 NaviCon,
  0x22 aha base, 0x23 aha prot0).
- **Zero data flows back over 0x0C** for any of them, even with long listening: the EAP apps are
  **passive** — the phone leads, they never speak first.
- **Whitelist test:** EA00 with an unannounced id `0x7F` → the HU answers
  `Invalid iAP2ExternalAccesoryProtocolIdentifier:127` + `No application registered`. The whitelist
  is **strict** and equals the 1D01 of this unit/build.
- Nuance: the EAP set **varies by build/market** (a 2023 log ring shows EAP(3..9)), so the accepted
  set is per-unit, not global.
- Oracle caveat: the **link-level ACK arrives for every id** (it does not discriminate); real
  acceptance is app-level and only the broker grants it. The ACK is not an oracle; the DLT is.

**Verdict: iAP2/EAP is not an installation channel** — broker without write access + updater without
an iAP2 hook + strict protocol whitelist.

## 4. Composite behaviour (iPod activation + MSC)

After an iPod/iAP2 session, the **same gadget re-enumerates as MSC** (in the HU kernel:
`iPhone` → `File-Stor Gadget` on the same port) and **the updater detects it**: it mounts
`/media/usb-sda1-*`, finds `REPRO_MNG.csv`, and reads the domain folders. With a stub package,
`Rpanz_analyze_package_media` aborts with `0xfffffffe` / `verchk_result 24` (`ver_after:[]` empty in
all domains) — the failing gate is the **package analysis**, not detection, the CSV or the assy.

The session used a project gadget. The behavior of a commercial accessory remains unverified.

## 5. Platform (from the firmware itself)

The rootfs `/etc/issue`: **not** Renesas R-Car. It is **ADIT `gr-mrb-64` on Intel x86-64**
(`corei7-64`, i915 graphics, QNX hypervisor `inte-qnx_g27.5-G3-MC0`, kernel `4.9.52-i915-gvt_qnx`).
Linux is a **guest** via i915-GVT. See the platform/architecture doc for the full boot chain.

## 6. Debug console (UART)

The CP1.5 rootfs ships `serial-getty-ttySC0.service` = `agetty --autologin root -L 115200 ttySC0
vt100` → a **root shell without password** on the UART, plus `tty-console.service` (a second direct
bash console, «ADIT Platform normal mode»). `/etc/securetty` is empty (does not affect autologin);
the RSA secure-boot only covers the update, not the console.

> **Supersedes (GR86 US v14, 2026-12-19):** on the GR86 US build the passwordless serial root console
> **ships DISABLED** — `serial-getty-ttySC0.service` is not linked into any boot target, the
> `sc16is7xx` driver loader is not enabled, the guest cmdline has no `console=`, and the emulated 8250
> COM1 is wired to `>/dev/null` in `linux.config_1`. Serial root is an install-time option (one unit
> enable), not a factory door left open. The CP1.5 text above stays valid for CP1.5. Source:
> research `findings.md` §8.1; see also
> [2026-12-17-us-gr86-access-posture-vs-cp15.md](2026-12-17-us-gr86-access-posture-vs-cp15.md) §1.

The physical UARTs are **PCI 16550 on the QNX side** (`devc-serpci`): `ser1` = `xm_uartbridge`
(bridges the Linux guest console to a physical UART — where the root shell appears), `ser3` = data,
DLT over `ttyS0`. ⚠️ Logic level is likely **~1.8 V (Intel LPSS), not 3.3 V** — a level-shifter is
mandatory. No public pinout exists for this board; identify TX by its boot banner at 115200 8N1 and
GND by continuity to the chassis.
