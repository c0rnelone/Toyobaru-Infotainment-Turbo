# Port plan — Wireless Android Auto (CP1.5 → GR86)

> **Review correction.** The CP1.5 units select ISC dhcpd. GR86 AP capability and coexistence remain hardware evidence gaps. [Current wireless findings](README.md)

**Date:** 2026-12-16 · **Base:** findings from `docs/wireless-aa/2026-12-16-wireless-aa-cp15-subaru.md` (the wireless stack exists in the Subaru CP1.5 package; the GR86 is a USB-only variant of the **same firmware base**: its PRCM configs already reference `telwifi`).
**Objective:** enable wireless Android Auto on the GR86 HU by porting the missing pieces. **Nothing flashed yet** — this is the plan.

## Files to port (CP1.5 → GR86)

**Linux side (rootfs):**

| # | CP1.5 file | Role | On GR86 |
|---|---|---|---|
| 1 | `/usr/bin/proc_wifi` | TelWifi service daemon (AP/scan/WPS PBC) | ✗ missing |
| 2 | `/usr/bin/start_telwifi_service.sh` + `stop_telwifi_service.sh` | daemon launcher | ✗ missing |
| 3 | `/usr/lib64/libTelWifiServicesvcontainer.so` | TelWifi service (svcontainer, system-lib deps only) | ✗ missing |
| 4 | `/usr/lib64/libaauto-tcp-transport.so` | AA transport over TCP (`adit::aauto::TcpTransport`) | ✗ missing |
| 5 | `/usr/lib64/libaauto-receiver.so` | AA receiver (CP1.5: +216 KB, `CarConnectedDevices` + TCP selection) | ✔ old → update |
| 6 | `/usr/lib64/libfeature-discovery.so` + `libdevice-detector.so` | phone/feature detection | ✔ old → update |
| 7 | `/usr/etc/telwifi/dhcpd-telwifi.conf` | DHCP for the CP (192.168.50.x)/AA (192.168.60.x) subnets | ✗ missing |
| 8 | `/usr/etc/component_manifests/telwifi.xml` | IAS manifest of the component | ✗ missing |
| 9 | `/usr/etc/platform/poweroff/telwifi.sh` | component shutdown | ✗ missing |
| 10 | `/etc/hostapd/aauto-hostapd.conf` | `AAUTO-WiFi` AP (WPA2 `aauto1234`) | ✗ missing (cplay-* already present) |
| 13 | `/usr/lib64/libValetModesvcontainer.so` | valet mode (NEEDED of `proc_wifi`) | ✗ missing |
| 14 | `/usr/lib64/libwpa_ctrl.so` | wpa_supplicant control (NEEDED of `proc_wifi`) | ✗ missing |
| 15 | `/usr/lib64/libexfm.so` | EXFM power state (NEEDED of `proc_wifi`) | ✗ missing |
| 16 | `/usr/bin/androidauto_ps` | **AA app** — the orchestrator: links BOTH transports (aoap+tcp) and carries `CAndroidautoWirelessControl`/`CAndroidautoUsbControl` | ✔ USB-only (wireless branch missing) → **update** |
| 17 | `/usr/lib64/libaauto-btrfcomm-msghandler.so` | BT RFCOMM handler for wireless pairing (absent on GR86) | ✗ missing |

**QNX side (basefs):**

| 11 | `usr/lib/libAndroidAutoServicesvcontainer.so` | QNX AA service — add `WifiReconnectingStatusProperty` | ✔ without wireless → patch/port |
| 12 | PRCM configs `component_launcher_static_startup_*.xml` | launch `telwifi` at startup | ✔ **already on GR86** — the launcher already expects it |

## Steps

