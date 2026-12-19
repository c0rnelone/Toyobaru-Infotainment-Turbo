# Updater gates (soft_vup v13 RE), dump-pkg design, iAP2 verdict and wireless-AA port plan

> **Review correction.** The dated hook revisions described here have been superseded. See the [current partition-copy implementation](../../tools/firmware/dump-pkg/README.md) for copy status and recovery limitations.

**2026-12-16.** Status: RE/analysis **completed**; the dump-pkg is **designed but NOT executed**;
nothing flashed. Full Ghidra report and raw evidence live in unversioned working notes:
`~/fw-intake/gates-re/soft_vup_v13_gates.md`, `~/fw-intake/dump-pkg-v2/README_v2.md`,
`~/fw-intake/iap2-capabilities/informe-iap2-capacidades.md`, `~/fw-intake/wireless-port/VEREDICTO.md`.
Binary analyzed: `soft_vup` v13 (GR86), ELF x86_64; Ghidra 11.3.2 headless; codebase identical to CP1.5.

Convention: **[V]** verified in the disassembly/artifacts · **[I]** inference · **[GAP]** no evidence yet.

## 1. Package acceptance gates in soft_vup v13

### 1.1 ASSY match — wildcard, exact, no crash

`rpanz_fileope_read_mnginfo_file` @ `0x005078f0` reads `REPRO_MNG.csv` and compares each row's
first field against the HU assy (`Mvup_common_get_assy_no` @ `0x004c1a10` → TY_PARAM BCD,
9 decimal digits): **[V]** character-by-character loop (`0x00507e8c–0x00507fcc`) with a `*`
wildcard accepted **at any position**; `468700490*` (10 chars) matches a 9-char assy because
the CSV field only needs to be ≥ assy length and the first 9 chars match. Rows whose field is
shorter than the assy are skipped; a matched-but-longer field without wildcard is a format
error (-1). An unmatched assy is a **clean rejection** (`-3` → `"MNG.csv file assy id not exist"`
→ hard-trigger port 5, return FALSE) — no crash.

### 1.2 No family/model check

**[V]** There is **no comparison of family or model** against the package. `rpanz_fileope_check_media_directory`
(@ `0x00512430`) only checks that `ALLUPD-NAVI.pkg` exists inside the folder the *matched CSV row*
points to (`SOFTPKG/<X>/`); `<X>` is never compared against the assy's family. Package-name checks
(`rpanz_fileope_check_update_package_file` @ `0x00510e90`) are only `memcmp(name,"ALLUPD-NAVI",11)`
+ `.pkg` suffix. The only hardcoded region check is for the Gracenote package
(`rpanz_fileope_check_gracenote_package_file` @ `0x00508590`). **Consequence:** the single model
barrier for `ALLUPD-NAVI.pkg` is the assy→CSV-row match; a CSV row that points at any folder is
accepted once the assy matches.

### 1.3 Version gate — 13 chars, offsets 6..12, anti-rollback

**[V]** `rphvup_versionmanage_blk_var_judg` @ `0x0051ad20` (HVOS) / `rpalup_…` @ `0x00529760`
(LRFS/QRFS) call `Rpvcmn_compare_integrated_version` @ `0x00527c80`:

- Format: `rpvcmn_check_verformat` @ `0x00527090` — **exact length 13**, charset
  `[-0-9A-Z]` without `I`,`O`,`Q` and no lowercase. `TG7CMM130-680` conforms.
- Comparison: **only `strncmp(ver+6, ver2+6, 7)`** — the last 7 characters decide; the 6-char
  prefix is irrelevant (two versions with different prefixes but the same last 7 are "equal").
- `ver_after <= current` → `NO_UPDATE`: **anti-rollback is implicit**, a silent "nothing to do"
  rather than an error. Current version is read from the target block itself, not from PGVERCHK.
- `after_verup_ver` comes from the update-package software_info record, not from the CSV.

### 1.4 integ_check — single-group package REJECTED

**[V]** `mvup_data_access_verchk_result_integ_check` @ `0x004d2cb0` requires **consistency across
the groups the package actually ships**: if it ships HVOS+LRFS(+QRFS), all their `after_verup_ver`
must be equal (or `ZZZZ…` = force update); LDIFF/QDIFF must chain to the kernel version
(`mvup_data_access_diff_version_chain_check` @ `0x004ce1b0`).

**Correction to our earlier hypothesis:** a **mono-group package (e.g. NAVIHVOS alone) is
REJECTED** by this integrity check — the minimum accepted combination is **HVOS+LRFS** (QRFS
optional). This is why `dump-pkg-v2` builds a two-group package. Parsing itself
(`rpanz_fileope_read_updatepackage` @ `0x0050e570`) accepts N groups; the rejection happens at
verchk integrity, diag code 3, result 4.

### 1.5 .sign verification — derived per-list, not by name

