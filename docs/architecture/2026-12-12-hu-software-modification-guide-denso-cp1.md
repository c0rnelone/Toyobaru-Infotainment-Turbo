# HU software modification guide — Toyota GR86 / Subaru BRZ (Denso CP1, Intel Apollo Lake platform)

> **Goal:** detailed, operational reference for modifying the software of the GR86/BRZ Denso
> infotainment unit (2nd gen, project `CP1CCU` / `CP1.5`).
> **Date:** 2026-12-12. **Status:** feasibility model closed on the public
> Subaru CP1.5 package (`FM1WxM073-980`); the official GR86 package is missing (see §10).
> **Convention:** every fact is marked **[VERIF]** (checked with Ghidra/objdump/r2/live DLT)
> or **[INF]** (reasonable inference, untested). Never upload dumps/binaries to git
> (`.bin/.img/.pkg/.zip`), the VIN or unit serial numbers (repo rule).

---

## 0. Executive summary (TL;DR)

- The HU is a **QNX host (hypervisor) + a Linux guest (ADIT/Genivi6)** virtualized with `qvm`
  on **Intel Apollo Lake** **[VERIF]**.
- The software is distributed in an **`ALLUPD-NAVI.pkg` package** (big-endian `TIFF/NAVI`
  container) with 4 image groups: QNX rootfs, Linux rootfs, host components (bzImage, VM configs,
  hvImage) and audio/logging (VR) **[VERIF]**.
- **Forging layer:** the **rootfs** images are integrity-checked with **CRC-32** (HASHLISTEX), without
  cryptographic signature → they can be modified and CRCs recalculated **[VERIF, high confidence]**.
- **Layer that cannot be forged without the private key:** the **guest kernel** (`bzImage`) and the **VM configs**
  (`linux.config_N`) are signed **RSA-2048/SHA256**; they must be kept **byte-identical**
  **[VERIF]**. The guest verifies them against an embedded public key at boot **[VERIF]**.
- **KEY_REVOKE** (key revocation) is **optional**: its absence is tolerated (conditional path by
  name, not an installation gate) **[VERIF]**.
- **There is no numerical anti-rollback gate** in the update path: `compare_version` is a
  **consistency** validator (string equality), it does not compare "newer version" **[VERIF]**.
- **Recipe:** rebuild the package from an official base keeping the signed files
  byte-identical, modifying only rootfs, recalculating CRC-32 and without KEY_REVOKE → it passes verchk and
  sign_verify. Pipeline tested end-to-end offline on the CP1.5 prototype (§4, §9).
- **Real bottleneck:** no public official GR86 package exists; the GR86 raw material requires a
  donor route or dealer zip (§10).

---

## 1. Platform and architecture

**[VERIF]** (DLT logs of the real HU + RE of the CP1.5 package/firmware + strings of the boot IFS):

- **SoC:** Intel **Apollo Lake** (x86-64). PCI IDs `0x5AB2/B4/B6/B8` (I2C APL); Denso's
  driver uses the legacy "baytrail" naming. The QNX BSP board is `intel-abl/APL` — **"abl" is the board
  name (Apollo Lake), NOT Android Boot Loader** (this lowers the fastboot/ELK route).
