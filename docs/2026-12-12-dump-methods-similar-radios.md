# Dump methods on similar radios — external research (2026-12-12)

Context: GR86 Denso HU `TG7CMM130-680`, CP1.5 family (x86 Apollo Lake, QNX Hypervisor +
Neutrino 7 + Linux guest via qvm, eMMC storage). Goal: full firmware/eMMC dump
from a donor unit on a bench, **without desoldering the chip**. GR86 raw material
(base package) still has no public source — T3 confirmed dead (see §3).

## 1. Dump methods tried by the community on similar radios (ranked for us)

### A. Serial/UART console → shell → dump (the most promising)
- **Gen3 StarLink (Harman QNX)** — emtee40/subaru-starlink-jailbreak, sgayou/subaru-starlink-research:
  disassemble, inventory chips, and "find the 9600 or 115200 baud serial port that every
  embedded system always has" (DigiKey cables) → local code execution (unprivileged
  shell: `cd`, `echo *`) → persistent root via update images. Requirements: serial+USB
  access, encryption keys of the updates and an official update.
- **MIB2 Harman (QNX)** — r/CarHacking: "UART on the rear connector shows the boot console
  and gives a login prompt"; plus a debug interface over **USB Ethernet with a specific
  vid:pid**: plugged in from boot it is enabled with a static IP → telnet. The root hash
  is extracted from the firmware packs and can be brute-forced.
- **MIB STD2 (Technisat QNX)** — with serial console/telnet (`root/root` on some units),
  the **MIB STD2 Toolbox** (olli991) has a `dump → eMMC content` menu that dumps the eMMC to
  USB/SD (~7.3 GB free).
- **Our RE already knows**: `devc_serpci` exposes PCI serials (`/dev/ser3`…) on CP1.5 — the
  GR86 board probably has UART test points/header. sparktour (CP1.5 platform):
  "access to a shell, serial port and debugger is usually restricted" on
  production units — restricted ≠ nonexistent; he exported his own unit.
- With a shell: `dd` of the eMMC (QNX: block device; GR86 DLT shows `[mmc1]`) or dump
  over the network (hakstuff.net technique: raw block device over SSH).

### B. eMMC test points / probes — without desoldering the chip
- **MIB STD2 (Feserich/mibwiki-mirror)**: "the only way to read the eMMC is to connect to the
  through-hole plating on the PCB — soldering very thin wires to the holes or contact them
  with probes" → SD card reader → raw dump to the Linux host (HDD Raw Copy Tool / dd).
  **ISP reading** variant documented (attached in the mhhauto thread).
- **Gen3 StarLink**: "dump the contents via attaching test points to nearby leads" — honesty:
  it requires a fairly expensive stereo microscope.
- **GM gminfo (lvalen91)**: offline dump of **BGA-153** eMMC (standard package), AB0 in
  misc partition, CRC32 recalculation.
- Note: the chip stays on the board; only micro-soldering of wires to test points. The user's
  restriction is "do not desolder the chip" — compatible, but it is their decision (fine skill).

### C. Bootloader/fastboot vector (speculative for Denso, proven on similar platforms)
- **GM gminfo**: ELK = **Intel Kernelflinger fastboot** (kernelflinger-07.02), reachable via
  diagnostic channel (ConnToOTA_BootELK / ConnToLifecycle_BootELK → IPC → HECI → ABL) —
  fastboot flash/unlock vector; "USB storage is unsupported" (no dump via storage).
- **Toyota RAV4 2019 (Android QCM6125 HU)** — armeehn/device-reveng: **EDL** mode
  (`adb reboot edl` + 4PIN USB cable) → read-only dump of all partitions
  (`edl.py rl <dir> --memory=ufs --loader=… --genxml`), TWRP-in-RAM root without persisting.
- **Our platform**: Apollo Lake x86 + `hvImage_abl_emmc.img` (ABL naming; externally
  ext2 containing the QNX host IFS, according to sparktour). If Denso's ABL exposes an
  ELK/fastboot-like mode triggerable via diagnostic/USB/UART strap → dump without opening the
  unit. **Research lead, not a plan.**

