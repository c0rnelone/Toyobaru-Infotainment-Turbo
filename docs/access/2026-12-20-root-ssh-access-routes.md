# Root SSH access routes — external source mapping (hp3721/68RG)

**Context:** a public external repository describes two routes to a root shell on the GR86/BRZ
Denso head unit, plus a working wireless CarPlay demonstration and an A14 emulator. Our own
record already documents both routes (package path [V], iAP2 overflow crash PoC [V]). This note
maps the external claims against our record and defines what goes into this repo and what stays
out. Desk research only — nothing flashed, nothing run on any unit.
**Date:** 2026-12-20
**Source:** S1 — `github.com/hp3721/68RG` (public GitHub repo, accessed 2026-12-20).
**Convention:** this note adds **[E]** = external claim from S1, **not verified on our unit**
(same convention as [docs/can/2026-12-18-external-gen2-can-decode-sources.md](../can/2026-12-18-external-gen2-can-decode-sources.md)).
[V]/[I]/[GAP] keep their usual meaning (our evidence). Where an [E] item matches one of our [V]
findings, that is called out as corroboration.

---

## 1. What S1 describes [E]

### 1.1 Route A — modified dealer update package (MSOC)

- The offline dealer USB package `ALLUPD-NAVI.pkg` is accepted on CRC32 + header/version checks;
  signature verification is reportedly dormant when `sign_size == 0` [E].
- Version/combination check compares bytes `[6:13]` of the `NAVIQRFS`/`NAVILRFS`/`NAVIHVOS`
  version strings; mixed-version packages are suppressed from the menu [E].
- Force-update sentinel: a section version of 32 `Z` characters reportedly bypasses the version
  comparison (`Rpmc_judge_SDforce_update`) [E].
- Hidden dealer-menu gesture: hold left + right skip, press the volume knob/mute six times [E].
- Payload approach: patched Linux rootfs — sshd root login, `authorized_keys`, and a firewall
  service re-inserting ACCEPT rules for TCP/5657 roughly every 15 s to survive reloads [E].
- Media: the full dealer package (~4.34 GB) requires NTFS USB (exceeds the FAT32 file limit;
  exFAT reportedly not accepted) [E].
- Risk: dual-slot update with no same-version rollback path; a malformed image can brick the
  unit [E].

### 1.2 Route B — iAP2 cover-art heap overflow (RAM-only)

- Out-of-bounds heap write in `iap2_service` triggered through the iAP2 cover-art / file-transfer
  flow; a counter desync in the `libipod-iap2-linklayer.so` streaming receive path (realloc
  branch not resetting the received counter) allows a write past the buffer [E].
- Chained with a large-bin routing primitive and a glibc 2.24 FSOP technique to reach `system()`,
  enabling root SSH on TCP/5657 plus in-memory firewall rules — no offline package modification
  [E].
- Trigger devices: jailbroken iOS, M-series MacBook, ESP32 (TinyUSB), RPi — anything that can
  emulate iAP2 far enough to start a cover-art transfer [E].
- Failure states are RAM-only; a ~3-minute power-off reportedly clears them [E].
- Observed on USDM 2024 `TG1CMM`; other reported model IDs: `T41CMM`, `TJ1CMM`, `FG1CMM` [E].
- S1 ships ESP32 trigger firmware. Exact libc offsets are per firmware revision and are
  deliberately **not** reproduced here (see §4).

### 1.3 Also in S1 [E]

- **Wireless CarPlay demonstrated on a physical unit.** The companion emulator (`headunit-emu`)
  stages the stock iAP2 and AirPlay services with a Linux receiver root and an AP bridge; its
  milestone checklist (virtual auth/encryption → phone association → AirPlay SETUP/RECORD →
  controller response → screen ownership → second SETUP for stream type 110 → timing exchange →
  screen TCP payload → decoded frames) is a usable verification plan for our wireless-aa work.
- **A14 emulator:** QNX + Linux Home under QEMU (Windows-centric: WHPX/WSL2/Docker). Its "next
  work" includes opening the rendered MIDDraw buffer in a separate cluster window against the
  stock 480×272@60 Hz meter output — the same target as our cluster/personalization RE.