- **Hypervisor:** QNX Neutrino as **host** + **QNX Virtual Machine monitor (`qvm`)** (type-1
  hypervisor). The **Linux guest** is ADIT/**Genivi6**, kernel `4.9.52-i915-gvt_qnx`, virtio
  rootfs (`/dev/vdb`), with **GVT-g** (virtualized Intel GPU, `drm_intel_gp12_gvtg`).
- **Internal network:** QNX host `172.16.21.2` (vp0, p2p intranet with the guest) and `172.16.22.2` (vp1,
  "for logging" extranet); gateway `172.16.22.3`. The Linux guest is `172.16.21.3`. Dummy
  hardcoded MACs. The host runs `sshd` + `inetd` + `ntpd` + `tcpdump`.
- **Storage (eMMC):** controlled by the QNX host via `devb-sdmmc` (`naming="a0#"`,
  `vid=0x8086,did=0x5acc`) → the Linux guest sees it as virtio `vdb/vdd/vde`. On the host:
  - `/dev/hda4` = QNX6 rootfs → mounted at `/mnt` (contains `vm/linux/bzImage`, `linux.config`).
  - `/mnt2` = partition with `early.ifs`, `basefs.ifs` (QNX app IFS), `linux.pat` (hibernation)
    and the debug hooks.
  - The full eMMC is seen as `/dev/a0b*p0` (QNX naming of `devb-sdmmc`).
- **Project components:** codes `CP1CCU` (GR86) / `CP1.5` (Subaru Outback/Forester Gen 4.5);
  DLT log app `RPRO8ARPC`; update daemon `soft_vup` (MVUP).

---

## 2. Boot chain and Secure Boot (the two signature layers)

**[VERIF]** (IFS of `hvImage_abl_emmc.img` extracted with `dumpifs`, 282 files):

### 2.1 Host boot chain
1. The QNX host boots (procnto + IFS of `hvImage_abl_emmc.img`).
2. `startup` → `guestos-setup.sh` + `qnxapp-start.sh`:
   - `qnxapp-start.sh`: mounts disk → `mount_qnxrootfs.sh` (`/mnt` = `/dev/hda4`, QNX6) →
     `mount_ifs /mnt2/early.ifs` and `/mnt2/basefs.ifs` into `/usr/local/base` → **debug hooks**
     (`/mnt2/qnx_debug_early.sh` and `/mnt2/qnx_debug_base.sh` run if they exist) → QNX apps.
   - `guestos-setup.sh`: hibernation (`dd /mnt2/linux.pat → /dev/ramex0`, 64 MB RAM disk) → PCI
     config (`pci-tool`) → audio/network → **verifies the guest kernel signature** → if OK,
     `setpgrp /sbin/qvm @/mnt/vm/linux/linux.config` starts the Linux guest → launches `hv_soft_vup`.
3. `network-setup.sh`: `io-pkt-v6-hc` with p2p host↔guest NICs; `inetd`; `ntpd`.

### 2.2 Secure Boot of the Linux guest (signature layer 2)
- The guest kernel (`/mnt/vm/linux/bzImage`) and the VM config (`/mnt/vm/linux/linux.config`)
  are **signed RSA-2048/SHA256**, verified against **`/etc/system/key/public-key.pem`** (RSA-2048,
  exp 65537, present in the boot IFS).
- **Partial signature of the bzImage:** only 3 chunks of 100 KB are verified (offsets 0, 2 MB and 4 MB of
  the concatenated bzImage); `linux.config` is verified in full.
- Auth failure → `guestos_auth_failed`, the guest **does not boot**. OK → `qvm` boots the guest.
- **Implication for customization:** a custom guest kernel/config would require the **private key**
  (absent from the firmware) or replacing `public-key.pem` in the IFS (repacking and re-signing the
  hvImage, bypassing its own verification). **The practical route does NOT touch the guest kernel**: the
  app rootfs is modified (layer 1, CRC-32), not the kernel.

### 2.3 Signature layer 1 (update package)
- Package integrity is verified by **CRC-32** (HASHLISTEX) for the rootfs images, and
  by **RSA-2048 signature** (`.sign`) only for `bzImage` and `linux.config_N`. See §3 and §4.

---

## 3. Update package format (`ALLUPD-NAVI.pkg`)

**[VERIF]** (parsing of the real 4.67 GB CP1.5 package + `unpack_pkg.py` from the
`subaru-denso-tools` repo + Ghidra on `soft_vup.bin`). **Big-endian** container, tag `TIFF`,
platform `NAVI`.

### 3.1 Package header
| Field | Offset | Size | Notes |
|---|---|---|---|
| `header_size` | `0x00` | be32 | CP1.5 = `0x1074` (4212); Gen6 = `0xF8C` |
| `platform` | `0x08` | 32 B counted | e.g. `NAVI` |
| `release` | `0x2C`/`0x30` | counted | e.g. `2000-01-01-01` |
| `format_tag` | `0x54` | 4 B | `TIFF` |
| `group_count` | `0x58` | be32 | CP1.5 = 4 |
| group offsets | `0x5C + 4i` | be32 | i = group index |

### 3.2 Group structure
- `name`/`version`: counted 32 B at `@+0`/`@+4` and `@+0x24`/`@+0x28`.
- `entry_count`: be32 `@+0x48`.
- **152 B entries** from `+0x4C`: `name` counted 128 B `@+0`/`@+4`, `type` be32 `@+0x84`,
  `size` be64 `@+0x88`, `offset` be64 `@+0x90`.

### 3.3 CP1.5 package groups (4 groups, 25 entries)
| Group | Content | Approx. size |
|---|---|---|
| `NAVIQRFS` | `QNX_rfs.img` (QNX IFS, MBR+qnx6) | 450 MB |
| `NAVILRFS` | `Linux_rfs.img` (ext4, guest rootfs) | 2.7 GB |
| `NAVIHVOS` | `bzImage`(+`.sign`), `linux.config_1..6`(+`.sign`), `hvImage_abl_emmc.img`, `hmvup.sh`, `mount_qnxrootfs*.sh` | ~30 MB |
| `NAVIVR` | `Linux_vr.img` (audio/logging, `natp.exe`=StarRec PAL) | 1.47 GB |

- The data goes **contiguous in table order** from `header_size`.
- **`bzImage`: real CRC = `0xffffffff`** (sentinel — the kernel is verified by signature, not by CRC).
- **`.sign`** = own 256 B entries (raw RSA-2048), different per file.
- `hvImage_abl_emmc.img` = real CRC, **not signed** by the package signature (but `hv_soft_vup`
  verifies its `.hash` — see §6.3).

### 3.4 HASHLISTEX.DAT (CRC-32 integrity)
- **Real 16 B header** = `>4H` [`size=16`, `count`, `record_size=160`, `flags=0x8000`] **+ 8 B
  of zero padding** (without the padding, the rebuild fails the size assert — confirmed pitfall).
- **160 B records** = `name` 128 B NUL + `CRC-32` be32 `@+128` + 28 B padding.
- CRC-32 for integrity (**forgeable**); it is not authentication.

### 3.5 Regional variants of the expected name
**[VERIF]** (strings of `soft_vup`): `%s/SOFTPKG/%s/ALLUPD-NAVI.pkg` (EU) +
**`ALLUPD-NAVIG_JP.pkg`** (Japan) + **`ALLUPD-NAVIG_LA.pkg`** (Latin America). Search:
`SOFTPKG/COMMON/` then `SOFTPKG/<model-id>/`. **There is no `ALLUPD-AUDIO` variant** → the AUDIO domain
probably expects the same `ALLUPD-NAVI.pkg` **[INF, to confirm in a car session]**.

---

## 4. Package rebuild pipeline

**[VERIF]** — operational and tested tools (in the work VM scratch, **not in git**
because they are large scripts; the logic is documented here):

- **`analyze_pkg.py`**: parses the package + applies the HU gates + `.sign` map + real CRC read
  from the package vs HASHLISTEX per group → generates `pkg_analysis.json`.
- **`rebuild_pkg.py`**: keeps the header and **repacks only `size` (be64 `@+0x88`) and `offset`
  (be64 `@+0x90`) per 152 B record**; data contiguous in table order from `header_size`;
  accepts **per-entry mods** (replace file); **regenerates HASHLISTEX per group** (real 16 B
  header); **without KEY_REVOKE**.
- **`verify_pkg.py`**: gates + structure + CRC + diff vs original (`--orig-analisis`).
- **`neg_test_gates.py`**: replicates the HU's 3 rejections on `header_size` (see §6.2).

**Correction (2026-12-18):** the scripts were **regenerated and are now in git** — `tools/firmware/rebuild-pkg/` (lean stdlib reimplementation: `analyze_pkg.py`, `rebuild_pkg.py`, `verify_pkg.py`, `neg_test_gates.py`, shared `pkgfmt.py`, plus a synthetic-fixture end-to-end suite `test_rebuild_pipeline.py` that runs in CI). The original 12-12 scratch copies were pruned and are lost. Re-proven the same day on a real GR86 v14 package (`MSOC/TG1CMM/ALLUPD-NAVI.pkg`, 4,339,236,930 B, 3 groups / 23 entries): structure analysis 0.3 s; rebuild modifying `hmvup.sh` (34→36 B) in 6.2 s (+2 B output); verify PASS — CRC tally **19 OK / 1 SENTINEL / 0 MISMATCH / 3 NO_RECORD** (matches the official-zips analysis per-package tally), diff = exactly the modified entry, and the original `hmvup.sh` record CRC **`65798c36`** reproduced byte-identically to the CP1.5 trial below (the 34 B hook stub is the same across platforms).

### Real trial (CP1.5 package, 4,667,449,176 B)
- `rebuild_pkg.py` → **8.8 s**, output 4,667,449,207 B (original + 31 B from `hmvup.sh` 34→65 B).
- `verify_pkg.py` → **PASS**: 19/20 entries with intact CRC register + 1 deliberately modified
  (`hmvup.sh`, CRC `65798c36`→`5bf82198`).
- `neg_test_gates.py` → the HU's 3 rejections reproduced (§6.2) + valid control accepted.

### Rebuild recipe (what to keep vs. modify)
1. **Keep byte-identical:** `bzImage`, `bzImage.sign`, `linux.config_N`, `linux.config_N.sign`
   (RSA-signed — they cannot be re-signed without the private key).
2. **Modify:** rootfs images (`Linux_rfs.img`, `QNX_rfs.img`, `Linux_vr.img`) — mount them
   (ext4 / qnx6), change what is needed.
3. **Recalculate:** CRC-32 of HASHLISTEX of each modified group.
4. **Omit KEY_REVOKE** (absent = flat, tolerated — §5).
5. **Keep** the original TIFF header fields (`header_size`, `platform`, `release`,
   `format_tag`, group offsets) and the table order.

---

## 5. KEY_REVOKE (key revocation) — optional, absence tolerated

**[VERIF]** (Ghidra/objdump on `soft_vup.bin`, functions `mvup_fileope_check_key_revocation_file`
@`0x4ebd70`, `mvup_download_chk_file_key_revocation` @`0x4b5b30`,
`mvup_download_install_file_key_revocation` @`0x4b6030`):

- **Detection** (`check_key_revocation_file`): it is a **file-name matcher** (not of
  content). Returns 1 if the name (a) does not start with `.` (0x2e), (b) has **length 22**,
  (c) 10-char prefix == **`KEY_REVOKE`**, (d) chars 18-21 == **`.DAT`** → pattern
  **`KEY_REVOKE********.DAT`** (KEY_REVOKE + 8 free chars + `.DAT`).
- `chk_file_key_revocation` iterates the package's *software files*; if any matches, it registers the
  package (0x98 B entry + name + offset) and returns 1.
- **Installation** (`install_file_key_revocation`): the caller **gates** it — `call chk; cmp $1,%al;
  jne skip` (@`0x4b6ae7`/`0x4b6af2`): it is only called if detection returned 1. It opens the file
  (`Rpfaw_posix_open`), reads 0x998 bytes and processes the revocation.
- **Conclusion: the absence of KEY_REVOKE is tolerated.** A package without that file → detection does not
  flag it → the revocation installation is skipped → the package installs normally. **This validates the
  rebuild pipeline without KEY_REVOKE.** Revocation is a conditional path by name, not
  an installation gate.
- **[INF]** The official CP1.5 package **does not include** KEY_REVOKE and it was not logged in any DLT session →
  absence = flat (CRC-32). The package's global crypto policy comes from there
  (`encryption_info{sig_type,sig_key,enc_key}`); without KEY_REVOKE, `sig_key=0` → unsigned files.

---

## 6. Update flow and gates (USB route)

### 6.1 Detection on the USB (rpanz_*/mvup_* sides, Linux guest)
**[VERIF]** (DLT of the real HU, sessions of Dec 11 and 12):
- The HU scans the USB **on the insertion event with the update screen open** (it also
  triggers when entering the screen with the stick already connected).