### D. Chip-off (EXCLUDED — user restriction; documented for completeness)
- Full loop in an XDA thread (MIB2 Technisat): desolder eMMC → dump via SD reader →
  `qemu-img convert raw→vmdk` → modify in a QNX VM (e.g. add a serial shell to
  `/fs/hd1-qnx6/tsd/bin/system/startup`: `echo ser1 "/bin/login -f root" qansi-m on > /tmp/ttys`
  + `/sbin/tinit -f /tmp/ttys &`) → `vmdk→raw` → rewrite → resolder.

## 2. Offline flow after any dump (community standard)
- raw → `qemu-img convert -f raw X.bin -O vmdk X.vmdk` → Neutrino 6.5 VM (MIB) or **sparktour's
  QEMU/KVM CP1.5 lab** → mount QNX6/ext4 → extract/modify → rewrite.
- **sparktour** (blog.sparktour.me, 2026-10-19, originally Chinese; "From bzImage to Nested VMs"):
  full recipe for our exact platform — `hvImage_abl_emmc.img` = ext2 →
  `/hvImage_abl_emmc` (IFS) → `ifsdump` (qnx_dumpers) → `hv-original.elf`; Linux guest =
  "ADIT embedded Linux Platform / Genivi6" 4.9.52 via qvm; `devb-sdmmc` bound to
  `sdhci-pci` → `/dev/hda`; stub of the MFi authentication chip (ABI gotcha: 16-bit length field zero-extended to 64);
  IFS editing (entries/offsets/sizes/checksums); qcow2 overlays. He exported from HIS real
  unit: kernel, file archive and raw block image (method not published). Cited refs: Jetset research, MetaEmu.
- Potential for the project: **offline rehearsal of custom package behavior**
  (boot chain, services) before touching the car.

## 3. Firmware sources landscape (raw material)
- **Sharing community = Subaru only** (zero Toyota/GR86/BRZ; `site:gen6firmware.com
  toyota|GR86|BRZ` → empty):
  - Hub: **gen6firmware.com** (Blogger "chvvkumar's 2020 Subaru Outback") + subaruoutback.org
    (gigathread 517684; "Denso CP 1.5 Software Thread 2023-2024 MYs" 549346).
  - **June 2024 CP1.5**: Drive `1934DeFCbt_HCfl5JaINI8qkyyYCvcT8G` = **FM1WxM073-980.zip
    (3.76 GB) — identical to ours (provenance verified)** + TSB 15-305-22R_061124.pdf.
  - **February 2024 CP1.5**: Drive `1fUUBE-P6ta4V9xKuhocmjCFN8lLDeSXs` = F91WxM053-880.zip
    (3.76 GB) + TSB 15-305-22R_020124.pdf.
  - **Nov 2023**: Version13(RC2304) — F51XH/F51XM (Wilderness), FB1SH/FB1SM/FB1SB M151-380
    (Outback; **FB1SBM151-380 = our Gen6 reference**), F31B… M151-680 (21MY), F11G…
    M153-080 (20MY). Drive `1kOG5pkW4XSJgorEbcjlq_vh2hNxMCIII`.
  - March 2023 (Drive `1jnbLvJW-wP08LYdSCUwFdhj3n_m65k5f`), October 2022 (Drive
    `1j2RVZks6YJ7N9gN8wlz8N4cQdvEPfUeq`), April/January 2022, October 2021, December 2020,
    '504 (mega.nz). Live community: 24h Drive quota ("too many people downloaded").
- **GR86/BRZ zips: dealer network only**:
  - Toyota T3: `t3.tms.toyota.com/t3Portal/calibration/rb_update_2024_GR86_HU_A_13`
    (embedded in the T-SB-0110-24 / MC-11012728 PDF). **Confirmed dead on Dec 12**:
    DNS resolves (206.114.112.60) but the TLS is cut from outside ("unexpected eof") =
    service restricted to the Toyota/dealer network.
  - BRZ: Subarunet (dealer). TSB 15-297-22 (BRZ 22-25MY, Gen4 Denso **CP1**), example
    folder "Version11(RC2208)_Fx1CMM13x-x8x".
- **BRZ lead**: the BRZ CP1 packages (`Fx1CMM13x-x8x`) are the closest documented
  relative of the GR86 HU (CMM13x series: TG7CMM130/TG1CMM130 vs Fx1CMM13x). Not installable on
  GR86 (different assy gate) but valuable for **structural comparison** (header,
  groups, entry format). If a BRZ zip appears shared in the community → grab it.
