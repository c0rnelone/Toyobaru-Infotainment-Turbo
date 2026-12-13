# Reverse engineering of the Denso CP1.5/Gen6 firmware and the GR86 DLT oracle

**Date:** 2026-12-11 · **Reference unit:** Toyota GR86 (Europe), Denso HU `TG7CMM130-680`, project `CP1CCU` · **Sources:** public Subaru Denso CP1.5 and Gen6 packages (see provenance below), static RE of `soft_vup` (Ghidra), mounting of the QNX rootfs, and a diagnostic export (DLT) from the GR86's own HU with a test stick.

This doc collects the deep research of the **update engine** (`soft_vup`, same codebase in Subaru CP1.5/Gen6 and in the GR86 HU, where it logs as `RPRO8ARPC`), the **dissection of the public firmware packages** of the same platform family, and the **oracle on real hardware** (DLT export + test stick). It separates what is **confirmed** (verified by RE, logs or hardware) from what is **inferred**.

It complements `2026-12-10-denso-gr86-brz-platform-research.md` (platform), `2026-12-10-custom-firmware-research-status.md` (phases) and the USB-installer findings doc (kept outside this repo). It adopts the provenance/SHA-256 protocol proposed in the reference-firmwares PR.

---

## Summary

- The GR86 HU and the Subaru CP1.5/Gen6 share **the same update engine** (`soft_vup`) and **the same package container** (`ALLUPD-NAVI.pkg`, TIFF format).
- The full verification chain is mapped: *media check* (manifest `REPRO_MNG.csv` + assy, or `HASHLIST`/KWI fallback) → *verchk* (`PGVERCHK.DAT`) → *installation* (**blocking RSA-2048 verification** with the `repro` public key, engine `RPRC`).
- **The rootfs (QNX/Linux/VR) only carries CRC-32 integrity** (HASHLISTEX), **without RSA signature**; the **boot chain** (bzImage + QVM configs) **does carry RSA-2048** (`.sign`).
- On **real hardware** (GR86 DLT export + test stick): the platform assy `468700490*` **matches**, the CSV→domains route is the active one, and with domains without a real package the result is «no update» (`0xfffffffb`) — **the installation/sign_verify phase is never reached**.

---

## What is confirmed (verified by RE + logs + real hardware)

### Platform and family
- Subaru CP1.5 (Gen 4.5) and Gen6 = **Intel Apollo Lake x86-64**, **QNX Neutrino as host + QVM hypervisor + Linux guest VM** (kernel `4.9.52-i915-gvt_qnx`, virtio rootfs). Same family as the GR86's `CP1CCU` (same `ALLUPD-NAVI.pkg` in our OTA logs, same KWI/HASHLIST cross-verified).
- QNX side: build `CP15_SL_mid_qnx_ServicePlatform`, `ldqnx-64.so.2`. Linux side: build `CP15_SL_23_5CY_mid_factory_linux_repro_XM_build`.

### Package container (`ALLUPD-NAVI.pkg`)
- **TIFF/be32** format (big-endian): header with `platform` (NAVI), `release`, `format_tag`, `group_count` + group offsets; each group with entries (counted name, type, size, offset).
- **CP1.5** (4 groups): `NAVIQRFS` (QNX_rfs.img), `NAVILRFS` (Linux_rfs.img), `NAVIHVOS` (bzImage+.sign, linux.config_1..6+.sign, hvImage_abl_emmc.img, scripts), `NAVIVR` (Linux_vr.img).
- **Gen6** (3 groups): `NAVIQRFS`, `NAVILRFS`, `NAVIHVOS` — **without `NAVIVR`**.
- Per-group integrity: **`HASHLISTEX.DAT`** (16 B header `>4H`, flags `0x8000`, 160 B records = 128 B name + **big-endian CRC-32**). `bzImage` carries a **sentinel CRC `ffffffff`** (it is verified by signature, not by CRC).
- **The `.sign` files are raw RSA-2048 (256 B)**, one per boot file (`bzImage.sign`, `linux.config_N.sign`). **The rootfs have NO `.sign`** (only CRC-32 in HASHLISTEX). The pkg **carries no embedded trailing signature** (trailing = 0).