- `rpanz_fileope_check_file` looks for **`REPRO_MNG.csv`** at the root + subdirectories of
  `/media/usb-sda1-1-<idx>-1/`. Without a CSV with valid assy → it falls back to the old HASHLIST
  (`HASHLIST_OLD_NAME`).
- **The CSV DOES descend into subfolders** **[VERIF, Dec 12]**: CSV value of the domain → subfolder →
  expected name `ALLUPD-NAVI.pkg` (hardcoded per domain). E.g. row MSOC=`TESTMSOC` →
  `/media/usb-sda1-*/MSOC/TESTMSOC/ALLUPD-NAVI.pkg`.
- **Early cut by domains:** the failure of one domain aborts the chain before the following ones
  (AUDIO was never touched if MSOC failed first) **[VERIF, DLT Dec 12]**.

### 6.2 Package parsing gates (`rpanz_fileope_read_updatepackage`)
**[VERIF]** (Ghidra + DLT): `header_size` must satisfy **(1) ≠ 0, (2) ≥ 116, (3) < package_file_size**.
The test dummy died exactly at gate (1)/(2) → `Rpanz_analyze_package_media` returns
`0xfffffffe` → «No se pudo cargar el software» (Could not load the software). HU message ladder **[VERIF]**:
1. «no detecta el software» (does not detect the software) = candidate missing (silently skipped).
2. «No se pudo cargar el software. Desconecta el dispositivo USB…» (Could not load the software. Disconnect the USB device…) = candidate found + parsing
   failed.