- S1 credits collaborator `rmroller` (of this repo) with independently arriving at the iAP2
  path after a discussion between them.

## 2. Corroboration against our record [V]

- **Route A mechanics match our package-format RE** and the SSH path doc
  ([docs/updater/2026-12-19-ssh-enabling-package-path.md](../updater/2026-12-19-ssh-enabling-package-path.md)):
  2-group NAVIHVOS+NAVILRFS package shape, HASHLISTEX CRC-32 as integrity-only, version-bump
  upgrade path, SSH on port 5657 [V].
  - Nuance, not a contradiction: S1's NTFS requirement applies to the **full** ~4.34 GB dealer
    package; our minimal 2-group package (3,710,090,770 B ≈ 3.46 GiB) fits FAT32 [V vs E].
  - S1's "version greater than installed" matches our [V] finding: the official `TG1CMM160-980`
    upgrades an installed `TG1CMM160-770` — a bump suffices.
  - Differences (not contradictions): S1 enables root login; our record keeps `PermitRootLogin no`
    and uses a dedicated service account [V]. The 32×'Z' sentinel and the `sign_size == 0` claim
    remain [E] — our gate RE verified the CRC/signature structure but has not observed those
    bypasses on hardware.
- **Route B matches our overflow record**
  ([docs/hardware/2026-12-19-iap2-filetransfer-heap-overflow.md](../hardware/2026-12-19-iap2-filetransfer-heap-overflow.md)):
  `iAP2FileTransferHandleRecv` in `libipod-iap2-linklayer.so` runs inside `iap2_service` as root;
  non-PIE, no RELRO, writable GOT [V]. Our record deliberately stopped at a crash proof-of-concept
  (no ROP, no payload, no persistence, no heap grooming); S1 describes the full chain to root SSH
  [E]. We have **not** reproduced the full chain.

## 3. Applicability to our unit [GAP]

- Our HU is the EU `TG7CMM130-680`; S1's observations are USDM `TG1CMM` (plus the reported IDs
  above). EU applicability of both routes is unverified [GAP].
- Our RE corpus includes the US v14 image `TG1CMM160-980`. Before any bench work, the EU image's
  stack (`iap2_service`, `libipod-iap2-linklayer.so`, glibc version, updater gates) must be
  checked against it [GAP].

## 4. What goes into this repo — and what stays out

**In** (this note + SOURCES.md entry + roadmap §K): mechanism-level descriptions tagged [E],
corroboration mapping against our [V] record, safety framing, and bench open items.

**Out:**

- **Exploit code** (ESP32 trigger firmware, package builder, QEMU patches, FSOP harness): S1
  carries no license (all rights reserved by default) → no code is copied; plus CONTRIBUTING §3
  hygiene. Mechanism prose + a source pointer only.
- **Exact libc offsets/addresses:** they are per firmware revision anyway, and they live in the
  public source repo.
- **Keys, certificates, dumps, dealer ZIPs:** §3.
- **Non-technical narrative** (commercial disputes, sponsorship asks): not repo material.
- **Personal names:** public handles only, per the repo hygiene policy.

## 5. Safety and scope

- Own vehicle only, parked. §7 golden rule: a **verified dump of the unit** before any flash;
  never flash a patch nobody else has reviewed.
- Route A persists (root login + firewall service) and carries brick risk (dual-slot, no
  rollback) → dump-first is non-negotiable; the hardware-gated open items of the SSH path doc
  apply unchanged.
- Route B is RAM-only but can crash or hang `iap2_service` or the whole HU; failure states clear
  with a power cycle [E].
- The chain is public knowledge (S1 is public); our verification details stay in this private
  repo.

## 6. Open items (bench / desk)

- [GAP] EU `TG7CMM130-680` applicability for both routes.
- [GAP] `sign_size == 0` and 32×'Z' sentinel claims: verify against our package RE + gate sims.
- [GAP] Dealer-menu gesture on EU units.
- [GAP] TCP/5657 firewall persistence across full power cycles.
- [GAP] Whether S1's emulator (`headunit-emu`) adds value over our KVM-based `tools/vm-emulation/`
  tree (Windows-centric; porting would be a separate project).
- Update this note when the parallel deep-dive of S1 (owner's other agent) lands.
