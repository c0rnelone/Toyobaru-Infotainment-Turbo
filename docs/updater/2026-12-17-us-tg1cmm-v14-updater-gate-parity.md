# US TG1CMM v14 updater gate parity with the v13 RE

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** `TG1CMM160-980` (US "version 14") · **Region:** US
**Date:** 2026-12-17
**Sources:** US official update `rb_update_2025_GR86_HU_A_14.zip` (`MSOC/TG1CMM/ALLUPD-NAVI.pkg`, carved copy CRC-provenanced against the zip member); disassembly of the US v14 `soft_vup` (ELF64 x86-64, 2,966,896 B, SHA-256 `3f3629ad5b2c48dd410100b4ed14d7bf5a3b8d0c6195d226708fba960bbbf975`); offline gate-simulation runs against rebuilt inert packages.
**Method:** offline static analysis (pyelftools + capstone disassembly, CRC-32 recomputation, package rebuild + gate simulation). Nothing flashed; no hardware contacted.
**Convention:** **[V]** verified directly (disassembly/artifacts/reproducible experiment) · **[I]** inference · **[GAP]** no evidence yet.

Companion to `docs/updater/2026-12-16-updater-gates-and-dump-pkg.md` (the v13 RE on the EU reference unit). This note re-verifies every package-acceptance gate in the **US v14** `soft_vup` and records the US-specific facts. Verdict: **full parity — the v13 gate logic applies unchanged to the US build.**

## 1. Gate parity: identical addresses, identical constants [V]

All gate functions published for the v13 RE (gates doc §5) resolve at the **same addresses** in the US v14 binary, with byte-identical constants and control flow:

| Gate | Function @ address | US v14 evidence |
|---|---|---|
| Header gates | `rpanz_fileope_read_updatepackage` @0x50e570 | header_size ≥ 116 (`cmp r10d,0x73; jbe reject`) and < file_size; same reject log strings |
| ASSY/CSV match | `rpanz_fileope_read_mnginfo_file` @0x5078f0 | same char-by-char wildcard matcher (field ≥ assy length, `*` at any position, clean rejection on no match) |
| Version format | `rpvcmn_check_verformat` @0x527090 | exact length 13; charset bitmask `0x3febeff01ff9` = `[-0-9A-Z]` minus `I`,`O`,`Q` |
| Version compare | `Rpvcmn_compare_integrated_version` @0x527c80 | `strncmp(ver+6, …, 7)` — only the last 7 chars decide; the 6-char prefix is irrelevant |
| Version judgement | `rphvup_versionmanage_blk_var_judg` @0x51ad20 | 32-byte `ZZZ…` force-update bypass, then compare; `after ≤ current` → silent `NO_UPDATE` (implicit anti-rollback, not an error) |
| Mono-group rejection | `mvup_data_access_verchk_result_integ_check` @0x4d2cb0 | per-group presence flags + cross-group version compare; minimum accepted set is HVOS+LRFS |
| Sign-verify list | `mvup_info_manager_create_sign_verify_status` @0x4b2550 | PGVERCHK-fed per-list verify; no hardcoded file list |
| RSA verify | `Rpdac_request_sign_verify` @0x546300 | RSA-2048 / PKCS#1 v1.5 / SHA-256 (imports `RSA_public_decrypt`, `PEM_read_RSA_PUBKEY`, `EVP_sha256`) |
| KEY_REVOKE | `mvup_fileope_check_key_revocation_file` @0x4c6b10 | pure name matcher (`strlen==22`, `"KEY_REVOKE"`, `".DAT"` at +0x12); absent in the US package → tolerated |

## 2. CRC-32 / HASHLISTEX rebuild proven correct [V]

Recomputing every official HASHLISTEX entry with standard zlib CRC-32 (stored big-endian) reproduces **22/22 official CRCs**, including both multi-GB rootfs images and the `ffffffff` `bzImage` entry — which is a **real CRC** (the vendor appends CRC fixup bytes so the sentinel value is self-consistent), not just a marker. This closes the dump-pkg README_v2 §5 "CRC polynomial correctness" open risk. Record format: 16-byte header (ver 0x10, count, recsize 0xA0, flags 0x8000) + 160-byte records `name[128] + CRC32-BE + pad[28]`; HASHLISTEX excludes itself.

## 3. No hardcoded model-id in the US binary [V]

There is no family/model comparison against the package, and **no hardcoded model-id string** exists in the US `soft_vup` — the model ID is read at runtime (`mvup_common_get_model_id`, `Rpvcmn_get_model_id`). Contrast with CP1.5's hardcoded `14THENJP-AC01` (mod guide §7). The only package-name checks are `memcmp(name,"ALLUPD-NAVI",11)` + `.pkg` suffix; the media-directory check only requires `ALLUPD-NAVI.pkg` inside the folder the matched CSV row points to — the folder name is never family-checked (gates doc §1.2, confirmed on the US binary).

## 4. Container format parity [V]

The US TG1CMM container is the CP1.5 format with one fewer group: 3 groups (`NAVIQRFS`, `NAVILRFS`, `NAVIHVOS`; no `NAVIVR`), same header fields (`header_size` 0xef4, platform `NAVI`, format tag `TIFF`), same 0x98 entry stride, entries contiguous in table order from `header_size` with no padding. Signed set = `bzImage` + `linux.config_1..6` only (7 files, RSA-2048 `.sign` blobs); rootfs images and `hvImage_abl_emmc.img` carry CRC-32 only. No `KEY_REVOKE` entry. The three family pkgs in the zip (`TG1CMM`/`T41CMM`/`TJ1CMM`) differ in ~1,340 of 4,139 1-MiB chunks — genuinely different builds, not label swaps.

## 5. Two-group FAT32 shape gate-validated offline [V]

- The full 3-group package is 4,339,236,930 B — over the FAT32 4 GiB file limit (consistent with the bulletin's NTFS requirement). A **2-group package (NAVIHVOS + NAVILRFS, 3.71 GB) fits FAT32** and is the shape the dump-pkg already uses.
- Offline gate simulation (replicating the §1 gates) of a rebuilt 2-group package (version-bumped `TG1CMM161-980`, resized hook payload, regenerated HASHLISTEX): **ALL GATES PASS** for both US assy rows (`468700478*` / `468700480*`), with all signed entries byte-identical to the base.
- Negative controls fail exactly where the real updater rejects: mono-group (HVOS only) → integ_check; official package vs a same-version unit → silent version-gate NO_UPDATE; foreign assy (`468700490`, EU TG7CMM) → CSV family routing.
- The US CSV is used **byte-identical** from the official zip (115 rows; both US rows point at `MSOC/TG1CMM/`) — unlike the EU cross-flash, no CSV edit is needed for a same-family US package (see `2026-12-17-crossflash-us-eu-preflight.md` and its correction).

## 6. Remaining unvalidated surface [I]/[GAP]

Everything past the "Press OK" prompt on real hardware — PGVERCHK generation, runtime `sign_verify` behavior, RPRC flash, A/B slot switch — is simulated, never observed [GAP]. QNX-side `qnx_soft_vup` internals are not RE'd (mitigation: ship `QNX_rfs.img` byte-identical or drop NAVIQRFS in the 2-group shape). `hv_soft_vup`'s flash-time hvImage `.hash` check is known from the CP1.5 RE [I for US]; shipping the hvImage byte-identical passes any hash scheme.

Cross-references: `2026-12-16-updater-gates-and-dump-pkg.md` (v13 RE, address table §5), `2026-12-16-gr86-official-zips-analysis.md` (zip contents), `2026-12-17-crossflash-us-eu-preflight.md` (CSV routing, corrected).