3. «Se ha detectado una actualización de software. Pulse OK» (An update has been detected. Press OK) = valid load.
- **Safety rule:** do NOT press OK with KWIs/packages of another brand (brick risk). Cooldown
  **30 min** after a failed attempt (T-SB).

### 6.3 Version verification (verchk / PGVERCHK.DAT) and signature (sign_verify)
**[VERIF]** (Ghidra rounds 2-9 on `soft_vup.bin`):
- The USB→install chain: media check → `make_verchk_info` → **`PGVERCHK.DAT`** in
  `/data/swupdate/ver_check/` → `matrix_item_0001` populates sign_verify → `Rpdac_request_sign_verify`
  (**blocking RSA-2048**: `PEM_read_RSA_PUBKEY`/`RSA_public_decrypt`/`EVP_sha256`) →
  `Rprc_request_install_start` (RPRC flashes).
- **PGVERCHK.DAT format:** `0x118` header + `0x1958` package block + `0x110` software
  record (`name[36]@0`, `ver_before[32]@0x30`, `after_verup_ver[32]@0x54` ≤13 chars, `kind` u8
  `@0x78`, `status` u32 `@0x108`).
- **`compare_version` = consistency validator, NOT a numerical anti-rollback gate**: the summary
  requires **string equality** (kind, 32 B name, versions, status), not "newer version".
  Jump table by `verup_kind` (up to 0x15 = 22 kinds). `.rodata` sentinel @`0x635bd0` =
  `"ZZZ…Z"` (32×0x5a) = "version not set" (rejects if `after_verup_ver` is 32 Zs).
