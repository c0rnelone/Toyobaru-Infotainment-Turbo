# Car session #7: iAP2 channel conquered, composite confirmed and extraction path

**2026-12-13.** Unit: Denso CP1, GR86 2023, firmware `TG7CMM130-680`. Material: car sessions
#5–#7 of Dec 13 (iAP2 responder build on Raspberry Pi 4), HU DLT, CP1.5 rootfs in `ro`,
Denso OSS 2022 sources (Wayback) and cross audits (Opus, agy/Gemini, Qwen).

---

## 1. The HU treats us as a real iPhone (verified in DLT and on screen)

The iAP2 responder (configfs + FunctionFS, 4 configurations, emulating `05ac:12a8` «iPhone») makes
the HU complete **the whole iAP2 handshake by itself**, without an iPod screen in between:

- DETECT `FF 55 02 00 EE 10` → MFi/authentication OK (`AuthenticationGetCertificate`, challenge/response)
- `1D01` device-info: the HU announces Control 0x0A v1, FileTransfer 0x0B v1, EAP 0x0C v1
- EA00 opens EAP sessions for the 3 announced protocols (see §2)
- In #5 the HU went as far as sending **playback buttons (Consumer Page 0x6802)** — the link sustained
  bursts of 9 packets

### Build #7: the session is no longer cut at ~10 s

Root cause of the drops (closed in #5–#6, **corrects the VBUS hypothesis**: the HU's
`snd-usb-audio` fails with our UAC1 interface (`cannot set freq 48000`, no min/max) → the HU parks/re-enumerates.
Fix: UAC1 **44100 only** + feature unit with min/max.

Build #7 additionally adds:

- **Bus SUSPEND immune** (the process no longer exits; it resumes on RESUME)
- **Fake library** (4C01 MediaLibraryInformation with 1 track + 5001 NowPlaying `Playing`)
- **Audio keepalive** (silence via ALSA to `f_uac1` while there is a session)

**Result in #7** (HU DN_DMESG): the `05ac:12a8` session lasted **190 s** and then **101 s**, without
a ~10 s disconnect. Acceptance criterion (>60 s) exceeded. The HU processed the library until it entered
the `Play` state (`ippiAP2Play`), with two warnings of ours still not fixed
(`USBDeviceModeAudioInformation: Unknown Parameter ID:1/ID:2`).

## 2. Track 1 closed: EAP installs nothing (verified, double evidence)

EAP sweep with sustained sessions:

- `EA00` opens a session for **0x21 NaviCon, 0x22 aha base, 0x23 aha prot0** (the 3 announced in the 1D01)
- **Zero data over 0x0C in all 3**, even with long listening: the apps are **passive**; the phone
  leads. No spontaneous traffic from NaviCon or Aha.
- **Whitelist test**: `EA00` with unannounced id `0x7F` → the HU answers
  `Invalid iAP2ExternalAccesoryProtocolIdentifier:127` + `No application registered`
  (`DN_ADIT_SPI`, readable text). **Strict whitelist** = the 1D01 of THIS unit/build.
- Rigor nuance: the EAP set **varies by build/market** (2023 DLT ring = EAP(3..9)), so
  «(a) dead» holds for this unit, without over-generalizing.
- Careful with the oracle: the **link ACK arrives for all ids** (it does not discriminate); real acceptance
  is app-level and only the broker gives it. The ACK is not an oracle; the DLT is.

**Verdict: iAP2/EAP is NOT an installation channel.** Broker without writing + updater without iAP2 hook +
strict whitelist → triple convergence.

## 3. Track 2: composite demonstrated end-to-end (up to the package gate)

In #7, after the iPod session, **the same gadget re-enumerates as MSC** (in the HU kernel you see
`iPhone` → `File-Stor Gadget` on the same port 1-1.2) and **the updater detects it**:

- mounts `/media/usb-sda1-*`, finds `REPRO_MNG.csv`, reads `AUDIO/TESTAUD/HASHLIST.DAT`
- **`Rpanz_analyze_package_media` aborts with `0xfffffffe` / `verchk_result 24`, `ver_after:[]` empty
  in all domains** — the gate that fails is the **package analysis**, not the detection, nor the
  CSV, nor the assy. The TESTAUD stub is not a valid pkg.

