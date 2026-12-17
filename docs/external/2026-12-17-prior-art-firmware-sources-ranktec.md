# External landscape: prior art, firmware sources & the RankTec question (2026-12-17)

Findings from public sources relevant to VM emulation, graphics and the update path.

## 1. Public rehosting of our platform already exists (CP1.5)

**Blog: "From bzImage to Nested VMs: Building a Subaru DENSO Head Unit Debug Environment with QEMU/KVM"**
<https://blog.sparktour.me/en/posts/2026/10/19/subaru-denso-qemu-kvm-simulation/> (2026-10-19, upd. 11-16)

- Target: Subaru DENSO **CP1.5** (Outback 2023+; same family as our CP1: Apollo Lake,
  QNX hypervisor + qvm + Linux 4.9.52 `i915-gvt` guest, ADIT/Genivi6 Linux platform).
- Public sample used: `FM1WxM073-980.zip` (June 2024 CP1.5 update), `ALLUPD-NAVI.pkg`
  4,667,449,176 B, SHA-256 `c95d1b43...`, groups FM1WMM073-980.
- **Stage 1** boots the factory Linux kernel + ext4 rootfs directly in QEMU — same as our VM.
  Notably they use `virtio-net` successfully via a custom kernel cmdline
  (`virtionet=a0:b0:c0:d0:e0:f1;eth_inter;10.0.2.15;...`) where our kernel panicked —
  the trick is the qvm-style cmdline the kernel already expects.
- **Stage 2** runs a factory service (`carplayd`) and stubs the **MFi auth chip** via an
  `LD_PRELOAD` shared library implementing `MFiPlatform_*` (I²C chip absent in QEMU).
- **Stage 3** boots QNX itself: edits the IFS (`FHI-sd.ifs` → lab `hv-lab.elf`) — replaces
  serial driver with `devc-ser8250`, generic x86 PCI module, suspends graphics/audio, adds
  kernel + qvm config into the IFS, fixes offsets/checksums. Then **nested virt** on KVM
  (QNX L1 → qvm → Linux L2) with `sdhci-pci` + virtual SD card.
- **Graphics explicitly deferred** by the author ("worth a separate article"): Apollo Lake
  GPU + GVT-g is the path on the real device.
- Companion repo: <https://github.com/sparkcyf/subaru-denso-tools> — cloned locally at
  `~/fw-intake/gr86/sparkcyf-tools/`. Tools: `unpack_pkg.py`, **`verify_hashlistex.py`**,
  `prepare_qnx_host.py` (IFS rewriting), `serial_cmd.py`, `probe_rtsp.py`,
  `linux-qvm.conf`, `abort-demo.c`.

**Implication for us:** our updater-gate work matches their stage 1-2; their IFS/qvm work
gives us the roadmap for the QNX side without reverse-engineering it from scratch.

## 2. Graphics stack

- CP1.5 forum teardown (subaruoutback.org, Denso CP 1.5 software thread): **Adobe AIR**
  is used for system graphics/text — explains sluggishness (quad-core 1.8 GHz Atom).
- Hardware path: Apollo Lake iGPU; the Linux kernel is an `i915-gvt` build (GVT-g was the
  production virtual-GPU mechanism between QNX and Linux).
- Denso publishes OSS license information per model year:
  <https://www.denso.com/global/en/opensource/ivi/subaru/> — "2023 Model or later"
  matches our CCU generation. Direct downloads are **Akamai-blocked** from this network
  (403); browser or VPN needed. The License-Information zip enumerates every OSS component
  → the fastest way to enumerate the real graphics stack.
- Prior art for userspace-with-graphics rehosting on other head units (concept reference):
  `kjwamlex/Hyundai_Kia_ccNC_Emulator` (QEMU ARM64 + compatibility helpers, dashboard 1920×720),
  `crossworth/IHU629G-emulator` (ECARX Android, full partition dump + VNC).
  No public Denso CP graphics rehost found yet as of this date.

## 3. Firmware sources (public)

- **gen6firmware.com** (chvvkumar) — Gen4/4.5 Subaru firmware index with Google Drive
  mirrors per update wave (Outback/Legacy/BRZ side). June 2024 CP1.5 wave is what the
  blog uses.
- **NHTSA TSBs carry the official GR86 packages**: e.g. T-SB-0110-24 (Dec 2024)
  `rb_update_2024_GR86_HU_A_13.zip` — v13 for 2022-24 GR86, incl. full USB update
  procedure and the OTA applicability matrix (v10→12→13 chains, `T41/T47CMM…`).
  Subaru side: bulletin 15-297-22R (BRZ CP1 timeline, `F41/FG1CMM…` versions).
- Cross-family compatibility data point (gr86.org): a Subaru KWI-format update file was
  **detected** by the GR86 HU — the gate logic is shared across CP variants.

## 4. RankTec — state of public evidence (2026-12-17)

- Product: app-installer **key + plug-in OBD module** (~$200), site ranktec.net; claims
  wireless AA/CarPlay unlock, custom head-unit & cluster themes, track app.
- **gr86.org thread 21191** ("Mazda community rides the USB updater — can we do the same
  on the GR86?", started ~2026-12-13 by `lalelilolu`):
  - The OP is reverse-engineering the **same update system we are** and asked publicly
    for a `REPRO_MNG.csv` + folder tree from a US GR86 package — which we already have.
  - Asked whether anyone tried the RankTec key; **no owner in the thread reports actually
    flashing with it** — only RankTec's own claim ("he claims he has achieved the HU mod").
  - Another member (Dauntless Devices, diagnostics/customizations vendor) steered away
    from reflashing/rooting direction.
  - OP wants to open-source the method and invites collaboration via DM/repo.
- **Conclusion:** no owner report is documented on public forums (gr86.org, ft86club),
  and no flash methodology is disclosed anywhere public. However, per the project owner
  (Ian, 2026-12-17), **RankTec's own Discord does contain user reports claiming it works**.
  Those are vendor-channel testimonials: they confirm customers receive *something* that
  changes their unit, but not *how* (which gate is bypassed or what gets flashed), so the
  technical question of the update path remains open. The mechanism we have REed
  (USB REPRO_MNG.csv gate → version → HASHLISTEX) remains the only publicly documented path.