- **Anti-rollback conclusion [VERIF]:** there is no monotonic numerical gate in this route; the
  "do not downgrade" restriction (if it exists) would come from the package content/state, not from
  `compare_version`. **[INF]** The real anti-rollback (if any) would target monotonic state in
  hardware (OTP/RPMB) — not observed in the USB/update route.
- **Per-file signature:** `encryption_info{sig_type,sig_key,enc_key}` is passed by parameter; the
  public rootfs go **in the clear + CRC-32 only (no `.sign`)** → **modifying rootfs + recalculating
  the HASHLISTEX CRC should pass** sign_verify/verchk **[VERIF, high confidence]**. The boot chain
  RSA-2048 (bzImage/configs) **is not touched**.
- **CP1.5 key data:** official updates work with the same `soft_vup` → sign_verify does NOT
  cover RSA for the rootfs.

### 6.4 Guest↔host protocol for flashing (TCP 52001)
**[VERIF]** (r2 on `hv_soft_vup`, 71 KB, QNX host ELF x86-64):
- The host raises a **TCP server on port 52001** (INADDR_ANY) that **only accepts connections
  from `172.16.21.3`** (the Linux guest); other IPs → the connection is closed.
- The guest (MVUP, `soft_vup.bin` 3.4 MB Linux ELF) connects and sends **4-byte commands (u32)**;
  a dispatcher of **7 commands (0-6)**. Structure of each cmd:
  `read` → `transform` (self-contained CRC/hash) → `memcmp` 32 B vs magic → operation → `write` 208 B.
