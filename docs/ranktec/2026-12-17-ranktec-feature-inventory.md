# RankTec Feature Inventory (Vendor Kanban, GR86/BRZ HU)

**Unit family:** GR86/BRZ · HU Denso CP1 · overseas (EU) target
**Date:** 2026-12-17 · vendor kanban snapshot 2026-12-11; no kanban changes since 2026-12-07 13:35 UTC+8
**Sources:** RankTec store/kanban page snapshots (`ranktec-re/page_store_development.html`, `page_dev_2.html`, `page_dev_3.html`), product guide (`ranktec-re/guide.html`) — local snapshots of the vendor site, not versioned.
**Method:** reading vendor-declared status only; no vendor code or binaries.
**Convention:** **[V]** verified against vendor material · **[I]** inference · **[GAP]** no evidence.
**Vendor status literals:** 已发布 = RELEASED · 测试中 = TESTING · 开发中 = IN DEVELOPMENT.

## HU feature families (what matters for replication)

### F1. Wireless CarPlay / CarLife / AA (无线扩展 "Wireless Extension")
- RELEASED (China) 0.4.2: wireless CarPlay + CarLife, multiple paired phones with in-trip switching, stable reconnection (cold start / short stops / network change), cable+wireless coexistence (fix: interference when plugging the charge cable), steering-wheel volume control in wireless mode (fix), HU auto-restart during app update.
  - RTI-000006, 000008, 000015, 000021, 000040, 000046, 000047 (user bug report), 000056.
- TESTING (overseas — our case): RTI-000017 wireless CarPlay overseas multi-region GR86/BRZ (core adaptation done, final integration test); RTI-000020 wireless Android Auto overseas + navigation map synced to the OEM main cluster.
- RTI-000060 (TESTING): multi-language store (zh-Hans/zh-Hant/EN) — infrastructure, not HU.

### F2. OEM cluster enhancement (原厂仪表增强 "Cluster Enhancement") — main TFT cluster
- 0.5.0 RELEASED: 6 new layouts (ring driving, race matrix, Assetto Corsa-style, manual shift, telemetry curves, race capsule); Max = 13 sets; card UI for switching. RTI-000030.
- 0.6.1 RELEASED: auto-restore of the cluster enhancement at every vehicle start (switch). RTI-000044.
- 0.9.0 RELEASED: CarPlay navigation map on the left side of the OEM main cluster (with wireless CarPlay) + song/nav info; custom boot animation (upload/trim from phone or web, max 6 groups, plays on the main cluster at boot); Pro tier opened; temperature/G-force optimization. RTI-000037, 000049, 000051.
- Background display: the cluster enhancement keeps drawing after leaving the settings page. RTI-000034.
- TESTING: RTI-000045 web gauge designer (mobile/PC): components + backgrounds, one click syncs to the OEM main cluster and the CID.
- IN DEVELOPMENT: RTI-000036 anime/2D cluster theme with dynamic effects.
- RTI-000018 RELEASED: OEM cluster layout optimization.

### F3. CID center meter (中控仪表) — center screen
- 0.14.13 RELEASED: smoother RPM bar refresh. RTI-000003.
- 0.16.2 RELEASED: TPMS (4-tire pressure) in the built-in dials + alarm thresholds and sounds (overspeed, oil temperature, water temperature). RTI-000052.
- IN DEVELOPMENT: RTI-000057 TPMS adaptation for some China models.

### F4. Track app
- 0.4.0-rc.4 RELEASED: optimized rear-camera video (image, info, reverse-gear switching). RTI-000004.
- 0.5.0 RELEASED: RaceChrono integration over Bluetooth — driving data and speed on the HU; switching with wireless CarPlay. RTI-000023.
- 0.5.1 RELEASED: BT stability + coexistence with wireless projection. RTI-000050.
- TESTING: RTI-000059 connection / rear-view / boot stability.

### F5. Custom HU system theme (自定义车机系统主题) — runtime theming
- RELEASED 2026.12 (RTI-000054, Max): upload from web home+settings wallpapers (static image AND animated GIF), top-bar color, function icons; up to 6 themes switchable from the radio; one-click sync. → the HU background changes **in runtime** without flashing `.atf` (via their 车机环境 runtime).

### F6. OEM desktop shortcuts (RTI-000053, RELEASED 2026.12)
- Add shortcuts of installed RankTec apps on the HU OEM home page (requires the latest 车机环境 runtime).

### F7. Vehicle settings app (原厂设置增强 App — RTI-000035, IN DEVELOPMENT)
- Vehicle function settings on the OEM CID: active sound, door locks, windows, TPMS — requires their RankTec OBD module (external hardware).

### F8. RankTec OBD module companion (RTI-000058, IN DEVELOPMENT)
- Hidden vehicle settings via OBD + richer real-time data (external hardware, shipping soon).

### F9. Runtime/boot performance (RTI-000048, RELEASED 2026.11)
- Faster HU boot after installing apps; faster update and custom-content sync (their runtime).

## Infrastructure (not HU features; mechanism context)
- Ranktec Store / Key: activation (iPod ritual), device bind, factory-firmware upload for model adaptation (“system binaries/configs only”, via their cloud), one-click diagnosis, install progress, download resume, orchestrated auto-reboot (“Let Head Unit Sleep”: ACC off + driver door + 3-min countdown), post-setup Install Channel (one-tap, no menu), Pro/Max tiering, recovery/reinstall. RTI-000001/02/05/07/11/22/25/26/27/28/29/31/32/33/38/39/41/42/43/55/60.

## Declared mechanism (vendor guide + store text) — relevant to ALL families
- Key = USB gadget emulating an iPod/iPhone (activation) + WiFi client (2.4 GHz, fixed password `1234567890` documented in the public guide) + RankTec cloud; UI = mobile browser. [V]
- Apps install **persistently** on the HU; own 车机环境 runtime is updatable; “run natively on your factory head unit”; vendor: “install custom applications onto the Linux-based head unit”. [V]
- Payload downloads over Wi-Fi to the Key (not over USB); the Key = cloud→Key→radio downloader/proxy. [V]
- First install mirrors the official updater machinery (~10-30 min, reboots, iPod ritual); later installs go through the “Install Channel” (open: resident mounted-mass-storage reader vs iAP2/EAP agent — see `docs/ranktec/2026-12-17-ranktec-runtime-theming-install-channel.md`). [V+I]
- DLT experiment (Dec 15): in our corpora only `RPRO8ARPC` (updater) touches `/media/usb` → first install almost surely rides the updater path; the later channel is the open question. [V experiment, I conclusion]
- Cluster: dedicated HU↔cluster cable (vendor detail, “originally included for other Subaru models”). [V vendor statement]
