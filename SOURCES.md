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

## Open-source tools and projects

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

## Community knowledge (public forums)

12. gr86.org, ft86club.com, subaruoutback.org, gen6firmware.com, r/CarHacking, XDA, mhhauto,
    mibwiki — dump methods, dealer-mode findings, OTA behaviour, platform notes.

## Community-shared reference firmware (not redistributed)

13. Subaru CP1.5/Gen6 update packages (`FM1WxM073-980`, `F91WxM053-880`, `FB1SBM151-380`) shared by
    the Subaru community (gen6firmware.com / subaruoutback.org). These are community-shared,
    copyright-holder firmware; **this repo does not redistribute them** — only analysis and text.
    Reverse engineering for interoperability is protected under EU Directive 2009/24/EC art. 6.

## Reference unit

The GR86-specific data (DLT diagnostic exports, on-screen behaviour, USB sessions) comes from the
project owner's own vehicle and head unit.