- Mapped semantics: **cmd0/1** = no-op; **cmd2** = management of the QNX update file (`/mnt/vm/`,
  `repro_qnx_update_file`); **cmd3** = hvImage repro (`/repro/hvimg/`); **cmd4** = writing of
  variable-length hvImage blob (`size` field→malloc→open/lseek/fsync to `/repro/hvimg/`);
  **cmd5/6** = trivial flag/state setting (cf. `repro_enable_linux_1st..6th` /
  `repro_enable_qnx_1st/2nd`).
- **Host role:** update orchestrator + **Secure Boot gatekeeper** (verifies `.hash`/`.sign` of
  bzImage/linux.config) + manages **repro/rollback** (backups in `/repro/back/linux/`,
  `/repro/hvimg/`; it updates itself: `hvImage_abl_emmc.img`+`.hash`).
- **[INF]** It is an **internal, IP-gated** channel (not exposed to USB/WiFi). On a donor bench, with
  a shell in the guest one can talk to the host over 52001.

---

## 7. CSV manifest (`REPRO_MNG.csv`)

**[VERIF]** (decryption of the real CP1.5 CSV, SJIS→UTF8 + RE of `soft_vup` + GR86 DLT):

- **Header:** `ASSY 品番,MSOC,VCPU,CID,AUDIO,RADIO,DTV,SXM,MAP,GRC` (the `品番` goes in SJIS
  `81 40 95 69 94 d4`; CRLF separator). → **9 domain columns** after the assy.
- **Rows:** `<assy>*,<subfolder per domain>` with `NA` in the domains without update.
  - The **assy** is matched with **wildcard `*`** (confirmed in code: character-by-character cmp,
    `0x2a`=wildcard, len 10). GR86 platform assy = **`468700490*`** (platform part number
    `TG7CMM130`, **not** the unit serial; it lives in `TY_PARAM_INDATA_STC` in **BCD**:
    `46 87 00 49 04` → "468700490*").
  - The **MSOC column value = model-id subfolder**: e.g. `468700421*,FM1WMM,…` →
    `MSOC/FM1WMM/ALLUPD-NAVI.pkg` (matches the zip layout).
- **GR86 domains** (DLT Dec 11): `NAVI`, `CLARION` (audio), `AUDIO`/gracenote, `MSOC`.
  **GR86 audio vendor = CLARION** **[VERIF]** (`res_soft_getver.pack_name/soft_name:[CLARION]`
  ×10 in DLT) — versus the `memcmp "YAMAHA"` of CP1.5 for the ADP domain. **[INF]** The vendor
  tag that the GR86 ADP KWI checks could be CLARION (confirm with a real package).
- **Model ID hardcoded per build [VERIF CP1.5]:** `14THENJP-AC01`; the filename must match
  (`memcmp(filename,model_id,8)` + `memcmp(filename+9,model_id+9,4)`). **[INF]** The GR86 will have its
  own model-id (it does not appear in the DLTs; the real package is needed).
- **`ssm_repro.csv`** (CP1.5) = separate format: `EcuData/EcuMaker=SBR/System=CCU/TargetSWID/
  TargetPartsNo/Model CH2/Grade High` — list of SBR updates for the FOTA/diag flow, related to
  `Mvup_auth_verify_key` (`u1_have_ssm`).

---

## 8. Versions and nomenclature