- **GR86 version ladder** (T-SB-0110-24, Dec 2024): 2022MY v9 (<T41CMM101-880) →
  OTA v10 (T41CMM121-870) → v11 zip `rb_update_2022_GR86_HU_A_11.zip` (2022MY:
  T47CMM132-180; 2023MY: TG1CMM130-680) → v12 (T41CMM141-870, T41CMM122-080, T41CMM142-070,
  T47CMM121-870, T47CMM141-870, T47CMM122-080, T47CMM142-070) → v13 zip
  `rb_update_2024_GR86_HU_A_13.zip` (2022-2024MY). **Our HU = TG7CMM130-680 = TG7 series
  posterior** to the TG1CMM130-680 of 2023MY → a newer TSB (2025/26) with a more recent zip
  may exist — look for it another time.

## 4. Recommendations
1. **Donor route unchanged** (Weber US: CC660 receiver ~$115 / CC650+screen ~$350; or
   BRZ unit) **+ concrete bench plan**: open → look for UART (method A first: devc-serpci
   test points) → fallback eMMC test points (method B, micro-soldering decision).
2. **Prior teardown research**: look for GR86/BRZ HU teardown photos to
   pre-identify UART test points and eMMC location (BGA-153?) before the
   donor arrives.
3. **Community BRZ zip** if it appears → structural comparison (closest relative).
4. **Community post (paused)**: there are active sharing communities (subaruoutback.org
   and parallels); a GR86/BRZ notice on ft86club/gr86forums or parallel threads could bear
   fruit — user's decision.
5. **Adapt sparktour's QEMU/KVM lab** for offline rehearsal of custom packages.

---

## 5. Residual RE — autonomous session (2026-12-12, afternoon)

### 5.1 Real CP1.5 CSV decrypted (SJIS→UTF8) — domain semantics
`REPRO_MNG.csv` (Subaru): header `ASSY 品番,MSOC,VCPU,CID,AUDIO,RADIO,DTV,SXM,MAP,GRC`
→ **9 domain columns** after the assy. Rows: assy wildcard + **MSOC column =
model-id subfolder** (`468700421*,FM1WMM,…` → `MSOC/FM1WMM/ALLUPD-NAVI.pkg`, matches
the zip). GR86 CSV = same structure (test: `468700490*,TESTMSOC,NA,NA,TESTAUD,…` →
`MSOC/TESTMSOC/`). `ssm_repro.csv` = separate format (EcuData/EcuMaker=SBR/System=CCU/
TargetSWID/TargetPartsNo/Model CH2/Grade High) — list of SBR updates for the FOTA/diag flow.

### 5.2 Regional variants of the expected name (soft_vup)
`%s/SOFTPKG/%s/ALLUPD-NAVI.pkg` + **`ALLUPD-NAVIG_JP.pkg`** + **`ALLUPD-NAVIG_LA.pkg`** —
the name depends on the region (EU=NAVI confirmed by DLT; JP=NAVIG_JP; LA=NAVIG_LA). Search:
`SOFTPKG/COMMON/` then `SOFTPKG/<model-id>/`. **There is no ALLUPD-AUDIO variant** → the
AUDIO domain probably expects the same `ALLUPD-NAVI.pkg` (the car session will confirm it).

### 5.3 CLARION confirmed on the real HU (DLT Dec 11)
`mvup_if.c|Mvup_nti_verup_func_result|1943/1944: res_soft_getver.pack_name:[CLARION]` and
`soft_name:[CLARION]` (×10 in DN_REPRO.158). GR86 audio identity = **CLARION** (vs memcmp
"YAMAHA" of CP1.5). `TG7CMM130-680` ×6001 in the corpus. Version **130-680 shared between
model lines** (BRZ 23-24 installed; FG1CMM130-680; F41CMM132-180) — same lineage,
different model prefixes (TG7/TG1/T41/T47/Fx1/FG1/F41…CMM13x).

### 5.4 hvImage_abl_emmc.img (QNX hypervisor host)
ext2 → `/hvImage_abl_emmc` (20.9 MB) = **"ipk." container** + **139 ELF** + compressed
LZO IFS (20.7→48.2 MB; dumpifs-c processes it). QNX BSP build:
`CP15_SL_mid_qnx_hypervisor_QNXBSP_XM_build/.../hardware/startup/boards/intel-abl/APL/`
→ **"intel-abl/APL" = Apollo Lake board; "abl" = board name, NOT Android Boot Loader**
(method C fastboot/ELK drops in probability on this platform). It contains several scripts
`#!/bin/sh`, LAPIC/APIC/ACPI/IMPS-IOAPIC, **hardware TCO watchdog** (`hw_wdg_tco.c` — careful
on the bench), PXE remnants. **Extraction pending** (requires terminal approval).

