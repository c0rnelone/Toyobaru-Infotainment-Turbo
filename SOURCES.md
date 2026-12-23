# Sources and attribution

All information in this repository comes from public sources or from the reference unit itself. No
copyrighted firmware is redistributed here (see CONTRIBUTING.md §3).

## Official publications

1. **Denso open-source portal** — GPL-mandated source code published by Denso: Linux kernel 4.9.52
   (with Denso board/USB/audio patches: `sbr-board.c`, `f_fs.c`, `f_uac2.c`), the DLT daemon
   (ADIT branch with `dlt-get-hplog`, blockmode, filter-ctrl; Linux and native QNX-PF builds),
   Qt, OpenSSL, codecs and supporting libraries.
2. **Toyota Technical Service Bulletin T-SB-0110-24 Rev1** — public service bulletin (via NHTSA
   MC-11012728 / MC-11028710): GR86 HU firmware version chain v9→v14 and official package names.
3. **FCC ID filings (fccid.io)** — HYQDNNS118 / HYQDNNS114 / HYQDNNS111 / HYQDNNS125: internal
   photos of the Denso CCU, publicly filed with the regulator.

## Tools and reference projects

4. `github.com/sparkcyf/subaru-denso-tools` — `unpack_pkg.py`, `verify_hashlistex.py`,
   `prepare_qnx_host.py`, QEMU-KVM configuration.
5. **blog.sparktour.me** (+ tools) — QEMU/KVM emulation of the Subaru Denso CP1.5, IFS extraction.
6. `github.com/sgayou/subaru-starlink-research` and `github.com/emtee40/subaru-starlink-jailbreak`
   — Gen3 StarLink (Harman) UART/root methodology.
7. **MIB STD2 Toolbox** (olli991) — eMMC dumping.
8. **Adobe AIR 32 SDK archive** (`airdownload.adobe.com`) — `amxmlc` compiler for SWF v21.
9. **FFDec** — open-source SWF decompiler.
10. `askac/dumpifs` — QNX IFS extraction.
11. Ghidra, radare2, binwalk, qemu — RE/emulation tooling.

[Supra NBT-AAD](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/tree/e9da2164dae20ac0306600ee33f622084f96ceaf)
(PolyForm Noncommercial 1.0.0), [NBTApps](https://github.com/tom-pryor/nbtapps)
and its [package catalogue](https://github.com/tom-pryor/nbtapps-packages)
inform the [wireless projection and distribution study](docs/wireless-aa/2026-12-16-supra-idrive6.md).

[Toyobaru-Wide-Open](https://github.com/rmroller/Toyobaru-Wide-Open) (`rmroller`, MIT) — `headunit-emu`, an open-source
emulation of the A14 head unit (paired QNX instrument-cluster and Linux HMI guests under QEMU-KVM). A reference project
for head-unit emulation.

## Community knowledge (public forums)

12. gr86.org, ft86club.com, subaruoutback.org, gen6firmware.com, r/CarHacking, XDA, mhhauto,
    mibwiki — dump methods, dealer-mode findings, OTA behaviour, platform notes.

The [GR86/BRZ community thread](https://www.reddit.com/r/GR86/comments/1ylqaxe/opensource_gr86brz_infotainment_project_looking/)
contains the following **unverified owner reports** from 15–16 December 2026.
Keep these separate from versions confirmed by photos or diagnostic logs.

| Vehicle | Report | Evidence still needed |
|---|---|---|
| US 2023 BRZ | `FG1CMM140-570` and at least one previous OTA update | Redacted system information screen |
| 2022 base BRZ, market unspecified | Wi-Fi updates available, no visible hotspot option | Access-point capability cannot be inferred from the menu |
| European BRZ | Production date reported as 11 October 2023, model year uncertain | Model year and software version |
| Japanese-market GR86/BRZ | Different head unit and possible missing cluster connector | Part numbers and trim-specific documentation |

Two potential contributions remain unverified. SubPixelThief described an
Android Auto telemetry app for a ZD8 BRZ. EthanBezz described early work on
OEM radio customisation. No public source repository was verified for either.

## Community-shared reference firmware (not redistributed)

13. Subaru CP1.5/Gen6 update packages (`FM1WxM073-980`, `F91WxM053-880`, `FB1SBM151-380`) shared by
    the Subaru community (gen6firmware.com / subaruoutback.org). These are community-shared,
    copyright-holder firmware; **this repo does not redistribute them** — only analysis and text.
    Reverse engineering for interoperability is protected under EU Directive 2009/24/EC art. 6.

## Community CAN-bus decoding (external)

14. **timurrrr/ft86** — [`can_bus/gen2.md`](https://github.com/timurrrr/ft86/blob/main/can_bus/gen2.md)
    and [`RaceChronoDiyBleDevice/can_db/ft86_gen2.md`](https://github.com/timurrrr/RaceChronoDiyBleDevice/blob/master/can_db/ft86_gen2.md)
    — public community RE of the 2022-model-year GR86/BRZ CAN bus (per-ID decodes, idle
    histogram, physical tap points); early legwork credited to Ken Houseal.
15. **gr86.org — "GR86 RAW CAN BUS DATA" thread**
    ([#16755](https://www.gr86.org/threads/gr86-raw-can-bus-data.16755), OP ar.86) and the OP's
    [public Google Sheet](https://docs.google.com/spreadsheets/d/e/2PACX-1vTz27G22HENP2GPRD4g7D3N4_sGhy4m1P3S33vwlj_i4d0mTPtLfP01N2g2lKs148AKsWOERlaoJ7gB/pubhtml)
    — raw byte-level observations from a GCC-spec 2025 GR86 MT (sheet last edited 2026-08-29).

Both are single-sample community decodes; this repo cross-references them in
[docs/can/2026-12-18-external-gen2-can-decode-sources.md](docs/can/2026-12-18-external-gen2-can-decode-sources.md)
and treats every item as **[E]** (external, unverified on our unit) until tested.

## External research — HU root access (public)

16. **`github.com/hp3721/68RG`** (public repo, accessed 2026-12-20) — mechanism descriptions of two
    root SSH access routes on the GR86/BRZ Denso HU (modified dealer update package; iAP2 cover-art
    heap overflow), plus a wireless CarPlay demonstration and an A14 emulator. The 68RG README credits
    collaborator `rmroller` with independently arriving at the iAP2 path after a discussion between
    them. Only mechanism-level descriptions are used in this repo, tagged **[E]**; no code, exploit payloads, offsets, binaries or images are taken from it (the source repo
    carries no license; see CONTRIBUTING §3).

## Reference unit

The GR86-specific data (DLT diagnostic exports, on-screen behaviour, USB sessions) comes from the
project owner's own vehicle and head unit.