**[VERIF]** (GR86 DLT + T-SB-0110-24 + Subaru version tables):
- **GR86 HU version (EU):** `TG7CMM130-680` (read from the "System Information" menu and
  confirmed in DLT: path `/0/1/2/HCUSoft/DENSO/MSOC/TG7CMM130-680`).
- **Version format:** `<PART><NNN>-<NNN>` (e.g. `TG7CMM130-680`).
- **CMM13x family shared across model lines:** `TG7CMM130`/`TG1CMM130` (GR86),
  `Fx1CMM13x` (BRZ), `T41/T47CMM…`, `FG1CMM130-680`, `F41CMM132-180` — **same software lineage,
  different model prefixes**. The version **`130-680` appears shared** between several lines.
- **Public GR86 ladder (T-SB-0110-24 Rev1):** v9 `<T41CMM101-880` → v10 `T41CMM121-870` →
  v11 `rb_update_2022_GR86_HU_A_11.zip` → v12 → v13 `rb_update_2024_GR86_HU_A_13.zip` →
  v14 `rb_update_2025_GR86_HU_A_14.zip`.
- **[INF]** A Japanese GR86 would expect `ALLUPD-NAVIG_JP.pkg`; the JDM is sold **without a standard HU**
  (optional 7" dealer navi, only works in Japan) — zero community sharing.

---

## 9. Step-by-step modification procedure (the operational recipe)

> Premise: an **official base** is available (real GR86 package or donor dump) and a
> **sacrificial unit + full dump of the original** (repo safety rule, §10).

1. **Prepare the base:** obtain the official `ALLUPD-NAVI.pkg` (or extract it from the donor dump).
2. **Extract:** `unpack_pkg.py` (from the `subaru-denso-tools` repo) → groups + entries + HASHLISTEX.
3. **Analyze:** `analyze_pkg.py` on the package → `pkg_analysis.json` (HU gates + `.sign` map +
   real CRCs vs HASHLISTEX).
4. **Modify rootfs:** mount `Linux_rfs.img` (ext4) / `QNX_rfs.img` (qnx6) / `Linux_vr.img` and
   apply the desired changes (apps, audio, UI, non-boot configs).
5. **Rebuild:** `rebuild_pkg.py <base.pkg> <custom.pkg>` with the mods — **keeping
   `bzImage`/`linux.config_N`/`.sign` byte-identical**, recalculating the CRC-32 of the touched groups,
   **without KEY_REVOKE**, keeping the TIFF header and table order.
6. **Verify offline:** `verify_pkg.py <custom.pkg> --orig-analisis pkg_analysis.json` → it must give
   **PASS** (gates + structure + CRC + expected diff). Optional: `neg_test_gates.py`.
7. **Flash (on the sacrificial, with a previous dump):** mount the USB with the HU layout
   (`REPRO_MNG.csv` at the root + folders per domain + `HASHLIST`/KWIs if the old flow
   requires it), connect with the update screen open, and follow the HU's own updater.
   **Do NOT press OK** until confirming that the package is the correct custom one and the unit is sacrificial.
8. **Diagnosis:** export DLT (dealer menu → "Diagnostic log → Export to USB") to
   see the `rpanz_*`/`mvup_*` logs and confirm what the HU expected (paths, verchk, sign_verify).

---

## 10. Restrictions, risks and what is missing

- **[VERIF] Main bottleneck: no public official GR86 package exists.** The official package is only
  reachable through the dealer network or a donor unit (used GR86/BRZ + bench dump) — the donor route
  is the most direct.
- **[VERIF] Brick risk:** do not flash the daily-use car unit without a **sacrificial unit** nor a
  **previous full dump** of the original. The guest's RSA boot chain **is not touched** (it still
  verifies), but a corrupted rootfs can leave the HU unable to boot → the dump allows restoration.
- **Secure Boot:** modifying the **guest kernel** is not viable without the private key (§2.2). The
  realistic customization is at the **app rootfs** level (CRC-32, §4/§6.3).
- **Anti-rollback:** there is no numerical gate in the update route (§6.3); **[INF]** if a
  downgrade restriction exists it would target monotonic state in hardware (not observed).