### 5.5 Build trees and architecture (strings)
Linux side: `CP15_SL_23_5CY_mid_factory_linux_repro_XM_build/linux/MVUP/src/mvup_{info_manager,
fileope,data_access,verchk,if}.c` (user `ivilinux`/jkfs). QNX side: `CP15_SL_mid_qnx_hypervisor_
QNXBSP_XM_build` (user `hcuuser`/jkfs). DLT app = `RPRO8ARPC`. Architecture: the Linux guest
(ADIT/Genivi6, kernel 4.9.52) runs the MVUP update manager; the QNX host/hypervisor handles
boot and flash.

### 5.6 PGVERCHK.DAT + verchk logic (decomp5 + disasm @004f7620)
- File = **0x118** header (u32 pack_num @0; media/slot bytes +4..+7) + per package:
  **0x1958** block + soft_num×**0x110** records. soft_num u32 @block+0x1034; software list pointer
  @block+0x1958 (in memory).
- Software record **0x110**: +0x00 soft_name[36]; +0x30 ver_before[32]; +0x54
  after_verup_ver[32] (**versions ≤13 chars**: TG7CMM130-680); +0x78 verup_kind u8;
  +0x108 verup_status u32; +0x10c u32 (size/dl).
- verchk_result db record: +0 list_no; +1 verupkind; +2 verup_status; +3 ver_before[0x20];
  +0x23 ver_after[0x20]; +0x63 name[0x20].
- `compare_version` = **consistency validator** PGVERCHK↔db (kind, name 32B, versions
  by exact equality, status, + count via check_verupsts_num). **It is NOT a numerical
  anti-rollback gate**: the resume requires string equality, not "newer". Hardcoded global
  32B @0x635bd0 = rejection sentinel if after_verup_ver matches (identity pending to
  read .rodata).
- `verchk_result_integ_check`: jump table by verup_kind (up to 0x15 = 22 kinds), version
  prefix comparison per kind (strncmp 13/14).
- Banners "VERCHK - [ RESUME!!! ] / [ NO RESUME ] / [ RESUME ]". Verchk results → diagnostic
  codes: set_diag_code(2,0) for result 3/6; (3,0) for 4; (5,0) for 9.
- **`/data/swupdate/ver_check/DCMBRIDGE_FOTA_CAMPAIGN_INFO.DAT`** — FOTA campaign info of the
  **DCM bridge (SOS/eCall)** in the ver_check flow → relevant for the SOS project (pending
  SOS module/antenna DTC diagnosis).
- Remote/OTA flow (`make_verchk_result_file_remote`): template 1 package × 3 softwares;
  embedded names "NAVIHVOS" + 2 tags (LE-decoded "NAVLIDIF"/"NAVIQDIF" + adjacent 0x46 bytes
  — hypothesis: DIF = **differential** OTA names for NAVILRFS/NAVIQRFS; verify); versions
  via `Rpvcmn_get_integrated_version`; name→kind via
  `mvup_download_remote_convert_soft_name_to_verup_kind`.

### 5.7 Japan and BRZ (source hunt)
- **gr86.org**: the GR86 JDM is sold **without a standard HU**; the 7" Toyota navi is an optional
  dealer installation; without language change and the navi does not work outside Japan; owners
  replace it with aftermarket. **Zero firmware sharing** → Japan = dealer route
  (low probability of a community source).
- **BRZ**: zips still only Subarunet/dealer (`Version11(RC2208)_ Fx1CMM13x-x8x`); no community
  hosting found. Sister build confirmed (CMM13x family, version 130-680 shared).

### 5.8 linux.pat — RESOLVED (RAM hibernation image)
Exactly 32 MiB. The QNX host's `ram_hibernation.sh` does `dd if=/mnt2/linux.pat of=/dev/ramex0`
(64 MB RAM disk) at boot → **linux.pat = RAM hibernation/state image** (fast resume),
NOT a boot kernel. It contains LZ4 data of `air_hibernation` (@~0x126000) + Linux kernel
strings (remnants of the dumped state). It lives in the `/mnt2` partition.

