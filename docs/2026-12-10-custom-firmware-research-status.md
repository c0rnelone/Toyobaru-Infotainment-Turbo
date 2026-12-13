# Research status: custom firmware for the GR86 radio

December 10, 2026

Synthesis of the current state of the project and a phased roadmap. Companion to
`2026-12-10-denso-gr86-brz-platform-research.md` (software platform and versions),
which remains the component reference.

Goal: custom firmware for the GR86 (2nd generation) head unit. Team assessment:
feasible, but it is a project of weeks, not of an afternoon.

## What is confirmed

Verified on December 10, 2026 by the team.

- **Denso unit with Linux**, HMI based on Qt: the open-source (OSS) package published
  by Denso shows Qt modified by Fujitsu.
- **Unit identification**: Toyota part `86140-18xxx`, firmware versions like
  `T41CMM101-880`. Official updates up to **v14** (2025 TSB), installable via
  OTA (Wi-Fi) or USB.
- **Official update package**: `rb_update_2025_GR86_HU_A_14.zip`, with 3 files.
  It goes on an NTFS-formatted USB and is flashed from the update
  menu of the unit. Only downloadable from the **Toyota T3 portal** (requires dealer access; from
  a server it times out). No public mirror has been found on forums.
- **Denso only publishes OSS components** (~500 MB: Qt, OpenSSL, codecs, Linux libs), never
  the code of the unit's applications. Their server blocks automated downloads
  (Akamai 403); it works from a normal browser.
- **The hardware already comes with wireless CarPlay and Android Auto**. Equivalent Chinese units
  ship it active (with CarLife); Toyota/Subaru simply did not enable it by software.
- **Dedicated HU↔instrument-cluster cable** for navigation and song texts.
  RankTec hacked it to modify the cluster.
- **1st generation (Touch & Go, QNX)**: a GT86Club member created a custom USB flasher
  and discovered that Toyota only signed the first part of the ISO, not the content. Their notes
  were on an Oulu wiki that no longer exists.

## What is NOT confirmed

- **There is no public reverse engineering of the 2nd generation**. RankTec is the only one that has
  modified it (months of work, closed commercial product) and there are no reviews verifying it
  by external people yet.
- The exact model of the 2nd-gen SoC is not verified (Renesas R-Car is suspected).
- The format, signature and encryption of the 3 files of the official package have not been analyzed:
  the zip is missing (current bottleneck of the project).

## Phases (increasing risk)

### Phase 0 — Zero risk: service modes and sniffing

- Map the **dealer mode** (`TUNE` pressed 6 times + both sides of `SEEK` at the same time):
  includes **Vehicle Signal** (live CAN data) and **Diagnostics Recorder** (logs).
- With OBD (OBDLink LX / Vgate) + TechStream you can read live data and even write
  configurations; RankTec's OBD module demonstrates that it is possible.
- **OTA sniffing**: connect the HU to your own hotspot with a proxy (mitmproxy) to see
  endpoints, certificates and certificate pinning of the update server. If there is no
  pinning (or it is bypassed), the download itself captures the update package for us:
  it would be Phase 1 without needing access to the T3 portal. The HU requests it by itself when it detects
  a new update; the endpoints of the T-SB/15-297-22R bulletins carry the version in the URL,
  so they might be reproducible by hand.

### Phase 1 — Rosetta Stone: the official package

Get the official zip (T3 portal via dealer or forums like ft86club) and analyze it:
format of the 3 files, signature, encryption and filesystem magic (binwalk). Diffs between
successive versions reveal what changes and what can be touched.

### Phase 2 — USB vector (highest value)

The HU has an installation daemon that reads the USB (that is how official updates
work). If the manifest or the signature turn out to be weak (as in the 1st gen, where only the
ISO header was signed), custom packages can be built. This is probably the
method RankTec used.

### Phase 3 — Hardware with a sacrificial unit

Buy a used unit (~€100–300). Open it and identify the SoC (Renesas R-Car?), eMMC,
UART pads (TTL 3.3 V → U-Boot console?) and JTAG. eMMC dump → Ghidra / binwalk.

Dump routes (from least to most invasive), none verified on this unit:

1. **U-Boot/serial console**: if the UART pads give a console in the bootloader, `mmc read` +
   export over network or serial. A full dump over UART is slow (hours per large partition).
2. **SoC download mode**: on R-Car, the boot mode pins allow booting the ROM
   loader over USB. It works for reading/writing if boot is not locked by OTP.
3. **eMMC chip-off**: desolder the BGA153 chip and read it with a programmer (RT809H,
   EasyJTAG + eMMC adapter). The most complete dump, but it risks the board and requires
   reballing to return it to service.

Possible downsides: RPMB locked or partition encryption (dm-crypt/TEE).
Reassuring precedent: the 1st gen only signed the ISO header, which suggests that
Toyota/Denso do not use aggressive encryption — but it is inference, not verified on the 2nd gen.

### Phase 4 — Cluster

Clip the HU↔cluster cable and sniff its protocol. That is how they modified layouts and boot animations.

### Phase 5 — Wireless CarPlay / Android Auto

With the firmware extracted, look for the flag that disables wireless CarPlay/AA and try to
enable it via dealer mode or TechStream.

## Risks

- **Warranty**: Toyota may reject claims related to the HU.
- **Brick**: flashes last ~2 h and are sensitive to power. Use a charger, never
  the battery alone.
- **Insurance**: possible problem in an accident linked to the modified vehicle.
- Team rule: do not touch the daily-use unit until the sacrificial one is available, and comply
  with CONTRIBUTING.md §5 (full dump of the original before flashing anything).

## Known units

| Unit | Region | HU software version | How it was read | Date |
|--------|--------|------------------------|--------------|-------|
| GR86 (reference unit) | Europe | `TG7CMM130-680` | HU «System Information» menu | 10-dic-2026 |

Pending confirmation: whether `TG7CMM130-680` is the base version that the official update
`..._HU_A_14` points to (i.e. whether this unit has v14 pending or already has it).

## Proposed next steps

1. Prepare the dealer mode checklist + OTA sniffing (Phase 0, zero risk, can be done
   already in the car).
2. Keep looking for the official zip or a mirror (Phase 1 is the bottleneck).
3. Watch for public reviews of RankTec as external validation of the USB vector.