### Updater verification chain (`soft_vup`)
Reversed with Ghidra (rounds 1-7). Verified flow:
1. **Media check** (`rpanz_make_verchk_info` / `rpanz_fileope_check_media_directory`): looks for `REPRO_MNG.csv` on the media. If it exists and the **assy matches** → **CSV domains** flow (`search_directory_mng_info`: files per domain `MSOC/`, `VCPU/`, `AUDIO/`, …). If the assy does **not** match or there is no CSV → **fallback** to old `HASHLIST` + `LOADING_*.KWI` at the root (scan).
2. **Manifest `REPRO_MNG.csv`** (CP1.5/GR86): header `ASSY 品番` (SJIS `81 40 95 69 94 d4`) + columns `MSOC,VCPU,CID,AUDIO,RADIO,DTV,SXM,MAP,GRC` (CRLF); rows `<assy>*,<subfolder per domain>` with `NA` if not applicable. The **HU's assy** lives in `TY_PARAM_INDATA_STC` (BCD); on the reference GR86 it is the platform part number **`468700490*`** (TG7CMM130, not a unit serial) → the CSV declares the wildcard **`468700490*`**.
3. **Model gate**: `check_media_update_model` compares the file name against `mvup_common_get_model_id()` (`memcmp` 8 chars + 4 at offset 9). The model ID is hardcoded per build (CP1.5 = `14THENJP-AC01`); the GR86 uses its own (persisted in data_share).
4. **verchk** → writes `/data/swupdate/ver_check/PGVERCHK.DAT` (reader: 0x120 header + 0x1960/package records with 0x110 sub-entries, `source_file_name`@+0x7c).
5. **Installation** (`matrix_item_0001`/`0022`): decodes the repro public key (container `ad175dcf`, payload **AES-128-CBC**) → `/tmp/repro-public-key.pem`; for each PGVERCHK entry it calls `Rpdac_request_sign_verify{path,size,key_path}` → **BLOCKING RSA-2048 verification** (`RSA_public_decrypt` + `EVP_sha256` digest; failure = `D_RPRC_INSTALL_FAILURE`) → `Rprc_request_install_start` (engine `RPRC` flashes).

### Crypto core
- `rpdac_sign_decode`: **`enc_key == 0` → `memcpy` (file in the clear, no decryption)**; `enc_key != 0` → `Decrypt_AES128_CBC`. The public packages carry the images **in the clear** (CRC OK).
- `rpdac_sign_decode_rsa`: `PEM_read_RSA_PUBKEY` → `RSA_public_decrypt(0x100)` (RSA-2048) → compares the SHA-256 digest. Only applies to files **with** a signature.
- `encryption_info{sig_type, sig_key, enc_key}` is passed **by parameter** (no hardcoded assignment in `soft_vup`); the signature comes from the package/revocation data, not from the code.
- The PGVERCHK software record (0x110) **has no `sig_key` field** → the RSA verification covers the files that bring `.sign` (boot chain), not the rootfs.

### Gen6 package nov-2023 (`FB1SBM151-380`, 22 Outback Base)
- USB root layout: `ALLUPD-NAVI.pkg` (4.34 GB) + `HASHLIST.DAT` (64 B = header + 3 VCP/ADP/TUN entries, BE CRC **verified OK**) + `LOADING_VCP.KWI` + `LOADING_ADP.KWI` + `LOADING_TUN.KWI`. **Without `REPRO_MNG.csv`** (the CSV manifest is only CP1.5+/Gen4.5; Gen6 uses HASHLIST).
- TIFF container header `0xF8C`, **3 groups** (no NAVIVR). Scripts with CRC identical to CP1.5 (`hv_soft_vup`, `mount_qnxrootfs` A/B `hda6`/`hda7`, qnx6).
- **v12 (RC2212) ↔ v13 (RC2304): the `LOADING_VCP.KWI` and `LOADING_ADP.KWI` KWIs are identical (md5)** — stable cores between versions; v13 adds a real TUN (4.7 MB). This matches the GR86 oracle: a 2-entry HASHLIST (VCP+ADP) reaches the «an update has been detected» gate.