### 5.9 State of pending terminal items
1. ✅ IFS extraction of the hvImage — DONE (282 files in `hvwork/ifs2/`).
2. ✅ Round 10 (KEY_REVOKE) — DONE via disassembly (Ghidra's decompiler fails on
   `install_file_key_revocation` @004b6030 in 3 rounds: function too complex; the
   disassembly + the caller's gating give the answer). Sentinel .rodata read. See §5.10.
3. ✅ linux.pat magics — DONE (see §5.8: hibernation, not clean ext/ELF).

### 5.10 KEY_REVOKE + round 10 (resolved via disassembly)
- **`mvup_fileope_check_key_revocation_file` @4ebd70** = **name** matcher of the file
  (not of content): returns 1 if the name (a) does not start with `.` (0x2e), (b) has
  **length 22**, (c) 10-char prefix == **`KEY_REVOKE`**, (d) chars 18-21 == **`.DAT`**.
  → revocation file pattern: **`KEY_REVOKE********.DAT`** (KEY_REVOKE + 8 free chars
  + .DAT = 22).
- **Detection** (`chk_file_key_revocation` @4b5b30, mvup_download.c): iterates the package's software-files;
  calls check_key_revocation_file on each; if any matches (==1) it registers the
  package (0x98 B entry + name + offset) and returns 1.
- **Installation** (`install_file_key_revocation` @004b6030): **the caller gates it** —
  `call chk; cmp $1,%al; jne skip` (@4b6ae7/4b6af2): it is only called if detection returned 1.
  It opens the KEY_REVOKE file (`Rpfaw_posix_open`), reads it (0x998 bytes) and processes the
  revocation; open/read fail → error paths (4b6818/4b6858).
- **Conclusion: the absence of KEY_REVOKE is tolerated.** A package without the
  `KEY_REVOKE********.DAT` file → detection does not flag it → the revocation installation is skipped →
  the package installs normally. **Validates the rebuild pipeline (without KEY_REVOKE).** The
  revocation is a conditional path by name, not an installation gate.
- **.rodata sentinel @0x635bd0** = `"ZZZZ…Z"` (32×0x5a) = "version not
  set" placeholder. `compare_version` rejects (NO RESUME) if a record's after_verup_ver is
  32 Zs (it is not a magic-version sentinel).
- **soft_vup.bin = ELF 64-bit x86-64 Linux** (executable) → the RE'd MVUP manager (3.4 MB) runs
  in the **Linux guest**; the `hv_soft_vup` of the QNX IFS (71 KB) is the host's entry point.
- **Ghidra note**: project `svup8` corrupted (0 B `.gpr` + orphan `.rep`) → future rounds
  require a new project + `-import` (full re-analysis). The decompiler cannot handle this
  function (too complex); disassembly is the reliable route.

---

## 6. QNX host boot chain (hvImage) + Secure Boot + platform

IFS of `hvImage_abl_emmc.img` extracted (282 files: bin/, sbin/, scripts/, etc/, usr/) =
**boot rootfs of the QNX/hypervisor host** (Intel Apollo Lake).

### 6.1 Boot chain
1. QNX host boots (procnto + IFS). `startup` → `guestos-setup.sh` + `qnxapp-start.sh`.
2. `qnxapp-start.sh`: mounts disk → `mount_qnxrootfs.sh` (/mnt = **/dev/hda4**, QNX6) →
   `mount_ifs /mnt2/early.ifs` and `/mnt2/basefs.ifs` into `/usr/local/base` → **debug hooks**
   (`/mnt2/qnx_debug_early.sh`, `/mnt2/qnx_debug_base.sh` run if they exist) → QNX apps
   (`qnx_early_setup.sh`, then `qnx_setup.sh` after netsvc/audio/ocpbridge_i2c).
3. `guestos-setup.sh`: hibernation (`linux.pat`→ramex0) → PCI config (`pci-tool` at 0:30:0,
   0:25:0, 0:24:1, 0:22:0-2, 0:21:0-1, 0:15:0) → audio/network → **verifies the guest kernel
   signature** → `setpgrp /sbin/qvm @/mnt/vm/linux/linux.config` starts the Linux guest → launches
   `hv_soft_vup` (71 KB) → WLAN restore → DLT logging (`dlt-adaptor-stdin` SLC/SLOG).
4. `network-setup.sh`: `io-pkt-v6-hc` with virtual p2p host↔guest NICs; `inetd`; `ntpd -x -g`.

### 6.2 Secure Boot of the Linux guest (second signature layer)
- Guest kernel = `/mnt/vm/linux/bzImage`; VM config = `/mnt/vm/linux/linux.config`.
- **Signed RSA-2048/SHA256**, verified against `/etc/system/key/public-key.pem` (in the IFS;
  RSA-2048, exp 65537). **Partial** signature of the bzImage: only 3 chunks of 100 KB (offsets 0, 2 MB,
  4 MB) concatenated; linux.config verified in full.
- Auth failure → `guestos_auth_failed`, the guest does NOT boot. OK → `qvm` boots the guest.
- **Customization implication**: a custom guest kernel requires the private key (absent from the
  firmware) or replacing `public-key.pem` in the IFS (repack + re-sign hvImage, bypassing
  its own verification). Second layer on top of the package signature (KEY_REVOKE).

### 6.3 Storage (eMMC) and layout
- `emmc-setup.sh`: `devb-sdmmc ... naming="a0#" ... vid=0x8086,did=0x5acc` (Intel/Apollo Lake
  SDIO) → eMMC as **/dev/a0b*p0** (QNX naming).
- `mount-setup.sh`: **/dev/hda4** = QNX6 rootfs → /mnt (vm/linux/, mount_qnxrootfs.sh).
- **/mnt2** = partition with `early.ifs`, `basefs.ifs`, `linux.pat`, `qnx_debug_early.sh`,
  `qnx_debug_base.sh`.
- **Dump target (bench)**: full eMMC (dd of /dev/a0b* or all hda* partitions).

### 6.4 QNX host network (bench access)
- vp0 = **172.16.21.2/24** (intranet, p2p with guest), vp1 = **172.16.22.2/24** (extranet
  "for logging", bridge0). Default route 172.16.22.3 (gateway via vp1). Dummy hardcoded MACs.
- The host runs **sshd + inetd + ntpd + tcpdump** → possible shell over the network if reached
  at 172.16.21.x / 172.16.22.x.
- `tcpdump-SLC.sh`: captures **172.16.21.2 port 54534** ("SlaveController") → proprietary
  host↔something control protocol (lead for the bench plan).

### 6.5 Access / debug surface (donor bench)
- **UART**: `devc-serpci` (PCI serial driver) in the IFS → serial console possible.
- **Debug hooks**: `/mnt2/qnx_debug_early.sh` + `qnx_debug_base.sh` auto-run at boot
  if they exist → **code execution/root on the QNX host** if /mnt2 can be written to (via
  UART shell or by mounting the eMMC). Persistent access vector.
- **hv_soft_vup of the IFS = 71 KB** (update entry point launched by guestos-setup.sh and by
  hmvup.sh of the package) ≠ RE'd `soft_vup.bin` = **3.4 MB** (full MVUP+rpanz+verchk manager; md5
  different; NOT in the boot IFS — it lives in basefs.ifs/early.ifs or in the guest). The RE
  of PGVERCHK/verchk (§5.6) applies to the logic of the 3.4 MB manager.

