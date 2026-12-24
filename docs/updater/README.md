# Update & install path — living doc

Current state of the firmware update path: how the HU accepts (or rejects) packages over USB, what the package format is, how to build custom packages, and what the official zips give us. Deep dives are the dated notes in this folder (evidence log at the bottom).

The custom-package and dump paths documented here are **theoretical / not proven on hardware** — offline research only; nothing was ever flashed.

**Reference unit:** GR86 2023 · Denso CP1 HU · firmware `TG7CMM130-680` · region EU.

## Verified state [V]

### USB acceptance flow (soft_vup RE, GR86 v13/v14 + CP1.5)
- The HU scans USB on insertion (and when the update screen is open) for `REPRO_MNG.csv` at the stick root, plus subdirectories. The CSV maps the unit **ASSY** (read from TY_PARAM, BCD, 9 digits) to one subfolder per domain (`MSOC`, `AUDIO`, …). ASSY matching accepts a `*` wildcard at any position; an unmatched assy is a clean rejection, not a crash.
- Domain values point at subfolders with **hardcoded expected filenames**: `MSOC/<value>/ALLUPD-NAVI.pkg`, `AUDIO/<value>/LOADING_ADP.KWI` (+ its own `HASHLIST.DAT` inside the domain folder). `NA` = empty slot and processing **continues** — domains are independent, no short-circuit; "no update detected" only when no domain finds a candidate.
- Fallback legacy path: root `HASHLIST.DAT` + `LOADING_{VCP,ADP,TUN}.KWI` when no valid CSV exists.
- **Package gates** (in order): header sanity (BE32 `header_size` ≠ 0, ≥ 116, < file size) → record parse → version gate (13-char format `[-0-9A-Z]`, comparison on the **last 7 chars only**) → anti-rollback implicit (`ver_after <= current` → silent "nothing to do") → integrity check across shipped groups (minimum **HVOS+LRFS**; a single-group package is rejected) → `.sign` verification derived per software list from `PGVERCHK.DAT` (RSA, PKCS#1 v1.5).
- **No family/model check** against the package: the only barrier is the assy→CSV-row match plus the gates above.
- Detection reached live on the real unit with a rebuilt stick («Se ha detectado una actualización» = "an update has been detected"; OK never pressed). The failing gate for dummy packages is always package analysis, never detection/CSV/assy.

### Package format (`ALLUPD-NAVI.pkg`)
- TIFF/NAVI container; groups `NAVIQRFS` (QNX qnx6 rootfs), `NAVILRFS` (Linux ext4 rootfs), `NAVIHVOS` (bzImage + `linux.config_N` + `.sign` files, `hvImage_abl_emmc.img`, `hmvup.sh` → `hv_soft_vup`, mount scripts), `NAVIVR` (natp).
- `HASHLISTEX.DAT`: CRC-32 table per group (format detailed in the catalog note §5). `bzImage` carries the `ffffffff` sentinel CRC by design (kernel is RSA-signed instead); `hvImage_abl_emmc.img` uses a real CRC and is **not** signed.
- The analyzed container includes CRC-protected rootfs entries. The full boot-chain policy and target acceptance remain open.
- The examined QNX update components contain CRC checks. Verification in other components or boot stages remains open.

### Rebuild pipeline
- Recipe fully documented: [HU software modification guide](../architecture/2026-12-12-hu-software-modification-guide-denso-cp1.md) §3–§5. Offline-proven on the CP1.5 prototype package (rebuild + verify + negative gate tests all pass): keep header fields and `.sign` entries byte-identical, modify rootfs, recompute CRCs, no KEY_REVOKE.
- **The pipeline scripts are in the repo** (regenerated 2026-12-18 after the original scratch copies were pruned): `tools/firmware/rebuild-pkg/` — `analyze_pkg.py` / `rebuild_pkg.py` / `verify_pkg.py` / `neg_test_gates.py` + a synthetic-fixture end-to-end suite that runs in CI (`.github/workflows/offline-tests.yml`). Real-package trials run against the official ZIP corpus (outside git per §3); commands and expected tallies in the tool's README.

### Full-unit imaging and partition copies

- **[V]** The TG1CMM stock service-screen USB export handles diagnostic logs. All three US v14 package families contain the separate factory/service image `FHI-sd.ifs` with eMMC and USB storage drivers and a block copier. **[GAP]** A supported whole-unit capture from this image or a running stock unit remains unverified. [Full-image acquisition evidence](2026-12-18-us-v14-full-image-search.md)
- **[V]** The project hook copies the first MiB and visible partitions starting at 1. A fixture with a populated partition 0 returned `COPY_OK=1` while omitting that partition. The provisional US package and three VM staging copies still contain an older hook with conditional flasher-launch code. [Current partition-copy hook](../../tools/firmware/dump-pkg/README.md)

### Version ladder & official zips
- GR86 HU A v11→v14 ladder (ZIP sizes, SHA-256, pkg sizes, CSV growth) in [firmware diff report](2026-12-17-firmware-diff-report.md); forensic catalog in `docs/catalog/`. Audio domain frozen v11→v14; v14 adds `MSOC/TJ1CMM` (MY2025).
- None of the four cataloged US releases includes the EU reference-unit family payload. Other markets are outside the sample.

### QMVUP (QNX-side update notification layer)
- **[V]** `qnx_soft_vup` (QMVUP) is a notification/coordinator layer over boost::signals2 NTI
  handlers (`versionget`, `updstart`, `softupd`, `softverify`, `updfinish`, `mirupdate`,
  `emmc_refresh`) — it does **not** hash or sign incoming QNX update content. The hard integrity
  gate for QNX content stays host-side (`hv_soft_vup` + `HASHLISTEX.DAT`), already covered above.
  Detail: [QMVUP — QNX-side update notification layer](2026-12-24-qmvup-qnx-notification-layer.md).

### Cross-flash US→EU
- Pre-flight in [crossflash-us-eu-preflight](2026-12-17-crossflash-us-eu-preflight.md) (corrected by PR #55): the US v14 CSV **does** cover EU assys; what is missing is the `MSOC/TG7CMM/` payload folder — cross-flash means adding that folder (or editing the MSOC field of an existing row), **never** a synthetic CSV row. Version gate passes. Post-install risks (STC confirm, MET link, tuner; CAN table — **US leg answered [V]**: US v14 `libcanrcv.so` carries the same static 21-ID table at the same offset, byte-identical set and order; **EU leg open**) close only with a real dump.

### OTA client and endpoint observation
- The inspected OTA client contains signed-package validation logic. The recorded endpoint returned HTTP 404 for the tested request. Regional service retirement and the complete system trust boundary remain unverified.

## Open questions [GAP]
- **[GAP] Full-unit recovery.** The project requires a verified backup of the individual unit before flashing. Independent source geometry, a physical capture and a demonstrated restore remain outstanding.
- sign_verify behavior on real hardware — the RE is [V] (PGVERCHK.DAT → `Rpdac_request_sign_verify` → RSA PKCS#1 v1.5); live observation of a rejection needs a custom GR86 package with a failed signature, which ties to the rebuild-pipeline GAP above.
- Anti-rollback beyond the version gate (no evidence either way on this platform).

## Tools
- `tools/firmware/dump-pkg/` — dump package build/validate + hmvup hook (+ safeguards fixtures, PR #60).
- `tools/firmware/rebuild-pkg/` — package rebuild pipeline (analyze/rebuild/verify/negative gates; fixture suite in CI).

## Evidence log
- 2026-12-16 [official zips analysis](2026-12-16-gr86-official-zips-analysis.md) · [updater gates + dump-pkg design](2026-12-16-updater-gates-and-dump-pkg.md) · [BRZ v14 repack forensics](2026-12-16-v14-brz-repack-forensics.md)
- 2026-12-17 [cross-flash pre-flight](2026-12-17-crossflash-us-eu-preflight.md) · [dump budget sizing](2026-12-17-dump-budget-sizing.md) · [firmware diff report](2026-12-17-firmware-diff-report.md) · [QNX boot verification](2026-12-17-qnx-boot-verification.md) · [US gate parity](2026-12-17-us-tg1cmm-v14-updater-gate-parity.md)
- 2026-12-18 [Full-image acquisition evidence](2026-12-18-us-v14-full-image-search.md)
- 2026-12-19 [SSH-enabling package path](2026-12-19-ssh-enabling-package-path.md)
- 2026-12-24 [QMVUP — QNX-side update notification layer](2026-12-24-qmvup-qnx-notification-layer.md) — closes the "does QMVUP accept modified QNX files" open item from the service-bus RE: it is a notification relay, not the integrity gate.
