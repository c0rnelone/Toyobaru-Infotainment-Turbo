# Wireless AA port — verification & discovery addendum

**Date:** 2026-12-17 · **Status:** offline static verification on mounted rootfs; nothing flashed, nothing installed.
**Extends / corrects:** `docs/wireless-aa/2026-12-16-wireless-aa-port-plan.md` (the "plan"). Companion to the firmware-diff report (`docs/updater/2026-12-17-firmware-diff-report.md`, branch `hermes/firmware-diff-report`).
**Sources:** GR86 v14 Linux rootfs (official v14 zip) vs CP1.5 Gen4.5 corpus rootfs, mounted read-only.
**Evidence marks:** **[V]** verified directly this session · **[I]** inference · **[GAP]** no evidence yet.

## 1. Corrections to the 2026-12-16 plan

- **Row 15 (`libexfm.so`, "✗ missing") is wrong [V].** GR86 ships `/lib64/libexfm.so` (182,008 B, SONAME `libexfm.so`); CP1.5's copy is 187,192 B (different build, same SONAME). It is **not** a port-add. Whether GR86's older build satisfies `proc_wifi` at runtime is a bench question (`ldd`/load test), not a copy task.
- **The missing-library set is exactly 5** (not 6): see §3.1.
- **Step 5 says "dnsmasq serves IPs" [I — correct this].** The actual CP1.5 units run **ISC `dhcpd`** (`/usr/sbin/dhcpd`, present on both rootfs): `aautowifi-dhcpd.service` (config `/etc/hostapd/aauto-dhcpd.conf`, interface IP `192.168.0.1/24` set in `ExecStartPre`) and `dhcpd-telwifi.service` (config `/usr/etc/telwifi/dhcpd-telwifi.conf`, leases `/tmp/telwifi/`). `dnsmasq` exists on both but is not what these units call.
- **`run_dhcpd_no.sh` + `udhcpd_aa.conf` / `udhcpd_cp.conf` are a dead path [V].** They reference `/usr/sbin/udhcpd`, which is **absent from both rootfs**. Skip them (or carry as optional legacy); they are not part of the working DHCP flow.

## 2. Launch wiring — pre-wired on GR86, confirmed [V]

The GR86 base already expects the `telwifi` component even though it does not ship it:

- `usr/etc/prcm/component_launcher_static_startup_{accon,kenpro,canwakeup}.xml` each contain a full `<component>` block for `telwifi` (×2 per file): `groupOperation=eComponentGroupDefault`, `subState=None`, `startupPhase=StartupPhase2nd`, `priority=100`, `requestPowerEvents=271`.
- `usr/etc/prcm/reset_exclusion.list` already lists `/usr/bin/start_telwifi_service.sh` and `/usr/bin/proc_wifi`.

What is **missing** to complete the registration:

- `usr/etc/component_manifests/telwifi.xml` (IAS component manifest: `componentName=telwifi`, `belongsToComponentGroup=telwifi_group`, timeout/restart actions) — CP1.5-only. [V]
- The `telwifi` entry in `usr/etc/component_manifests/Manifests.bin`: GR86's `Manifests.bin` (353,784 B) has **0** `telwifi`/`aauto` strings; CP1.5's (404,324 B) has `telwifi` + `telwifi_group`. [V] `Manifests.bin` is a **binary** aggregate — it must be regenerated/rebuilt from the manifests, not copied. **[GAP]** how it is generated (build-time tool) — needed before the component can actually start.
- **[GAP]** Interaction between the PRCM component launcher (which knows `telwifi`) and the `telwifi.service` systemd unit (which also exists on CP1.5). Two launch mechanisms are visible; which one actually starts `proc_wifi`, and whether PRCM triggers the unit or the binary directly, is unverified.

## 3. Consolidated port list

### 3.1 Libraries — 5 missing on GR86 [V]

| CP1.5 file (`usr/lib64/`) | Size (B) | Needed by | GR86 |
|---|---|---|---|
| `libTelWifiServicesvcontainer.so` | 2,137,544 | `proc_wifi`, `androidauto_ps` | ✗ |
| `libaauto-tcp-transport.so` | 20,048 | `androidauto_ps` (wireless transport) | ✗ |
| `libaauto-btrfcomm-msghandler.so` | 45,440 | `androidauto_ps` (BT pairing) | ✗ |
| `libValetModesvcontainer.so` | 683,824 | `proc_wifi` | ✗ |
| `libwpa_ctrl.so` | 44,264 | `proc_wifi` | ✗ |

Everything else in the stack's dependency closure is already on GR86 (**79 libraries**, including the whole wired-AA core: `libaauto-common`, `libaauto-receiver`, `libaauto-aoap-transport`, `libaauto-gstreamer`, `libaauto-alsa`, `libaauto-ail`, `libaauto-sdc`, `libaauto-fs-auth`, `libaauto-developers-auth`, `libaauto-wl-touch`, `libaoap`, all `*Servicesvcontainer` the AA app links, Poco, protobuf, gstreamer, wayland). `libexfm.so` is present (see §1). [V]

