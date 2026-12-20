# VM rehearsal — how the emulation is set up, run, and what it has shown

**2026-12-19.** How the GR86 head-unit emulation is built and driven, and the run evidence from it.
Companion to [2026-12-17-vm-setup-guide.md](2026-12-17-vm-setup-guide.md) (step-by-step stack bring-up)
and [2026-12-17-vm-radio-emulation-status.md](2026-12-17-vm-radio-emulation-status.md). The scripts
referenced here live in [`tools/vm-emulation/`](../../tools/vm-emulation/). Disk images, rootfs/kernel
inputs, logs and captures stay local and are not committed. Legend: `[V]` verified from cited run
artifacts · `[I]` inference · `[GAP]` not established.

## Host and tooling (source: `vm-rehearsal/work/setup-report.md`)

- QEMU 11.1.0 (`qemu-system-x86_64.exe`) on Windows; accelerators **tcg** and **whpx**. WHPX fails on
  the research host (`WHPX: Unexpected VP exit code 4`), so **`-accel tcg` is the always-works
  fallback** actually used by the bench scripts (≈110 s boot). [V]
- Python 3.14 on the host; guest Python is 3.5.2 (no f-strings), glibc 2.24, kernel
  `4.9.52-i915-gvt_qnx-gbee1507`, no in-guest C compiler. [V]
- Inputs (verified present, unmodified): carved `NAVIHVOS` (bzImage + `linux.config_*` + signatures +
  `hvImage_abl_emmc.img`), carved `NAVILRFS/Linux_rfs.img` (3,670,016,000 B), the official
  `REPRO_MNG.csv`, and the updater RE report. Originals are never edited in place; the base image is
  attached `snapshot=on`. [V]

## How it is run

The two documented bring-up modes, both on Q35/TCG:

- **Bare shell** (`init=/bin/sh`): nothing auto-starts; the service-bus stack is started by hand
  (service_bus.ko → bus_proxy → service_manager → connectmanager → exfm/prcm → soft_vup). Two
  non-obvious fixes are mandatory every boot: create and mount `/dev/shm`, and raise
  `/proc/sys/fs/mqueue/msg_max` to 4096 (volatile) or `prcm`/`exfm` die silently. See the setup guide.
- **Full systemd boot** (drop `init=/bin/sh`): the real rootfs boots to multi-user; `service_bus.ko`
  loads and `service_manager`/`stc` come up. This is the mode the factory-display runs use. [V]

Driver scripts (in `tools/vm-emulation/`): `vm_console.py` (serial marker protocol, one connection at
a time), `xfer_to_guest.py` (base64 file push, md5-verified), `rpc_probe.py`/`inject_rpc.c`
(service-bus RPC), `prcm_boot_inject.py` (EXFM shm + power-queue injection to reach PRCM Active),
`peek_state.py`/`peek_slots.py`/`snapshot_state.py` (read-only state introspection), `fake_bus.py`
(local raw TCP/UDP fixture), and the radio/audio emulation runtime (`radio_runtime.py`,
`factory_runtime.py`, `firmware_vm.py`, `guest/`). The Windows launcher runs `firmware_vm.py run` with
a read-only USB media image and the default NIC disabled. [V]

Network: virtio-net **panics this kernel**; the only safe NIC is a USB `cdc_ether` hot-plug
(`device_add usb-net` via the monitor after boot). Add `172.16.21.2/32` to the guest loopback before
starting `stc` (it binds the unit's IP). [V]

## Run evidence — factory-display guest (source: `work/vm-us-v14/factory-hmi/functional-status.md`)

Firmware US v14 `TG1CMM160-980`; fixture profile grade 3 / dest 1 / car type 7. Observed working:
Linux boot to systemd multi-user with service bus + service manager active; AIRPlayer (as `ivilinux`)
submitting IVI surface 4097 with its left 800×480 region on layer 3; the factory home grid, Apps,
Settings (scroll index persisted across a cold boot, pixel-identical), Radio/Media/Phone/Maintenance
views; ALSA over QEMU USB Audio with the 440/660 Hz guest test tones captured on the host; FAT16
removable-media mount, song selection and transport controls; marker written to `/data`, `/pdm`,
`/log` and read back after a cold boot (one longer run remounted them read-only). [V]

Unverified in the VM `[GAP]`: end-to-end CarPlay/Android Auto/iPod/Bluetooth/voice; tuner/SXM/amp;
vehicle/cluster/camera/steering (needs the QNX vehicle peer); telematics/online; authenticated factory
update, A/B switching and secure-hardware operation. A separate test loaded the stock hypervisor
multiboot ELF on Q35/TCG but CPU 0 stayed halted at the same instruction pointer across two samples —
the production hypervisor guest launch did not run. The VM does not run the production QNX peer beside
Linux, emulate an ASIX/Realtek chipset, or reproduce physical USB wiring. [V]

## What the VM proved for the two specific tasks

- **SSH package build** (`build-ssh-package-v2`): the VM booted the stock kernel only to apply and
  verify the five rootfs edits on a copy of `Linux_rfs.img` (base image read-only via `snapshot=on`),
  `e2fsck` clean, file-level diff = exactly the allowlisted changes. It did **not** run the final
  package through acceptance, `PGVERCHK.DAT`, signature verify, or RPRC — those stay `[GAP]`. [V]
- **iAP2 overflow bench** (`bench-iap2-overflow-poc`): the guest ctypes harness loaded the stock
  `libipod-iap2-linklayer.so` (same bytes the live root `iap2_service` maps) and drove the real
  FileTransfer receive path to crash on the three-datagram trigger — crash PoC only. See
  [iAP2 heap-overflow note](../hardware/2026-12-19-iap2-filetransfer-heap-overflow.md). [V]
- **PRCM activation / update RPC** (prior rounds): the stack reaches PRCM Active (bitmask 0x07) and the
  version-check RPC returns a real result code rather than a state rejection; the USB-media update
  request never answered in the VM and `reply:6` was explicitly not treated as success. [V]

## Scope and safety

VM only — the physical unit is never flashed and, when used as a reference, its eMMC is mounted
read-only. Originals (firmware tree, Toyobaru clone) are untouched; new artifacts stay under the task
directories; the research workspace is not Git-managed. [V]