- **Repo rules (CONTRIBUTING.md):** never to `main` directly (branch + PR, squash-merge approved by
  another person); **forbidden** to upload dumps/binaries (`.bin/.img/.pkg/.zip`), keys, VIN or
  radio serial numbers; before flashing, full dump of the original.
- **30 min cooldown** after a failed update attempt (T-SB). Do not press OK with a foreign package.

---

## 11. Verified vs. inferred (summary)

**[VERIF]** (Ghidra/objdump/r2 on `soft_vup.bin` + `hv_soft_vup` + IFS of `hvImage`; live DLT
of the GR86 HU Dec 11-12; public CP1.5 package dissected):
- Architecture (QNX host + Linux guest via qvm, Apollo Lake), boot chain, guest Secure Boot
  (RSA-2048/SHA256 + public-key.pem, partial bzImage signature).
- TIFF/NAVI package format (header, groups, 152 B entries, HASHLISTEX 16 B+160 B records,
  `.sign` RSA-2048), bzImage CRC=0xffffffff.
- Rebuild pipeline tested (rebuild 8.8 s + verify PASS on CP1.5).
- KEY_REVOKE optional and absence tolerated; parsing gates (≠0, ≥116, <filesize).
- verchk/PGVERCHK (format + `compare_version`=consistency, not numerical rollback); sign_verify
  blocking RSA only for signed files; rootfs = forgeable CRC-32.
- CSV (9 domains, assy wildcard, MSOC=model-id subfolder), descent into subfolders, per-domain short-circuit,
  CLARION as GR86 audio vendor.
- Guest↔host protocol TCP 52001 (command map 0-6), `hv_soft_vup` orchestrator/gatekeeper role.
- HU version `TG7CMM130-680`, shared CMM13x family.

**[INF]** (reasonable, untested on GR86 hardware):
- The AUDIO domain expects the same `ALLUPD-NAVI.pkg` (there is no ALLUPD-AUDIO variant).
- The vendor tag of the GR86 ADP KWI would be CLARION (in CP1.5 it is YAMAHA).
- The GR86 hardcoded model-id (it does not appear in DLT; the real package is needed).
- The real anti-rollback (if it exists) would target hardware (OTP/RPMB), not observed in the USB route.
- That modifying rootfs + recalculating CRC passes sign_verify/verchk on GR86 (high confidence from CP1.5,
  but **a real installation was never tested** — the GR86 package + sacrificial unit are missing).

---

## 12. Tools and artifacts (locations — the binaries do NOT go to git)

- **`subaru-denso-tools` repo** (cloned in the VM scratch): `unpack_pkg.py`,
  `verify_hashlistex.py`, `prepare_qnx_host.py`, `examples/linux-qvm.conf`, `serial_cmd.py`,
  `probe_rtsp.py`.
- **Rebuild pipeline** (VM scratch, `pkg-pipeline/`): `analyze_pkg.py`,
  `rebuild_pkg.py`, `verify_pkg.py`, `neg_test_gates.py` + `pkg_analysis.json`.
- **RE of `soft_vup.bin`** (scratch): `soft_vup.bin` (3.4 MB, guest Linux ELF x86-64) +
  `/tmp/svup_dis.txt` (disassembly) + Ghidra outputs `/tmp/ghidra_decomp*.txt`.
- **Host boot IFS** (scratch): `hvwork/ifs2/` (282 files extracted from
  `hvImage_abl_emmc.img`: setup scripts, `public-key.pem`, configs).
- **DLT corpus of the real HU** (outside the repo — they carry VIN): `~/drec*`.
- **Tools:** Ghidra 11.3.2 + Jython (`ghidra113_dir/`), radare2 (`r2`, with `scr.color=0`),
  `dumpifs` (askac/dumpifs, C, deps `liblzo2-dev`+`libucl-dev`), `objdump`/`readelf`.

---

*Findings marked [VERIF] are checked with tools on the public CP1.5 firmware and the
DLT logs of the real HU; the [INF] are inferences pending confirmation with the official
GR86 package and a sacrificial unit.*
