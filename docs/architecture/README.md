# Architecture & platform — living doc

Current state of the platform knowledge: how the unit is built, how it boots, and how the pieces talk to each other. Deep dives are the dated notes in this folder (evidence log at the bottom).

**Reference unit:** GR86 2023 · Denso CP1 HU · firmware `TG7CMM130-680` · region EU.

## Verified state [V]

### Dual OS + bridge
- **QNX (host)** runs HMI, CAN stack, vehicle data, system services and DLT logging (`basefs` + `early.ifs`). **Linux (guest)** runs smartphone projection, app audio, telematics and user services (ext4 rootfs).
- Bridge: kernel modules `hydra_core/proxy/sdio` + `service_bus` over SDIO, loaded by systemd units (`hydra_*_load`, `service_bus_load`, `heartbeat_load`).
- CAN hardware chain: PCI serial (`devc-serpci`) → `/dev/ser2` @ 921600 baud → `devc-uartmid` multiplexer → `/dev/uart1` → `CANMID_UART`.

### Boot chain
- QNX uses **SLM** (System Launch Manager) with `slm-config*.xml`: uart (CAN chain), all (~32 components incl. PRCM, diag_service, qnx_soft_vup, dlt-daemon), animation, cam, hmi. Linux side: systemd with 179 units (SoftVup, ViewManager, ShortcutService, androidauto, audioapp, …).
- Guest kernel + configs are RSA-signed (`bzImage` + `linux.config_N` + `.sign`); the QNX side verifies CRC at boot. Full detail: [qnx boot verification](../updater/2026-12-17-qnx-boot-verification.md) and the [modification guide](2026-12-12-hu-software-modification-guide-denso-cp1.md) §2.

### Service bus & control planes
- Service bus protocol (QNX ↔ Linux) reverse-engineered with a reproducible fake-bus recipe: [service-bus-protocol](2026-12-17-service-bus-protocol.md).
- Machine-readable function catalog of the platform: [hu-functions-map.json](hu-functions-map.json) — all functions exported/imported by the 200 binaries and libs (134,020 exports); regenerable from the firmware with `tools/firmware/symextract.py` + `tools/firmware/catgen.py`.
- Hypervisor UDP control plane (hvCtrlServerStarter :50001 / hvCtrlServerClock :50002): request-gated, not injectable as shipped; audit in [hv-udp-control-plane](2026-12-17-hv-udp-control-plane.md).

### Filesystem mechanics
- qnx6 superblock checksum solved; raw-patch mechanics for planting debug scripts documented: [qnx6-raw-patch](2026-12-17-qnx6-raw-patch-and-superblock-checksum.md).
- FHI-sd engineering image contents + exhausted boot-trigger search: [fhi-sd](2026-12-17-fhi-sd-engineering-image.md).

### VM emulation
- The v14 Linux rootfs boots under QEMU; PRCM activation and the update RPC path were exercised end-to-end in the VM (PRs #23, #56).
- **The update RPC path is closed end-to-end in the VM [V]** — via the legitimate bus route, no stub and no phase machine: `Mvup_regist_service_start_ntiOps` (Call, param = integer 0) starts NTI (`reply:0`, `gu1_service_start_nti_flag` → 01), then `Mvup_req_soft_ver_chkOps` with a non-media tuple (`funckind=3`, or `1/0/0`) answers **`reply:6` synchronously** (outlen 201). The USB-scan tuple `1/1/1` never answers in the VM — the media-probe mechanism does not exist there [GAP]. `reply:6` semantics still undecoded [GAP]. Detail: [vm-prcm-activation](2026-12-18-vm-prcm-activation-findings.md) §Breakthrough.
- Setup guide: [vm-setup-guide](2026-12-17-vm-setup-guide.md) · status: [vm-radio-emulation-status](2026-12-17-vm-radio-emulation-status.md) · findings: [vm-prcm-activation](2026-12-18-vm-prcm-activation-findings.md) · tools: `tools/vm-emulation/`.

## Open questions [GAP]
- Full RE of the QNX-side services (update RXSWIN path is UDS-gated seed-key; DataDump internals partially traced).
- Boot-chain signature details beyond CRC (BootGuard/fuses) — only revealable with an eMMC programmer.
- VM bench end-to-end package validation is blocked by two open items: the media-probe mechanism (how the real HU's verchk USB scan discovers media) and the `reply:6` semantics.

## Evidence log
- 2026-12-11 [cp15/gen6 RE + GR86 oracle](2026-12-11-cp15-gen6-firmware-re-and-gr86-oracle.md)
- 2026-12-12 [HU software modification guide](2026-12-12-hu-software-modification-guide-denso-cp1.md)
- 2026-12-16 [HU architecture map](2026-12-16-hu-architecture-map.md)
- 2026-12-17 [service bus](2026-12-17-service-bus-protocol.md) · [hv UDP control plane](2026-12-17-hv-udp-control-plane.md) · [qnx6 raw patch](2026-12-17-qnx6-raw-patch-and-superblock-checksum.md) · [fhi-sd image](2026-12-17-fhi-sd-engineering-image.md) · [VM status](2026-12-17-vm-radio-emulation-status.md) · [VM setup guide](2026-12-17-vm-setup-guide.md)
- 2026-12-18 [VM PRCM activation findings](2026-12-18-vm-prcm-activation-findings.md)