Conclusion: **RankTec = composite** (iPod/iAP2 = activation + rebased MSC that the updater detects and
analyzes). The single bottleneck is the **GR86 base pkg** (the rebased LRFS). The `verupkind` table was
validated live: TG7CMM130-680 (NAVI), CLARION 100023 (audio kind8), VCPU F41CHV081-280 (kind4).

## 4. Platform correction (from the firmware itself)

The rootfs `/etc/issue`: **NOT Renesas R-Car**. It is **ADIT `gr-mrb-64` on Intel x86-64**
(`corei7-64`, i915 graphics, QNX hypervisor `inte-qnx_g27.5-G3-MC0`, kernel `4.9.52-i915-gvt_qnx`).
Linux is a **guest** via i915-GVT. This matters for the UART (§5) and explains platform oddities.

## 5. Extraction path for the base pkg: Plan A (key) / Plan B (UART)

### Plan B — UART autologin-root (verified in the CP1.5 rootfs)

- `serial-getty-ttySC0.service`: `agetty --autologin root -L 115200 ttySC0 vt100` → **root shell without
  password**. `tty-console.service` = second direct bash console («ADIT Platform normal mode»).
  `/etc/securetty` empty (does not affect autologin). The RSA secure-boot only covers the update.
- The physical UARTs are **PCI 16550 on the QNX side** (`devc-serpci`): `ser1` = `xm_uartbridge` (bridge of
  the Linux guest console to a physical UART — that is where the root shell comes out), `ser3` = data, DLT over `ttyS0`.
- ⚠️ **Level ~1.8 V likely (Intel LPSS), NOT 3.3 V** — level-shifter mandatory (TXS0108). Neither the Pi
  nor the ESP32s are 3.3 V-tolerant here. No public pinout (verified: no community documentation of
  the UART pads of this board exists). Identification: TX talks at boot (banner at 115200 8N1),
  GND by continuity with the chassis. Subaru serial-root precedent: `sgayou/subaru-starlink-research`.
- Dump of the LRFS (`/dev/vdb`, 2.7 GB) over USB mounted rw or over the network — never over serial (~68 h at
  115200). A/B slots: dump the active partition.

### Plan A — buy the RankTec key and dump it (direction decision)

Its MSC contains the already-prepared base package (rebased LRFS). Dumping the key (consumer USB, no
risk) + sniffing with the Pi in gadget mode what it feeds the HU (**USB MITM**) = base binary + real
mechanism end-to-end, **without opening the radio**. Condition: wait for reviews and confirm it covers
`TG7CMM130-680`. It is route #3 of the granular-apps report («RankTec Key … DEFINITIVE»).

## 6. Denso OSS sources (GPL) — what the portal contributed

Downloaded via Wayback (`scratch/denso-oss/`, 2022 package, same CP1 branch):

- **Kernel 4.9.52 with Denso patches**: `sbr-board.c` (Subaru/Broxton board), **`f_fs.c` and `f_uac2.c`
  patched by Denso** (the HU host side that gives us trouble), USB quirk for the «Denso Cradle
  CU-321», and the exact `.config` (Guest Linux under QNX hypervisor with virtualized GPU)
- **DLT daemon with the Denso extensions**: ADIT branch with **`dlt-get-hplog` (does not exist upstream)**,
  blockmode and filter-ctrl, in Linux **and natively compiled QNX-PF** version — reference to validate the
  DLT parser against the real source
- The Apple/iPod stack **is not there** (proprietary), as expected; the 2023 OSS license confirms it

## 7. New tool: HU DLT parser

`tools/dlt/` contains the parser and the event catalog of the iPod/iAP2 stack (corrected DLT v2.16
framing: payload after CTID with byte `0x43`, entries `(LK, ev, u16, blob)`). Empirical catalog of
events and the 0x7F test verdict in `tools/dlt/dlt-event-catalog.md`.

## 8. What we tested and what happened (per repo rules, also what went wrong)

- Stick v2 with real KWI → «Could not load the software» (advance over «not detected»; the HU reads the KWI)
- 4-config responder → «Device not available after incorrect connection» (the HU enumerates but
  never SET_CONFIGURATION) — resolved with the correct DETECT detection
- Bench on Linux host: FAIL — gadget EP0 hung after SET_CONFIGURATION (cause: `os.read` of the bulk
  OUT blocked with FunctionFS; `select` always-ready) → fix: dedicated bulk reader thread
- Session #7: **success** — sustained session 190 s/101 s, library processed, composite up to the gate
- The initial DLT parser gave false «0 events» (bad framing) — corrected and verified against the corpus