### CP1.5 package (`FM1WxM073-980`) + manifests
- Zip = real USB layout: `CID/`, `MSOC/`, `VCPU/` (with `LOADING_VCP.KWI`), `HASHLIST.DAT`, + **`REPRO_MNG.csv`** + **`ssm_repro.csv`** at the root.
- **`ssm_repro.csv` = flashing SWID (Software ID) manifest**: columns `FileName,DataType,EcuMaker,DataFormat,System,TargetSWID,AutoFlag,TargetPartsNo,NewSWID,NewPartsNo,Model,Grade,...,DownloadAddress,...`; `EcuMaker=SBR`, `System=CCU` (the head unit), `Model=CH2`. The SWIDs are encoded IDs. It relates to `Mvup_auth_verify_key` (`u1_have_ssm`): the SSM manifest participates in the repro key verification.
- **KWI** (`LOADING_*.KWI`): magic header `DENSO`@4 + core name@0x14 (`VCPU`); payload **not encrypted** (entropy ~6.7). VCP/ADP/TUN = hypervisor/VCP cores.

### QNX side + boot chain (ABL)
- `QNX_rfs.img` = **qnx6 filesystem at offset 0** (mountable with the Linux `qnx6` module). The visible tree is minimal; **the real QNX services are inside `basefs.ifs` (40 MB) + `early.ifs` (26 MB)**, which are **compressed IFS** (entropy ~7.6, no extractable ELFs; extraction requires `ifsdump`, a QNX SDK tool not available on Linux).
- Readable strings inside the `.ifs` confirm the QNX services: `QNXReproService`, `qmvupservice` (`_Qmvup_nti_updstart`), `mirrorservice` (`QMvup_func_nti_emmc` = A/B eMMC mirror), `rprc` (flashing engine), `MSOC_BOOTOps`/`VCPU_Boot` (per-domain boot), `FactoryDataReset` (**`verifyCRC`** + `BootFactor` + `AUTH_INITE` + HDCP), and a crypto binary (RSA/X509/VERIFY/SIGN).
- `hvImage_abl_emmc.img`: readable **ELF32 i386** wrapper + ~20 MB **encrypted** payload (entropy 7.6). ABL strings: `error (CRC)`, `CRCs:FBorR`, `eMMC_ERASE.` → **the ABL verifies by CRC at boot**.

### GR86 DLT oracle (dealer export + variant-8 stick, real hardware)
Export from the GR86 HU dealer menu (`CP1CCU_DREC`, 223 MB → 4989 `.dlt`) after inserting a test stick with `REPRO_MNG.csv` (assy `468700490*`) + domains `MSOC/TESTMSOC` + `AUDIO/TESTAUD` with placeholders + 2-entry HASHLIST + VCP/ADP KWIs:
- **Real version `TG7CMM130-680`** (paths `/0/1/2/HCUSoft/DENSO/MSOC/TG7CMM130-680`); **NAVI + CLARION** packages; components `F41CHV081-280` and `100023`.
- **GR86 domains**: NAVI, CLARION (audio), AUDIO/gracenote (`/dev/vdc` → `/usr/etc/audio/gracenote`), MSOC.
- **USB check parameters**: `funckind:2, mediakind:64, slot_num:0`.
- **The media check runs just like in the RE**: `rpanz_fileope_check_file` scanning `REPRO_MNG.csv` in `/media/usb-sda1-1-{6,8,11}-1/`; `PGVERCHK.DAT` opened/deleted.
- **verchk → «no update»**: `make_verchk_info→0xffffffff`, `Rpanz_analyze_package_media→0xfffffffe`, `exec_init_update_sts→verchk_res 23 (0x17)` + `0xfffffffb` (= MEDIA IS NO UPDATE PROGRAM). With placeholder domains there is no valid package.
- **`0xfffffff5` = `matrix_item_0115 "WiFi NON CONNECTION"`** (WiFi/OTA step, not a USB media check failure).
- **install/sign_verify was NOT reached** (zero `sign_verify`/`install_start`/`INSTALL_FAILURE` lines): the stick never passed verchk.
- **Confirmed on real hardware**: the wildcard assy `468700490*` **matches** and the **CSV→domains route is the active one** (if the assy had failed, it would fall back to HASHLIST and give «an update has been detected», not «not detected»).