### 3.2 Update in place (exist on GR86, older) [V]

| File | CP1.5 | GR86 |
|---|---|---|
| `usr/bin/androidauto_ps` | 6,459,000 B | 3,603,608 B (USB-only; wireless control classes absent) |
| `usr/lib64/libaauto-receiver.so` | 2,119,664 B | 1,903,592 B |

Plan rows 6 (`libfeature-discovery.so`, `libdevice-detector.so`): both **exist** on GR86 and CP1.5 (`usr/lib64`); the plan marks GR86's as old → update. Sizes not re-compared this session. [V existence / plan's update claim]

### 3.3 Binaries & scripts to add [V]

- `usr/bin/proc_wifi` (1,927,080 B) — TelWifi daemon.
- `usr/bin/start_telwifi_service.sh` (154 B), `usr/bin/stop_telwifi_service.sh` (63 B) — launcher/stop for `proc_wifi` (start also prepares `/data/telwifi` + `/tmp/telwifi`, chowned `ivilinux`).
- `usr/bin/kns_wifi_setup.sh` (1,399 B), `usr/bin/kns_wifi_teardown.sh` (1,419 B), `usr/bin/kns_wifi_recv.sh` (2,004 B).
- ~~`usr/bin/run_dhcpd_no.sh`~~ — dead path (§1).
- Optional (test/demo): `opt/platform/prepare-aauto-wifi.sh`, `opt/platform/aaauto-wifi-demo.sh`, `opt/platform/aaauto-wifi-smoketest.sh`; `bin/carplay-hostapd-config` (relevance **[GAP]**).
- ~~`usr/local/bin/{hostapd,hostapd_cli,wpa_supplicant,wpa_cli,wpa_passphrase}`~~ — CP1.5 carries duplicate copies there; **GR86 already has equivalents** in `/usr/sbin` + `/usr/bin` → **skip, reuse GR86's**. [V]

### 3.4 systemd units to add (5) — **not in the original plan** [V]

All five are CP1.5-only (`lib/systemd/system/`); GR86 has none of them.

| Unit | Runs | GR86 readiness |
|---|---|---|
| `telwifi.service` | `start_telwifi_service.sh` (→ `proc_wifi`), `User=ivilinux`, caps `NET_ADMIN`/`SYS_ADMIN`/… | `After/Wants`: `sinf.service` ✔, `usr_systemctld.service` ✔, **`cfg80211_load.service` ✗, `wlan_load.service` ✗** → GR86 brings Wi-Fi up with `wifi-setup.service` instead (`kmodule_loader`, renames `mlan0`→`wlan0`). **Adapt the dependencies** (point at `wifi-setup.service`) or port the two load units. |
| `aautowifi-hostapd.service` | `/usr/sbin/hostapd /etc/hostapd/aauto-hostapd.conf` | binary ✔; config ✗ (port §3.5). |
| `aautowifi-dhcpd.service` | `/usr/sbin/dhcpd -cf /etc/hostapd/aauto-dhcpd.conf`, `wlan0` → `192.168.0.1/24` | binary ✔; config ✗. **`Conflicts=dhcpd.service cplay-dhcpd.service`** — both exist on GR86 → coordination needed so AA and CarPlay wireless DHCP don't fight. [I] |
| `dhcpd-telwifi.service` | `/usr/sbin/dhcpd -cf /usr/etc/telwifi/dhcpd-telwifi.conf`, leases `/tmp/telwifi/` | binary ✔; config ✗. |
| `aauto-bluetooth.service` | `/usr/libexec/bluetooth/bluetoothd --compat` (dbus `org.bluez`) | `bluetoothd` binary ✔ on GR86 (913,872 B) + `bluetooth.target` ✔; **but no GR86 systemd unit references `bluetoothd`** [V grep] → GR86 starts BT some other way. Check before adding, to avoid a double-start conflict. **[GAP]** |

### 3.5 Configs to add [V]

- `etc/hostapd/aauto-hostapd.conf` (1,396 B), `etc/hostapd/aauto-dhcpd.conf` (542 B). GR86's `etc/hostapd/` holds only `cplay-*`, `dhcpd-hostapd.conf`, `hostapd-example.conf`.
- `usr/etc/telwifi/` — **whole directory missing on GR86**: `dhcpd-telwifi.conf` (571 B), `hostapd-2_4g.conf` (278 B), `hostapd-2_4g-auto.conf` (294 B), `hostapd-5g.conf` (309 B), `hostapd-5g-W52.conf` (330 B), `hostapd-5g-W58.conf` (338 B), `hostapd-5g-W52_W58.conf` (350 B), `hostapd-5g-W58_NO165.conf` (334 B), `udhcpd_aa.conf`/`udhcpd_cp.conf` (legacy, §1).
- `usr/etc/component_manifests/telwifi.xml` (879 B) + `Manifests.bin` registration (§2).
- `usr/etc/platform/poweroff/telwifi.sh` (123 B) — `systemctl kill telwifi`.

