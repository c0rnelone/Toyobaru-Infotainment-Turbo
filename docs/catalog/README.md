# Firmware catalog — living doc

Current state of the official-firmware knowledge: the GR86 HU A v11–A14 update ZIP catalog and the package-format forensics derived from it. Deep dives are the dated notes in this folder (evidence log at the bottom).

## Verified state [V]

### The catalog
- The 4 official GR86 HU A ZIPs (v11–v14, `rb_update_<year>_GR86_HU_A_<n>`) are intact (SHA-256 verified) and forensically cataloged: inventory, common structure, manifests, `ALLUPD-NAVI.pkg` format, version/CRC/boot-chain matrix, per-ZIP detail.
- Provenance: **USA market** (bulletins T-SB-0034-23, T-SB-0110-24 Rev1) — the earlier European inference is superseded. The project reference unit is a GR86 **Europe** `TG7CMM130-680` (see `docs/hardware/README.md`).
- 9 complete `ALLUPD-NAVI.pkg` files scanned (2+2+2+3), every member of their 3 groups: aggregate CRC **171 OK / 9 SENTINEL** (`bzImage` = `ffffffff`) **/ 27 NO_RECORD** (the `HASHLISTEX.DAT` files) **/ 0 MISMATCH**.
- `bzImage` + its `.sign`, the 6 `linux.config_N` + signatures, `hmvup.sh` and the 2 mount scripts are **byte-identical across all 9 packages**; `hvImage_abl_emmc.img` and the rootfs vary by model/version.
- v14 adds `MSOC/TJ1CMM/` (`TJ1CMM040-480`, MY2025) + 5 CSV rows; the audio domain is frozen v11→v14.
- **No ZIP contains `MSOC/T47CMM/` nor `MSOC/TG7CMM/`** although the CSV lists those families [V] → no *native EU* package base exists. The base for custom installs on the reference unit comes from the **cross-flash path** (US TG1CMM v14 payload + one-field CSV edit — gates verified [V], `docs/updater/README.md` §Cross-flash); what remains open is the post-install cross-market risk and the verified dump of the unit.

### Package format (from the catalog forensics)
- TIFF/NAVI container, groups NAVIQRFS/NAVILRFS/NAVIHVOS(+NAVIVR); `HASHLISTEX.DAT` = 16-byte header (`>4H`: size, count, record_size 160, flags 0x8000) + 160-byte records (128-byte name + CRC-32 BE). Full parser-level detail in `docs/updater/README.md` and the modification guide.

## Version nomenclature
`<PART><NNN>-<NNN>`: family/model prefix + generation + build. GR86 HU A ladder v10→v14 and the BRZ F-prefix equivalent are mapped in `docs/hardware/2026-12-15-observed-hu-software-versions.md` and `docs/updater/2026-12-17-firmware-diff-report.md`.

## Tools
- `tools/gr86_catalog.py` — regenerates `gr86-hu-a11-a14-catalog.json` from the ZIPs (ZIPs themselves live outside git per CONTRIBUTING §3).

## Evidence log
- 2026-12-16 [forensic catalog of GR86 HU A v11–v14](2026-12-16-gr86-hu-a11-a14-catalog.md) + machine-readable [gr86-hu-a11-a14-catalog.json](gr86-hu-a11-a14-catalog.json)
