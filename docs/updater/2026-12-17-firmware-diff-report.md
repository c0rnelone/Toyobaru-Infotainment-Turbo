# Firmware diff report — GR86 HU A v11–v14 ladder + cross-platform deltas (BRZ F41, CP1.5)

**Date:** 2026-12-17 · **Status:** offline analysis completed; nothing flashed, nothing installed.
**Scope:** file / library / config-level differences between the firmwares we hold, as input to (a) the custom-package pipeline and (b) the wireless-Android-Auto port.
**Method:** static inspection — official update-ZIP manifests and package metadata, plus directory/tree diffs of the mounted Linux rootfs trees. No device was touched.
**Evidence marks:** **[V]** verified directly this session · **[I]** inference · **[GAP]** no evidence yet.
**Companions:** `docs/catalog/2026-12-16-gr86-hu-a11-a14-catalog.md`, `docs/updater/2026-12-16-gr86-official-zips-analysis.md`, `docs/wireless-aa/2026-12-16-wireless-aa-port-plan.md`.

## 0. Firmwares held

- **GR86 HU A official ZIPs v11, v12, v13, v14** (`rb_update_<year>_GR86_HU_A_<n>`), extracted and manifest-parsed.
- **BRZ F41 Linux rootfs** — same CMM codebase, F-prefix platform.
- **CP1.5 Gen4.5 Linux rootfs** — Subaru Outback variant; it already carries the wireless-AA stack the GR86 lacks.

Rootfs-comparison surface: `usr/bin`, `usr/lib64`, `usr/sbin`, `etc`, `usr/etc`.

## 1. GR86 HU A version ladder v11 → v14  [V]

| Ver | ZIP | ZIP size (B) | Top-level folder | MSOC payloads shipped | `ALLUPD-NAVI.pkg` (B) | `REPRO_MNG.csv` |
|-----|-----|--------------|------------------|------------------------|------------------------|------------------|
| v11 | `rb_update_2022_GR86_HU_A_11.zip` | 2,140,478,396 | `Version11(RC2208)_Tx1CMM13x-x8x/` | T41CMM, TG1CMM | 4,339,212,418 | 4,564 B |
| v12 | `rb_update_2023_GR86_HU_A_12.zip` | 2,177,883,231 | `rb_update_2023_GR86_HU_A_12/` | T41CMM, TG1CMM | 4,339,212,418 | 5,173 B |
| v13 | `rb_update_2024_GR86_HU_A_13.zip` | 2,141,225,070 | `Version13(RC2304)_Tx1CMM15x-x8x/` | T41CMM, TG1CMM | 4,339,236,930 | 5,038 B |
| v14 | `rb_update_2025_GR86_HU_A_14.zip` | 3,252,581,307 | *(none — entries at root)* | T41CMM, TG1CMM, **TJ1CMM** | 4,339,236,930 | 5,253 B |

ZIP SHA-256 (integrity of the official downloads):

```
v11  41704ecb6c53a9db4c62d051a3dd930b063dd9a6af1229d4d4948c3ebda568c6
v12  7cfd16d7af7e872416cc31323b55056126153929c317337ff64acf2b0d34fe5a
v13  c7ad97c5cad33b7dffd84ad0d7607a1fa1eddcfd8077665b87148323d5738f15
v14  bc4ddee1bff7a37d3a8d1c6ce2fb754bb2eea20ad7e15ffc59f5bcf32a3058aa
```

### 1.1 Frozen vs growing surfaces

- **Audio domain is frozen v11→v14** [V]: `AUDIO/02/HASHLIST.DAT` (32 B, md5 `9c9a5f8d…`) and `AUDIO/02/LOADING_ADP.KWI` (186,404 B, md5 `302093b1…`) are byte-identical in all four ZIPs. The audio/DSP side-load surface does not move across these updates.
- **MSOC package grows once** [V]: `ALLUPD-NAVI.pkg` is 4,339,212,418 B in v11/v12 and 4,339,236,930 B in v13/v14 (**+24,512 B** at v13); identical per model folder within a version.
- **v14 adds a third model payload** [V]: `MSOC/TJ1CMM` appears only in v14 (MY2025 model family), alongside T41CMM and TG1CMM.
- **`REPRO_MNG.csv` is a universal manifest that drifts** [V]: 4,564 → 5,253 B (data rows ≈ 100 → 115). It declares **27 model families in v11–v13 and 30 in v14** — v14 adds `FJ1CMM`, `FJ2CMM`, `TJ1CMM`; older `F17G*` / `FC7B*` rows are pruned along the way. Each ZIP only *ships* the MSOC payloads for the models relevant to that release (table above), not all 27–30 declared families.
- **GR86 EU platform is stable in the manifest** [V]: the `TG7CMM` platform code is referenced in `REPRO_MNG.csv` in all four versions with audio domain `02`. The EU GR86 unit maps via its platform assembly number (wildcard-gated; see the cross-flash analysis) to `TG7CMM`, AUDIO=`02`. There is **no `MSOC/TG7CMM` folder** in any ZIP — the EU GR86 payload travels under the shipped T41CMM / TG1CMM folders. [I]

### 1.2 v13 → v14 increment (binary level)

On top of the package/manifest changes above, the v13→v14 increment also rebuilt the updater binary and the Linux rootfs image (identical byte size, different content hash). [I — observed in intake extractions; provenance to be confirmed by mounting the official v13/v14 `NAVILRFS` / `NAVIHVOS` groups and diffing.] **[GAP]** byte-level v13↔v14 rootfs diff not yet run.