### 3.6 HMI (phase 2) [GAP]

CP1.5's `VIEW_MODE_WIFI_SETTING.swf`, `VIEW_MODE_STATUS_BAR.swf`, `VIEW_MODE_SOFTWARE_UPDATE.swf` reference `telwifi`/`proc_wifi`; GR86 has its own `VIEW_MODE_WIFI_SETTING` view (CSR Wi-Fi) plus 3 `allWords` Wi-Fi-notification XMLs that CP1.5 lacks, while CP1.5 has 33 Wi-Fi `allWords` XMLs GR86 lacks. The wireless-AA hotspot UI likely needs SWF/word-list work — not analyzed this session.

## 4. What GR86 already provides (reuse — do NOT port) [V]

- **Binaries:** `hostapd`, `hostapd_cli`, `dhcpd`, `wpa_supplicant`, `wpa_cli` (`/usr/sbin`), `wpa_passphrase`, `dnsmasq` (`/usr/bin`), `bluetoothd` (`/usr/libexec/bluetooth/`).
- **Units/deps:** `sinf.service`, `usr_systemctld.service`, `bluetooth.target`, `wifi-setup.service` (GR86's Wi-Fi bring-up).
- **CarPlay-wireless infrastructure:** `cplay-hostapd.service` + `cplay-dhcpd.service` + `/etc/hostapd/cplay-*.conf`. The units exist but are **not enabled** in `multi-user.target.wants` [V] → activation is on-demand (CarPlay flow) [I]. **Implication: GR86's Wi-Fi chip already runs a hostapd AP for CarPlay**, which lowers the plan's biggest physical risk ("CSR cannot do AP mode") — the AA SSID/passphrase flow still needs bench confirmation. [I]

## 5. Keep-list — GR86-specific, do NOT remove [V]

`usr/bin/csr_wifi_application`, `usr/bin/wifi_trim`, `usr/bin/get_wifi_trim.sh`, `usr/bin/set_wifi_trim.sh`, `usr/bin/kns_ant_wifi`, `usr/bin/kns_ant_wifi.sh`, `usr/bin/kns_wifi.sh`, `usr/bin/kns_wifi1.sh`, `usr/bin/kns_wifi2.sh`, + the 3 GR86-only Wi-Fi-notification `allWords` XMLs. The port adds the AA wireless path **alongside** GR86's CSR Wi-Fi handling.

## 6. Risks (updated)

- **Receiver ABI (plan row 5):** CP1.5 is a different build; `libaauto-receiver.so`/`androidauto_ps` may drag other CP1.5 libs. Verify `NEEDED`/load on the bench first. (Dependency closure in §3.1 covers the *current* NEEDED sets; a version mismatch can still break at runtime.)
- **Wi-Fi chip AP mode — RE-FLAGGED (2026-12-18):** earlier marked "lowered risk" (§4 — CarPlay already uses hostapd AP on GR86). Concurrent offline RE of the US v14 image (collaborator PR #55) reports the opposite with binary evidence: hostapd/nl80211 **cannot bind `unifi_sdio`** (zero cfg80211 strings, `CONFIG_MWIFIEX` unset) and CSR SoftAP on this radio only comes up via kenpro scripts that **kill Bluetooth** — plus the CarPlay-WiFi AP never starts on stock. If that holds on the bench, the CP1.5 hostapd-config path is **not viable as-is**, and the AA-wireless AP bring-up must ride the kenpro/CSR path, which conflicts with the Bluetooth pairing the AA flow itself needs. The bench test is now **decisive**, not confirmatory. [I — pending #55 review + bench]
- **`Manifests.bin` regeneration:** binary aggregate, generation mechanism unknown. **[GAP]** — blocking for component start.
- **BT double-start:** `aauto-bluetooth.service` vs GR86's current bluetoothd launch. **[GAP]**
- **DHCP subnet/coexistence:** units set `192.168.0.1/24` while the RE'd AA flow uses the `192.168.60.x` subnet; `Conflicts=` with CarPlay's dhcpd. Port as-is, resolve on the bench. [I]
- **PRCM-vs-systemd launch path for `telwifi`:** **[GAP]** (§2).
- **QNX side:** `usr/lib/libAndroidAutoServicesvcontainer.so` (`WifiReconnectingStatusProperty`) not touched this session; still **[GAP]**.

## 7. Next

1. **Bench (needs the unit):** **CSR AP-mode bring-up is now the decisive experiment** (see §6 re-flag) — CSR AP-mode test, `ldd`/load test of the 5 ported libs + updated receiver, observe whether PRCM or systemd starts `proc_wifi`, DLT trace of `TelWifiService` init.
2. **VM (autonomous):** smoke-test the systemd unit dependency adaptation + investigate how `Manifests.bin` is built (search the rootfs/QNX side for a manifest-compiler).
3. **QNX-side RE:** the `libAndroidAutoServicesvcontainer` wireless property.
4. Nothing gets flashed without the verified backup dump of that unit (safety precondition, unchanged).