# FHI-sd.ifs engineering image: contents, format, and the (exhausted) boot-trigger search

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** US v14 package `TG1CMM160-980` · **Region:** US
**Date:** 2026-12-17
**Sources:** `dos/FHI-sd.ifs` (20,007,364 B) extracted from the QRFS qnx6 image (`NAVIQRFS/QNX_rfs.img`) of the official US v14 update package; its embedded startup-script and config files.
**Method:** offline IFS decompression (UCL-NRV2B) + static config/string analysis. Config facts only — no key material extracted or reproduced. Nothing booted, flashed, or modified.
**Convention:** **[V]** verified directly (files/configs) · **[I]** inference · **[GAP]** no evidence yet.

"FHI" = Fuji Heavy Industries (Subaru); "sd" = SD card. A QNX engineering/service image staged on the production QNX partition — documented nowhere else in the repo (the QRFS analysis so far stopped at `basefs.ifs`/`early.ifs`).

## 1. Location and format [V]

- Lives at `dos/FHI-sd.ifs` inside the QRFS (qnx6) partition (eMMC `hda6`/`hda7`, A/B), which the production hypervisor mounts read-only at `/mnt2` (`mount_qnxrootfs_{1,2}.sh`). File mode 0o100444.
- **Standalone bootable image**, same outer shape as the production `hvImage_abl_emmc`: 32-bit ELF IPL at offset 0, QNX startup-header (sig 0x00ff7eeb) at 0x200, UCL-compressed startup+imagefs (53,209,732 B uncompressed), x86-64, QNX SDP 7.0 GA (BSP `SVN825354_JBN21 (ABL, x86-APL)`), GVT-g.
- Its embedded startup-script announces a **hypervisor guest** ("QNX Neutrino 7.0 GA x86_64 on QNX Hypervisor Virtual Machine"): `devb-virtio` + `devnp-virtio.so`, static IP `172.16.21.2/24` gw `172.16.21.3`, then inetd, sshd, qconn, `sh`, and a chain into `/base/scripts/qnx_setup.sh` if present. The image ships `devb-sdmmc` + `fs-dos.so` as files but its script never starts them and never mounts any FAT/SD media.

## 2. Engineering access posture (by design) [V]

Config observations from the image's own files:

- `etc/passwd`: root with an **empty password field** (`root::0:0:Superuser:/root:/bin/sh`).
- `sshd_config`: `PermitRootLogin yes` (annotated in-file as a debug setting), `UsePrivilegeSeparation no`; the boot script generates a host key at first start and launches sshd.
- **qconn on tcp/8000** (`etc/services`): QNX's remote-debug agent — unauthenticated process spawn / memory read-write / file transfer = root-equivalent remote control.
- Instrumented microkernel (`procnto-smp-instr`), `inetd`, `esh`, `etc/motd` ("Welcome to QNX-RTOS!").

Contrast with the production hypervisor host (`PermitRootLogin no`, `PermitEmptyPasswords no`, `MaxAuthTries 1`, locked accounts). [I] If its boot trigger exists, this image yields trivial QNX root + qconn — a strong service/research access vector that exists by design.

## 3. Boot-trigger search: exhausted offline [V negative results / GAP closure]

Verified negatives across the whole update payload:

- No `FHI-sd` or `dos/` reference in the hv image, the hv startup-script (fully unconditional: pci-server → … → mount-setup → detectAndRunAddSetup; no media probe, no conditional boot), `hv_soft_vup` (manages only repro/update flags — `.repro_qnx_update_file`, `repro_enable_qnx_{1st,2nd}`, `repro_enable_linux_*` — which select the QRFS A/B mount and the Linux slot, never a boot image), or either hvCtrlServer binary.
- The package's NAVIHVOS group carries the hv boot partitions' *content* plus hda4 env staging, but never the **ABL/IFWI boot block** that actually picks a boot image — so the selection logic is not offline-observable from anything the updater ships. [V for the search; I for the selector's location]

Trigger candidates, ranked by offline support [I]:

1. **ABL boots it from removable FAT media** — most consistent with the name and with the shipped `fs-dos.so`/`devb-sdmmc`; the QRFS copy sits in a directory literally named `dos/`, plausibly the staging source for that medium (SD slot if present, or USB).
2. **ABL strap/service-mode flag** (GPIO strap or hda4 env flag) switching the boot image — no such flag file is visible in the package's hda4 staging.
3. **qvm guest start** — the hv guest table could point a guest at the image, but no `qnx.config` ships in the package and the starter's data check `stat()`s the config first: not armed on a stock unit.

Closure requires a bench experiment [GAP]: boot an authorized bench unit with a FAT32 SD card carrying `FHI-sd.ifs` at its root while capturing the ABL UART banner, then identify the running image (qconn :8000 / 172.16.21.2 presence).

Cross-references: `2026-12-16-hu-architecture-map.md` (QNX images inventory), `2026-12-17-hv-udp-control-plane.md` (same hv software seat), `docs/updater/2026-12-16-updater-gates-and-dump-pkg.md` (package layout).