## 2. GR86 ↔ BRZ F41 — shared platform  [V]

Tree diff over `usr/bin`, `usr/lib64`, `usr/sbin`, `etc`, `usr/etc`:

| | GR86 v14 | BRZ F41 |
|---|----------|---------|
| files in the 5 trees | 12,767 | 12,753 |
| only in GR86 | **14** | — |
| only in BRZ | — | **0** |

- All 14 GR86-only files are HMI design resources under `usr/etc/hmi_contents/resource/design/VIEW_MODE_ENGINEERING_DIAG/` (a Service/Diag screen: `.atf` + `.xml` pairs). BRZ F41 has **nothing** that GR86 lacks in these trees.
- **Conclusion [V]:** GR86 and BRZ F41 are the **same firmware platform** (T-/F-prefix families over the same CMM codebase). The only delta in these trees is GR86 shipping an extra Engineering/Service-Diag HMI view. [I]
- Relevance: a BRZ-side artifact (or a future BRZ community ZIP) is a close oracle for GR86; brand-specific differences are confined to HMI resources, not binaries/libs/config.

## 3. GR86 ↔ CP1.5 — isolating the wireless-Android-Auto delta  [V]

Tree diff over the same 5 trees: GR86 v14 = 12,767 files, CP1.5 = 18,633; **only-GR86 = 2,119**, **only-CP15 = 7,985**. CP1.5 is a much larger build and is the source that already carries wireless AA; GR86 is the USB-only variant of the same base.

Wireless-AA stack, file by file (size in bytes):

| File | CP1.5 | GR86 | Status |
|------|-------|------|--------|
| `usr/bin/proc_wifi` | 1,927,080 | — | port |
| `usr/bin/start_telwifi_service.sh` | 154 | — | port |
| `usr/bin/stop_telwifi_service.sh` | 63 | — | port |
| `usr/bin/kns_wifi_setup.sh` | 1,399 | — | port |
| `usr/bin/kns_wifi_teardown.sh` | 1,419 | — | port |
| `usr/bin/kns_wifi_recv.sh` | 2,004 | — | port |
| `usr/bin/run_dhcpd_no.sh` | 663 | — | port |
| `usr/lib64/libTelWifiServicesvcontainer.so` | 2,137,544 | — | port |
| `usr/lib64/libaauto-tcp-transport.so` | 20,048 | — | port |
| `usr/lib64/libaauto-btrfcomm-msghandler.so` | 45,440 | — | port |
| `usr/lib64/libaauto-audio-codec.so` | 44,112 | — | port |
| `usr/lib64/libaauto-uspi-video.so` | 65,800 | — | port |
| `usr/lib64/libaautotest-bluetooth.so` | 20,080 | — | port |
| `usr/lib64/libaautotest-wifi-projection.so` | 23,840 | — | port |
| `etc/hostapd/aauto-hostapd.conf` | 1,396 | — | port |
| `etc/hostapd/aauto-dhcpd.conf` | 542 | — | port |
| `usr/etc/component_manifests/telwifi.xml` | 879 | — | port |
| `usr/etc/telwifi/dhcpd-telwifi.conf` | 571 | — | port |
| `usr/lib64/libaauto-receiver.so` | 2,119,664 | 1,903,592 | **update** (GR86 older) |
| `usr/bin/androidauto_ps` | 6,459,000 | 3,603,608 | **update** (GR86 older) |

- 18 files are **CP1.5-only** (wireless transport / telwifi AP / hostapd / configs) → port candidates.
- 2 files exist in **both** but the GR86 copy is older/smaller (`libaauto-receiver.so`, `androidauto_ps`) → replace, don't just add.
- **Do not remove GR86's own Wi-Fi handling** (`csr_wifi_application`, `wifi_trim`, `kns_ant_wifi*`, `kns_wifi*.sh`, trim get/set scripts): GR86 uses a CSR Wi-Fi chip with its own trim/antenna scripts; the port adds the AA wireless path *alongside*, it does not replace GR86 Wi-Fi. See the port plan for the full keep-list. [V/I]
- This section is the input to `docs/wireless-aa/2026-12-16-wireless-aa-port-plan.md` (assemble the final port list + bench plan).

## 4. Implications for the mod

- **Custom package base = official v14.** The ladder shows v14 is the newest and adds the TJ1CMM payload; building the custom pkg on the v14 base keeps manifest/model coverage current. [I]
- **The audio side-load surface is inert across v11–v14** (frozen AUDIO/02), so an audio-domain experiment is version-independent. [I]
- **Wireless AA is a port, not a rewrite:** the transport stack is absent on GR86 and present on CP1.5; the delta is bounded (18 add + 2 update files in the scanned trees) plus the QNX-side and config pieces tracked in the port plan. [V]
- **GR86/BRZ interchangeability** broadens the oracle pool for close-platform artifacts. [I]

## 5. Gaps / next

- **[GAP]** byte-level v13↔v14 rootfs diff (confirm what the +24,512 B / TJ1CMM increment actually changes inside `NAVILRFS`).
- **[GAP]** GR86 ↔ Gen6 comparison (Gen6 corpus was pruned; would need re-download).
- **[GAP]** QNX-side (`QNX_rfs.img`) diff GR86 vs CP1.5 — the wireless-AA port also touches QNX services; this report covers the Linux trees only.
- **[GAP]** cluster / MID-raw differences GR86 vs CP1.5 (called out in the plan; not yet diffed).
- Confirm provenance of the v13/v14 intake binary extractions (§1.2).