### 6.6 Platform (confirmed)
- **Intel Apollo Lake**: `apl_ssdt.aml` (ACPI), `drm_intel_gp12_gvtg` (GVT-g, virtualized GPU
  for the guest), board `intel-abl/APL` in the QNX BSP build paths.
- Linux guest: ADIT/Genivi6, kernel 4.9.52 (strings), launched by `qvm` (QNX Virtual Machine
  monitor = type-1 hypervisor). QNX host: procnto + IFS, QNX6 fs, CAM storage (devb-sdmmc),
  io-pkt-v6-hc network.

### 6.7 hv_soft_vup (71 KB) — host update orchestrator + Secure Boot gatekeeper
QNX host update entry point (launched by `guestos-setup.sh` with `on -p8r` and by `hmvup.sh`
of the package). ELF x86-64 **QNX shared object** (interp `ldqnx-64.so.2`), **stripped** (no
sections or static symbols). The strings reveal it is the **full update/repro manager
+ guest boot chain verifier**:
- **Network server (RE with r2, fcn.0000ca60, noreturn, called from main)**: **TCP
  server on port 52001** (socket AF_INET/SOCK_STREAM, bind INADDR_ANY, backlog 5) that
  **accepts ONLY connections from `172.16.21.3`** (the Linux guest): `inet_ntoa` of the peer +
  `repe cmpsb` (11 chars) vs the string `"172.16.21.3"` @0xd460; any other IP → close and
  loop. Allowed connection → `setsockopt` (level 0xffff, optname 0x1006) + **handler
  fcn.0000c980** (169 B): reads **4 bytes = u32 command code** and switches on **7 commands
  (0-6)** with jump table @0xd340 → cmd 5/6 → fcn.0000c830(esi=5/6), cmd 4 → fcn.0000c660,
  cmd 3 → fcn.0000c570, cmd 2 → fcn.0000c470 (cmd 0/1 → other handlers). **Update control channel =
  guest MVUP (172.16.21.3) → host hv_soft_vup over TCP 52001**, gated by internal IP
  (not exposed to USB/WiFi). Command semantics (RE sub-handlers, r2 with `scr.color=0`): each cmd = [read request `bed0`]
  → [transform `c040` (self-contained, 0 libc = integrity CRC/hash)] → [memcmp 32 B vs magic
  `s1`] → [own operation] → [write response 208 B `bfb0`]:
  - **cmd 0/1** → no-op (immediate return, jump to epilogue).
  - **cmd 2** (`c470`→`4df0`): management of the **QNX update file** — stat/open/remove/fsync
    on `/mnt/vm/` (`repro_qnx_update_file`). Req 40 B → resp 208 B.
  - **cmd 3** (`c570`→`5980`): **hvImage repro** operation — references `/repro/hvimg/`.
    Req 36 B → resp 208 B.
  - **cmd 4** (`c660`→`5af0`): **variable-length hvImage blob write** — reads the
    `size` field → malloc(size+0xb0) → open/lseek/fsync writing to `/repro/hvimg/` (bulk
    transfer of the hvImage backup).
  - **cmd 5/6** (`c830`→`5eb0`, esi=5/6): **trivial** operation (`5eb0` without libc/strings —
    probable flag/state setting, cf. `repro_enable_linux_1st..6th` / `repro_enable_qnx_1st/2nd`).
  → Confirms the host's repro role: hvImage backup in `/repro/hvimg/`, QNX update file
  in `/mnt/vm/`, enable states per config. On the donor bench, with a shell in the guest
  (172.16.21.3) one can talk to the host over TCP 52001 (u32 cmds) — internal, IP-gated.