**[V]** `mvup_info_manager_create_sign_verify_status` @ `0x004b2550` reads `PGVERCHK.DAT`
(header 0x118 B + 0x1960 B per package + 0x110 B per software record; raw little-endian, no CRC)
and for every software's `source_file_name` queues a 0x1A8 B record consumed by
`Rpdac_request_sign_verify` @ `0x00546300` → RSA (PEM pub key, 256-byte decrypt, PKCS#1 v1.5).
**Everything listed in PGVERCHK** (fed by `HASHLISTEX.DAT`, 0xa0 B records, ≤101 entries) is
signed-verified; there is **no hardcoded file list**. In particular `hmvup.sh` has **no string
reference in the binary at all** — it is verified only if its group's HASHLISTEX includes it;
there is no "CRC-kept" bypass mechanism.

## 2. dump-pkg — bounded-dump package design (NOT EXECUTED)

Goal: use the vendor's own USB update flow, unmodified except for `hmvup.sh`, to obtain a full
backup of the HU before any custom firmware — the pre-custom backup the CONTRIBUTING safety
rule asks for. Design in `~/fw-intake/dump-pkg-v2/README_v2.md` (builder `build_pkg_v2.py`,
validator `validate_pkg_v2.py`, QNX script `hmvup_v2.sh`, Pi 4 dual-LUN gadget
`pi_gadget_dual_lun.sh`).

- **Two-group package** (`NAVIHVOS` + `NAVILRFS`, both `TG7CMM132-980`) built by streaming the
  original v14 `ALLUPD-NAVI.pkg`: fixed header preserved verbatim (`rsa_key_idx @0x44 == 0`,
  i.e. no signature in the container), entries copied byte-for-byte except `hmvup.sh` (replaced
  by `hmvup_v2.sh`) and the per-group `HASHLISTEX.DAT` (CRC-32 recomputed).
- **`hmvup_v2.sh` as the active element**: probe-first (locates the media via `REPRO_MNG.csv`
  and the dump target via a sentinel on LUN1), dumps partition table + logs + every
  `/dev/hdaN < 4 GiB` to LUN1, then **always** launches the real `/usr/bin/hv_soft_vup`, so the
  update proceeds normally regardless of dump success.
- **Delivery**: 4 GiB FAT32 image (MBR + 1 partition; superfloppy fallback), or Pi 4 MSC
  dual-LUN (LUN0 = update read-only, LUN1 = dump target). Fits FAT32's 4 GiB file limit
  (Linux_rfs.img = 3,670,016,000 B; MD5 `94ce15d4e749f731b3999402db928ed0` [V]).
- **Time budget**: `DUMP_BUDGET_SECONDS=600` caps the dump so the updater is not held past a
  possible watchdog; adjustable after a first real run.
- **Status: NOT EXECUTED.** The package was written in a sandbox without access to the source
  ZIP or `python3`; build + validate + bank test are pending (open risks listed in README_v2 §5,
  including QNX device-node naming, `dd conv=notrunc` support, CRC polynomial, dual-LUN
  acceptance, and the general risk of replacing `hmvup.sh`).

## 3. iAP2 verdict — no app-install path

Full report: `~/fw-intake/iap2-capabilities/informe-iap2-capacidades.md` (static RE of
`iap2_service`, `iPodPlayerCore.out`, wrapper, wireless core, `libipod-*`, configs; CP1.5 +
BRZ v14).

- **[V] iAP2 does NOT install apps.** The only on-disk sink of the whole stack is
  `/tmp/ipp_%d.db` / `/tmp/ipp_amr_%d.db` (SQLite media libraries; prefix from
  `IPOD_IAP2_DATABASE_LOCATION_PREFIX` in the XML) plus RAM caches. The single "app" API is
  `iAP2RequestAppLaunch` — the *reverse* direction (ask the iPhone to launch its app).
- **[V] No write outside `/tmp`.** `/data/swupdate/` is referenced exclusively by the updater
  itself (`soft_vup`, `smm.exe`); no iAP2 binary touches it. No OBEX server; Gracenote mounts
  read-only. iAP2 is **not a detour around the USB updater**.
- Residual interesting surface: fuzzing/RE of the TLV parsers (`libipod-iap2-session.so`
  identification + EA sessions), marked [I] pending Ghidra confirmation of
  `iAP2ParseFileTransferMessage`.

### 3.1 US v14 (`TG1CMM160-980`) confirmation — second per-build data point

Independent static RE of the US v14 Linux rootfs (2026-12-17; file/import sweeps of
`iap2_service`, `ipod_ps`, `iPodPlayerCore.out`, all `libipod-iap2-*.so`, the factory
smoketest binaries, and the iAP2 config) **confirms the §3 verdict on a third build**:

- **[V] No write/exec sink.** Every file write reachable over iAP2 lands in `/tmp`
  (volatile tmpfs): media-library DBs (`IPOD_IAP2_DATABASE_LOCATION_PREFIX=/tmp/`),
  cover art `/tmp/ipod/coverart`, tag plist under `/tmp/ias/`; no pathname comes from
  the wire (file-transfer blobs are typed by transfer ID, destination chosen by the
  receiving app). Even Denso's own factory smoketest
  (`ipod-iap2_service_smoketest.out`) writes only `/tmp/CoverArt%d%s`.
- **[V] No exec primitives.** Across the iAP2 stack there are no imports of `system`,
  `popen`, `execve`, or `posix_spawn`; the only file-mutating import is `remove()`.
  The HMI's `CommandExecution.ane` → libc `system()` bridge exists but runs as the
  unprivileged `ivilinux` user and is callable only from shipped HMI ActionScript —
  a post-foothold primitive, not an iAP2-reachable entry vector.
- **[V] US EAP whitelist enumerated** (`etc/pfcfg/IPOD_PLAYER_CFG.xml`, 32 protocols,
  `IPOD_IAP2_ACC_CONFIG_EAP_SUPPORT=1`): `com.subaru-global.infotainment.gen2.cl-protocol`,
  `com.ford.sync.prot0`, `com.smartdevicelink.prot0`–`prot28` (29), and
  `jp.co.denso.NaviCon`. This differs from the EU `TG7CMM130-680` unit's set
  (NaviCon/aha per `../hardware/2026-12-13-iap2-interface-behaviour.md` §3) — a second
  per-build data point confirming that doc's observation that the accepted EAP set
  varies by build/market and the whitelist is strict per unit.

## 4. Wireless Android Auto port plan — CP1.5 → v14 (GR86)

Full feasibility report: `~/fw-intake/wireless-port/VEREDICTO.md` (ldd/units/configs diff between
the CP1.5 rootfs and the v14 GR86 rootfs).

**Verdict: feasible with medium-high risk; not drop-in.** Copy set (all from CP1.5): binaries
`androidauto_ps`, `iAP2WirelessCore.out`, `proc_wifi`, `aoap-device-detection`, telwifi
start/stop scripts and `kns_wifi_setup/teardown/recv.sh`; systemd units `aauto-bluetooth`,
`aautowifi-hostapd`, `aautowifi-dhcpd`, `telwifi`, `dhcpd-telwifi`, `iap2-wireless`;
configs `/etc/hostapd/aauto-{hostapd,dhcpd}.conf` and `/etc/pfcfg/aauto-demo.cfg`; CP-only libs
`libTelWifiServicesvcontainer`, `libaauto-tcp-transport`, `libaauto-btrfcomm-msghandler`,
`libaauto-audio-codec`, `libwpa_ctrl`, `libValetModesvcontainer`,
`libipod-iap2_usb_multi_host_mode_plugin`.

Key risks:

- **libipod/libaauto ABI**: 16 `libaauto*` + all `libipod*` have different MD5s between CP1.5
  and v14; mixing binary and libs is not guaranteed — copy the full CP1.5 set or verify ABI.
- **Bluetooth**: `aauto-bluetooth.service` runs `bluetoothd --compat` with `BusName org.bluez`,
  colliding with the car's own bluetoothd (`org.bluez` D-Bus ownership + BT audio coexistence).
- **HMI**: `VIEW_MODE_ANDROIDAUTO_CONNECTING` exists only in CP1.5; the v14 HMI has its own
  viewmode set (`VIEW_MODE_ANDROIDAUTO`/`VIEW_MODE_CARPLAY`) — the CONNECTING state must be
  ported/recreated in the GR86 HMI, not dropped in.
- **5 GHz / WiFi hardware: NOT VERIFIED** [GAP] — CP1.5 hostapd conf is `hw_mode=g`, channel 6;
  whether the GR86's WiFi chipset/driver supports AP mode at all (and 5 GHz) is untested, as is
  `wlan.ko` presence (`/home/root/wlan.ko` assumed).
- Also open: real load test of the CP1.5 `androidauto_ps` inside the v14 rootfs, registration of
  the vcontainer libs in v14's service_container, and AAW-vs-wireless-CarPlay coexistence on wlan0.

## 5. Addresses (soft_vup v13, for cross-reference)

| Function | Addr |
|---|---|
| `rpanz_fileope_read_mnginfo_file` | 0x005078f0 |
| `rpanz_fileope_check_media_directory` | 0x00512430 |
| `rpanz_fileope_read_updatepackage` | 0x0050e570 |
| `Rpvcmn_compare_integrated_version` | 0x00527c80 |
| `rpvcmn_check_verformat` | 0x00527090 |
| `rphvup_versionmanage_blk_var_judg` | 0x0051ad20 |
| `mvup_data_access_verchk_result_integ_check` | 0x004d2cb0 |
| `mvup_info_manager_create_sign_verify_status` | 0x004b2550 |
| `Rpdac_request_sign_verify` | 0x00546300 |

The complete table (25+ functions) and full decompilation notes are in the unversioned
`~/fw-intake/gates-re/soft_vup_v13_gates.md` (Ghidra project: `~/fw-intake/ghidra-proj/gr86.gpr`).