---

## What is inferred / NOT confirmed

- **Feasibility of a custom rootfs (INFERERENCE, not tested):** given that the rootfs of the public packages is only CRC-32 (no `.sign`), that official updates work with the same `soft_vup`, and that the QNX/ABL boot verifies by CRC (`verifyCRC`, `CRCs:FBorR`), **it is inferred that modifying the rootfs and recalculating the HASHLISTEX CRC-32 + repacking (CSV with matching assy + domains + name with model ID) should pass verification.** The RSA-2048 boot chain is not touched. **Not directly observed**: no real package was ever installed, so the behavior of `sign_verify` on the rootfs on real hardware remains untested.
- **Verification at QNX boot (INFERERENCE):** the strings point to CRC (`verifyCRC`), but `rprc`/`verifyCRC`/`factorydatareset` **could not be disassembled** (compressed IFS, `ifsdump` missing) → no absolute certainty that boot does not verify something else (e.g. rootfs hashes with a different key).
- **The GR86 build may differ from CP1.5** (different `mediakind`/`funckind` values; the GR86-specific `soft_vup` does not exist). The RE conclusions are based on the public CP1.5/Gen6, corroborated on the GR86 only at the log-flow level.
- **The revocation list** (`key_revo_info`) could block files by signing key — not explored in depth.

---

## Methodology and package provenance

Traceability protocol (model, year, market, family, bulletin, package, provenance, SHA-256), following the criterion of the Subaru references:

| Package | Reference model/year | Family | Bulletin | Provenance | SHA-256 (zip) |
|---|---|---|---|---|---|
| `FM1WxM073-980.zip` (3.76 GB) | Outback CP1.5 (Mid) 2023-25 | CP1.5 / Gen 4.5 | 15-305-22R | gen6firmware.com → Drive "June 2024" | `11186791da794ba34e23f505b071839c93b5c2949cf09697787cffdf57b78d59` |
| `FB1SBM151-380.zip` (0.98 GB) | Outback 22 Base (Gen6) | Gen6 / CP1 | — | gen6firmware.com → Drive "Nov 2023" (Version13 RC2304) | `5bfe25563ef03ad92b898c780ff7f1503734fe2889ebad0f16748e36aeb1de0a` |

- Reused open-source tools: `github.com/sparkcyf/subaru-denso-tools` (`unpack_pkg.py`, `verify_hashlistex.py`); own RE with Ghidra 11.3.2 headless (Jython) on `soft_vup`.
- **No firmware dump/binary is uploaded to the repo** (`.img`, `.bin`, `.pkg`, `.zip`) nor personal data (VIN, unit serial): they are shared outside of git. Only analysis and text.

---

## Next steps

1. **Get a real GR86 package** (`rb_update_..._GR86_HU_A_13/14.zip`, via T3/dealer or the USA community) → it would allow (a) confirming whether the GR86 signs the rootfs, (b) building a stick that passes verchk and reaches installation to **observe `sign_verify` on real hardware**, (c) extracting the exact model ID and `AUDIO/`+`MSOC/` layout.
2. **Get `ifsdump`** (QNX SDK or open-source IFS decompressor) → disassemble `rprc`/`verifyCRC`/`factorydatareset` on the QNX side and settle the boot verification.
3. Compare the file inventory and module IDs of the real GR86 package against the Gen6/CP1.5 samples (SHA-256 protocol above).

---

## Cross references

- `docs/2026-12-10-denso-gr86-brz-platform-research.md` — Denso platform + reference Subaru firmwares.
- `docs/2026-12-10-custom-firmware-research-status.md` — status and phases (this doc pushes Phase 1 and Phase 2).
- `docs/2026-12-11-redbend-ota-capture.md` — RedBend OTA capture.