- **Guest boot artifacts** (each with `.hash` + `.sign` + `.sign.hash`): `bzImage`,
  `linux.config` + **`linux.config_1..6`** (6 variants), `hv_setup.sh`, `guest_setup.sh`,
  `mount_qnxrootfs{,_1,_2}.sh`. It verifies them (hash+signature) and selects which one boots the guest.
- **Its own boot image**: `hvImage_abl_emmc.img` + `.hash` → it can update/replace the
  hvImage (states `repro_hv_backup` / `repro_hv_replacing` / `repro_hv_replaced`).
- **repro / rollback**: backups in `/repro/back/`, `/repro/back/linux/`, `/repro/hvimg/`;
  state machine `repro_enable_linux_1st..6th` (↔ linux.config_1..6), `repro_enable_qnx_1st/
  2nd`, `repro_internal_status_replaced/replacing_m/n`, `repro_qnx_update_file`.
- **eMMC partitions**: `/dev/hda0, hda1, hda4, hda5, hda19`; fs `qnx6`; `mount`/`umount` +
  `mount_qnxrootfs*.sh`.
- **Customization implication**: the guest boot chain (bzImage + linux.config_N) is
  hash+signature-verified by hv_soft_vup → a custom kernel/config requires regenerating `.hash`+`.sign`
  (private key) or patching hv_soft_vup's verification. The hvImage is also updatable
  (`.hash`). The network server (172.16.21.3) = possible update trigger vector.
- **Note**: `hv_setup.sh`/`guest_setup.sh` are NOT in the IFS (on the eMMC /mnt or /repro, or
  generated by the update). The IFS's `scripts/qnx/` only contains `qnx-disk-mount.sh`.