1. **Prepare bench + original backup dump** (CONTRIBUTING §7). Nothing gets flashed without this.
2. **Copy files 1–10** to the test rootfs (corresponding partition; package with the repo's `tools/firmware/dump-pkg*`).
3. **Verify startup:** the PRCM launcher must bring up `telwifi` (already wired in the GR86 configs → no startup changes needed). Check in `ps` that `proc_wifi` runs and in DLT that `TelWifiService` initializes.
4. **Verify AP:** `hostapd` brings up `AAUTO-WiFi` (GR86's **CSR/unifi_sdio** chip via `nl80211` — risk point, see below). Verify with `iwconfig`/scan from the phone.
5. **Verify DHCP:** `dnsmasq` serves IPs on `192.168.60.0/24` (AA subnet) when the phone associates.
6. **Verify TCP transport:** the updated receiver (file 5) must accept the phone's connection → AA session. If the CP1.5 receiver does not link against the GR86 stack, stop and evaluate (ABI).
7. **QNX side:** check that the QNX AA service knows `WifiReconnectingStatus` (file 11); if the GR86 does not need it for the basic flow, defer to phase 2.
8. **Full test with the car stationary:** wireless AA with a paired phone, verify audio/video/touch, and that wired AA keeps working.

## Risks and hot spots

- **Receiver ABI (5):** CP1.5 is a different build (`hotfix 2403` vs `1606`); it may require other CP1.5 libs. Verify `NEEDED` and test loading on the bench before anything else.
- **Different WiFi chip:** GR86 = **CSR** (`unifi_sdio.ko` + `csr_wifi_application`, `CsrWifiHip` driver); CP1.5 = another one (wifi-setup declares `mwifiex_pcie`). Both support hostapd in theory (the GR86 already ships `cplay-hostapd.conf` + WifiHotspot), but **the CSR's AP must be tested on the bench** — this is the biggest physical risk.
- **QNX (11):** patching the QNX svcontainer may imply rebuilding; evaluate whether it is essential in phase 1.
- **Packaging:** changes go into the Linux rfs + QNX basefs partitions; use the already-documented dump/build tools and keep the package verifiable (`check_pkg`/hashes).
- **Hard rule:** only the verified official GR86 package (nothing experimental on the HU without hash validation + backup dump).

## Remaining to investigate (GAPs) — closing the first round

1. ~~Full NEEDED list of `proc_wifi`~~ **CLOSED [V]:** NEEDED = system libs + `libglib-2.0`, `libdlt`, `libprcm`, `libpdm`, `libstc_if`, `libservice_container`, **`libTelWifiServicesvcontainer`** (port), `libConnectionServicesvcontainer` ✔GR86, **`libNetworkManagersvcontainer` ✔GR86**, `libCarPlayServicesvcontainer` ✔, `libDiagCoreServicesvcontainer` ✔, **`libNetworkManagerBridgesvcontainer` ✔GR86**, **`libValetModesvcontainer` ✗**, **`libwpa_ctrl` ✗**, **`libexfm` ✗** → 3 new files added to the table (13–15). The system libs (`librt/libdl/libpthread/libm/libc/libgcc_s`) did not show up in the rootfs find — verify with `ldd` on the bench (likely false negatives; the rootfs boots).
2. ~~TCP vs USB selection~~ **CLOSED [V]:** the selection lives in **`androidauto_ps`** (the AA app). The CP15 binary links **both** transports via `DT_NEEDED` (`libaauto-aoap-transport.so` + `libaauto-tcp-transport.so`; the GR86 one links only USB) and carries **two control classes**: `CAndroidautoUsbControl` (AOAP) and **`CAndroidautoWirelessControl`** — wireless state machine: `WifiModeChange(RetryTO/TimeoutHandler)` → `WifiConnectStatusTimeout` → `WifiWateGALDiscoveryTimeout` (**GAL discovery** = finds the AA receiver on the WiFi network) → `WifiVideoSinksetupCallbackTimeout` → **`StartAASession_Wireless`** + `PingCheckRetry`/`noPingResponseCount` (keepalive). It relies on the TelWifi service (`GetWifiAPInformation`, `GetWifiApIpAddrandIfNameInformation`, `NotifyWifiModeChange`) and queries **`GetSTCParam: dest_part_no`** (vehicle parameters via STC — *possible gate by variant/grade*: if the GR86's part number disables wireless, that check will need patching). → file 16 added to the plan.
3. ~~Wireless pairing~~ **CLOSED [V]:** the flow lives in **`adit::aauto::BtRfCommMsgHandler`** (`libaauto-btrfcomm-msghandler.so`, CP15-only → file 17): the BT-paired phone opens the AA profile's **RFCOMM** channel → requests WiFi (`handleWiFiInfoRequest`) → the HU answers **`sendWifiInfoResponse(SSID, passphrase, IP, port)` over Bluetooth** (credentials of the `AAUTO-WiFi` AP) → `sendWifiStartRequest/Response` starts the AP (TelWifi/hostapd) → the phone associates with the AP, dnsmasq gives it an IP (`192.168.60.x`) → AA session over TCP (`TcpTransport` + `GAL discovery` + video sink + pings). The GR86's receiver already carries the protos (`BluetoothPairing*`, `WifiDiscovery`: 88 vs 91 hits — nearly identical), so pairing does not require patching the receiver's protobufs; what is missing is the app (file 16) and the BT handler (17). Verify on the bench: whether the phone initiates RFCOMM on its own (BLE/prior pairing) or a first USB connection is needed (`NotifySetUSBSerialNumWithUSB` suggests syncing IDs over USB as well).
4. ~~Map offsets/partitions~~ **CLOSED [V]:** the Linux files live **inside the ext4 rootfs image** that sits inside the `ALLUPD-NAVI.pkg` (4.3 GB) under `MSOC/TG1CMM/` (and `T41CMM/`) of the GR86 update zip; the QNX ones in the IFS images of the same pkg; unpack/repack with the existing tools (`tools/firmware/`, dump-pkg + carve). The mod = replace files inside those images and revalidate hashes (`check_pkg`).