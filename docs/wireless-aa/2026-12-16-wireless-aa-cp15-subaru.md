# Wireless Android Auto on the GR86 HU — the stack exists in the Subaru CP1.5 package

> **Review correction.** Later inspection identified ISC dhcpd as the DHCP server selected by the CP1.5 units and a different driver stack on GR86. References below to dnsmasq serving wireless AA, a shared chipset or proven GR86 AP capability are superseded. [Current wireless findings](README.md)

**Unit:** GR86 2023, Denso CP1 HU, firmware `TG7CMM130-680`, region EU · **Date:** 2026-12-16
**Method:** offline static analysis of mounted rootfs images (no firmware flashed).
**Sources:** GR86 v14 Linux rootfs (`/mnt/g86v14`), F41/Subaru Fx1CMM Linux rootfs (`/mnt/v14`), **CP1.5** Linux rootfs (`<private-corpus>/Linux_rfs.img`, temporarily mounted), QNX CP1.5 (`<private-corpus>/ifs-basefs`), packages `cp15_FM1WxM073-980.zip` (FM1W) and `intake.zip` (Fx1CMM16x). Nothing flashed; everything offline.
**Convention:** **[V]** verified against symbols/strings · **[I]** inference · **[GAP]** no evidence.

## Quick verdict

**The hypothesis is substantially correct [V]:** the **Subaru CP1.5 package (FM1W platform)** does contain the **wireless Android Auto stack** that the GR86 lacks. The GR86 (and the F41/Subaru Fx1CMM) only ship AA **wired (USB/AOAP)**; CP1.5 adds the **TCP transport (WiFi)** + WiFi service + feature discovery.

**Important nuance [I]:** "flashing the whole package" (flashing the full CP1.5/Outback firmware onto the GR86 HU) is **not a safe drop-in**: the QNX platform codes differ (GR86 `TG7CMM`/`D8CP1M` vs CP1.5 `FM1W`/`CP15`) and they are different builds. The realistic path is to **port the wireless AA components from CP1.5 to the GR86**, because the **underlying hardware is the same family** (see §3).

---

## 1. What CP1.5 (Subaru) has and the GR86 does not [V]

Comparison of the Android Auto libraries (Linux side, `/usr/lib64/`):

| Component | GR86 v14 | Subaru F41 (Fx1CMM) | **Subaru CP1.5 (FM1W)** |
|---|---|---|---|
| `libaoap.so` (AOAP/AOA USB) | ✔ | ✔ (md5 identical to GR86) | ✔ |
| `libaauto-aoap-transport.so` (USB transport) | ✔ | ✔ (identical) | ✔ |
| **`libaauto-tcp-transport.so`** (**TCP/WiFi** transport) | ✘ | ✘ | **✔** |
| **`libTelWifiServicesvcontainer.so`** (WiFi service) | ✘ | ✘ | **✔** |
| **`libfeature-discovery.so`** (feature discovery) | ✘ | ✘ | **✔** |
| `libaauto-btrfcomm-msghandler.so`, `libaauto-audio-codec.so`, `libaauto-uspi-video.so` | ✘ | ✘ | ✔ |
| QNX: `WifiReconnectingStatusProperty` (AA service) | ✘ | ✘ | **✔** |

### 1.1 `libaauto-tcp-transport.so` — the TCP AA transport [V]
Symbols: `adit::aauto::TcpTransport` with `read(char*, unsigned long)`, `write(char const*, unsigned long)`, `abortReads()`, `validateTransfer(int, int, bool)`, constructor `TcpTransport(int fd, std::shared_ptr<GalReceiver>)`. Strings: `TcpTransport::%s() write nothing to socket %d`, `read nothing from socket %d`, `Timeout ... during write/read`, `Error ... during write`. Classes `GalReceiver`, `GalReaderThread`, `GalWriterThread`, `GalReceiverTransportStatus` (**"Gal"** = codename of the AA receiver). DLT context `aauto_transport`.
→ It is an **AA transport over a TCP socket** (fd + read/write): the channel that carries AA data when connected **over WiFi** instead of USB. Namespace `adit::aauto` = the ADIT platform.

### 1.2 `libTelWifiServicesvcontainer.so` — the WiFi service [V]
`TelWifiService` / `TelWifiServiceService` with operations: `AutoConnectToPreferredWiFiAP_SetOps` (auto-connect to a preferred WiFi AP), `GetapConnectedDeviceStatus`/`SetapConnectedDeviceStatus` (status of devices connected to the **HU's AP**), `GetcnctApStatus`/`SetcnctApStatus` (connection status to the AP), `WifiApChannelReqOps` (AP channel), type `WifiAPType_t`.
→ The HU can act as a **WiFi access point** (the phone associates with the HU) and/or as a **client** (auto-connect to a preferred AP, e.g. the phone's hotspot). This is the WiFi connection layer on which the AA TCP transport runs.

### 1.3 QNX: `WifiReconnectingStatusProperty` in the Android Auto service [V]
The CP1.5 (QNX) `libAndroidAutoServicesvcontainer.so` exposes, in addition to `EnableAOAP`/`DisableAOAP`/`PermittedAOAPDevice`/`NotifyAndroidAutoDeviceConnection` (same as the GR86), a **`WifiReconnectingStatusProperty`** (`_s` and `_u` side) + `ConnectionState`. → The QNX AA service has **WiFi reconnect** state — QNX-side confirmation that wireless AA is a first-class function on CP1.5.

### 1.4 `libfeature-discovery.so` — support discovery [V]
`adit::uspi::FeatureDiscovery` / `FeatureDiscoveryImpl` (`start()`, `IFeatureDiscoveryCb`, `mUseCount`). **USPI** = Unified Smartphone Projection Interface. → Mechanism to **discover which projections (AA/CarPlay, wired/wireless) the unit/vehicle supports**; likely what enables or disables wireless mode based on configuration.

## 2. What the GR86 has (wired only) [V]

The GR86 (v11 is the user's unit; v14 is the latest) and the Subaru F41 ship the AA stack **USB-only**: `libaoap.so` (AOA over libusb: `Claiming USB interface`, `No USB endpoints found`, `AOAP protocol version`), `libaoap-usb-discoverer.so` (`SPI USB Discoverer`), `libaauto-aoap-transport.so` (`Switch to accessory mode`). **There is no** `libaauto-tcp-transport.so`, nor `libTelWifiServicesvcontainer.so`, nor `WifiReconnectingStatus`. Searching for `wireless`/`wifi`/`wfd`/`miracast`/`p2p`/`tcp` in the GR86/F41 AA stack = 0 wireless transports. The HU **does have WiFi hardware** (`libwpa_client.so`, `libWifiHotspotServicesvcontainer.so`, `libConnectionServicesvcontainer.so`) but it is **not wired to Android Auto**.

## 3. Hardware: same Denso CP1 family / ADIT platform [V]

The reason porting is realistic: **GR86 and CP1.5 share the base platform.**

- **Linux (both):** `ID="mel-automotive-adit"`, `NAME="ADIT embedded Linux Platform - Genivi6 - MGC drop COS2"`, kernel `4.9.52-i915-gvt_qnx-*` (Intel **i915**/Apollo Lake, x86), QNX-integration `inte-qnx_g27.5-G3-MC0`. Only the hotfix differs: GR86 `'1606'` vs CP1.5 `'2403'`.
- **QNX:** GR86 = **CP1** family (`D8CP1M`, `TG7CMM`/`T47CMM`); CP1.5 = **CP1.5** (`CP15_SL_mid_qnx_*_build`, `FM1W`, package `FM1WMX073-905`, `Copyright (C) DENSO CORPORATION`). Same vendor (Denso), same CP1 family, next generation (CP1.5).
- **AA namespace** `adit::aauto` / `adit::uspi` matches the ADIT platform of both.

→ Same Intel x86 SoC, same Linux stack (ADIT Genivi6), same Denso CP1 QNX family. The HU's WiFi exists in both (specific chip [GAP]: no standalone WiFi driver directory found; it may be built into the kernel or located elsewhere — **to verify**).

## 4. Assessment: "flashing the Outback package"? [I]

- **(a) Port the CP1.5 wireless AA components to the GR86 — realistic path.** Add to the GR86 firmware: `libaauto-tcp-transport.so`, `libTelWifiServicesvcontainer.so`, `libfeature-discovery.so` (+ dependencies `libaauto-btrfcomm-msghandler`, `libaauto-audio-codec`, `libaauto-uspi-video`), the QNX AA service change (`WifiReconnectingStatus`), and the WiFi AP configuration. It is a **firmware mod** (replace/add libs + reconfigure), feasible because the hardware is the same ADIT/CP1 family. Risk: version dependencies (the CP1.5 libs come from a different build; they may require other CP1.5 libs to start).
- **(b) Flash the entire CP1.5/Outback firmware onto the GR86 HU — risky.** The QNX platform codes differ (`TG7CMM` vs `FM1W`) and the vehicle config (CAN, cluster, features, region) is different. It might boot if the ADIT board is identical, but there is a high risk of bricking the HU (display, GR86 CAN, cluster). **Not recommended without verified hardware identity.**
- **(c) Develop the stack from scratch — discarded.** Not needed: CP1.5 already ships it.

## 4bis. Concrete viability of the port (dependencies, WiFi chip, receiver) [V]

Follow-up research to make the port actionable:

**WiFi chip — IDENTICAL in both [V]:** `etc/kmodule_loader_cfg/wifi-setup.conf` is the same on GR86 and CP1.5: kernel module **`mwifiex_pcie`** (Marvell 802.11EX over PCIe, `mlan*`), attributes `wireless root,root,755 /sys/class/net`. Both have `cfg80211.ko`+`mac80211.ko`. → **The GR86's WiFi hardware is the same chip as CP1.5's**: the WiFi AP / AA TCP transport has physical support on the GR86.

**Dependencies of the wireless libs (isolated port?) [V]:**
- `libaauto-tcp-transport.so` → NEEDED: `libaauto-receiver.so`, `libaauto-common.so`, `libdlt.so.2`, pthread/stdc++/gcc/c. **`libaauto-receiver.so` and `libaauto-common.so` ALREADY EXIST on the GR86.** Nearly isolated port (1 new file).
- `libTelWifiServicesvcontainer.so` → NEEDED: only `libstdc++`/`libm`/`libgcc_s`/`libc`. **Isolated port** (1 file; the svcontainer framework is already on the GR86 via `libservice_container.so`).
- `libfeature-discovery.so` → NEEDED: `libdlt`, `libusb-1.0`, `libdevice-detector.so`, system libs. **The GR86 already has it** (older version: 52,888 B vs 53,560 B on CP1.5).

**BUT the receiver differs and it matters [V]:** `libaauto-receiver.so` GR86 = **1,903,592 B** vs CP1.5 = **2,119,664 B** (**+216 KB**). Extra symbols on CP1.5: protobuf **`CarConnectedDevices`** (`google::protobuf::MessageLite`: `CopyFrom`, `SerializeWithCachedSizes`, `MergePartialFromCodedStream`…) = **management of wirelessly connected devices** that the GR86 receiver does not have. Both have the base `Transport` (`start`, `notifyStatus(GalReceiverTransportStatus)`, `readOrFail`, `writeOrFail`) and `TcpTransport` is a subclass — but **the GR86 receiver probably only instantiates the USB (AOAP) transport**; to use TCP the receiver must be replaced/updated with the CP1.5 one.

**Concrete list of what must be ported/moved to the GR86:**
1. `libaauto-tcp-transport.so` (new, isolated).
2. `libTelWifiServicesvcontainer.so` (new, isolated).
3. `libaauto-receiver.so` → **update to the CP1.5 one** (adds `CarConnectedDevices` + TCP transport selection). *Risk: version/ABI compatibility with `libaauto-common` and the rest of the GR86 AA stack.*
4. `libfeature-discovery.so` + `libdevice-detector.so` → update (the GR86 has older ones).
5. QNX side: `WifiReconnectingStatusProperty` in `libAndroidAutoServicesvcontainer.so` (CP1.5 QNX AA service).
6. WiFi AP configuration (TelWifi) — `wifi-setup.conf` already matches; the enable config is missing.

**Risks [I]:** (a) the CP1.5 receiver may require other CP1.5 libs (verify `CarConnectedDevices`/protobuf against the GR86 `libaauto-common`); (b) the QNX change (WifiReconnectingStatus) implies rebuilding/patching the QNX AA service; (c) **it is unknown how wireless mode is enabled** (config/manifest/VIN read by `FeatureDiscovery` to pick wireless vs USB) — [GAP]; (d) it is a firmware mod → brick risk (original backup dump, CONTRIBUTING §7).

## 4ter. Concrete wireless AA mechanism (hostapd AP + telwifi + TCP) [V]

Complete wireless flow, identified:

- **HU as WiFi AP via `hostapd`**, with dedicated configs: `/etc/hostapd/aauto-hostapd.conf` (wireless AA) + `/etc/hostapd/cplay-hostapd.conf` (**CarPlay** wireless — CP1.5 also ships wireless CarPlay).
- **DHCP via `dnsmasq`**: `/usr/etc/telwifi/dhcpd-telwifi.conf` (assigns IPs to the AA network).
- **`telwifi` component** (IAS): `start_telwifi_service.sh` / `stop_telwifi_service.sh`, `libTelWifiServicesvcontainer.so` (svcontainer, json messages), manifest `component_manifests/telwifi.xml`, `platform/poweroff/telwifi.sh`. Helpers: `kns_wifi_setup.sh`/`kns_wifi_teardown.sh`, `proc_wifi`, `wpa_passphrase`.
- **Phone → HU WiFi AP → AA over TCP** (`libaauto-tcp-transport.so`).
- **FeatureDiscovery** (`adit::uspi`): uses **USB transport** (libusb: `UsbTransport`, `libusb_get_device_list`, `connect`/`disconnect`, `DeviceInfo`) to **discover the connected phone/device** → determines projection support. Event-driven (epoll + `IFeatureDiscoveryCb`).
- HMI: `VIEW_MODE_WIFI_SETTING.swf` (WiFi settings screen).

**The GR86 already has the base infrastructure [V]:**
- **Same WiFi chip** (`mwifiex_pcie` Marvell PCIe) + **`hostapd`/`dnsmasq`/`wpa_supplicant`/`hostapd_cli` present** → AP capability exists.
- But the GR86 uses them for a **generic WifiHotspot** (`libWifiHotspotServicesvcontainer.so`, `ConnectedDevicesInfo_Query`), **not** for wireless AA/CarPlay: it **does not have** `aauto-hostapd.conf`/`cplay-hostapd.conf`, nor the `telwifi` component, nor `libaauto-tcp-transport.so`.

**Refined port list (GR86 ← CP1.5):**
1. **telwifi** component: `start/stop_telwifi_service.sh`, `libTelWifiServicesvcontainer.so`, `/usr/etc/telwifi/dhcpd-telwifi.conf`, `component_manifests/telwifi.xml`, `platform/poweroff/telwifi.sh`.
2. **hostapd** configs: `/etc/hostapd/aauto-hostapd.conf` (+ `cplay-hostapd.conf` for wireless CarPlay).
3. `libaauto-tcp-transport.so` (new) + `libaauto-receiver.so` (update: TCP transport + `CarConnectedDevices`).
4. `libfeature-discovery.so` + `libdevice-detector.so` (update).
5. QNX side: `WifiReconnectingStatusProperty` (AA service).
6. *The GR86 already ships:* hostapd/dnsmasq/wpa_supplicant, same WiFi chip, svcontainer framework, base `libaauto-receiver`/`common`.

**Remaining enablement gap [GAP]:** how the HU decides to start the AA wireless AP (`aauto-hostapd`) vs the generic hotspot — probably FeatureDiscovery detects a phone with wireless support → launches `telwifi`; or there is a setting/config. RE of the startup flow is missing (`start_telwifi_service.sh`, who invokes it, FeatureDiscovery→telwifi trigger).

## 5. Gaps and next steps [GAP]

1. **Is CP1.5 (FM1W) exactly the Outback?** `REPRO_MNG.csv` does not list the model name (only MSOC `FM1WHM/FM1WMM/FM1WBM/FM7WHM`, part numbers `468700420-446`, grades Base/Mid/High). It must be confirmed which model this package is for (Outback / Legacy / Ascent). The user associates it with the Outback.
2. ~~**GR86 vs CP1.5 WiFi chip**~~ **RESOLVED [V]:** identical — `mwifiex_pcie` (Marvell PCIe), same `wifi-setup.conf`, both with `cfg80211/mac80211` + `hostapd/dnsmasq/wpa_supplicant`. The AP/TCP has physical support on the GR86.
3. **Wireless AP enable trigger:** the mechanism is already identified (§4ter: hostapd `aauto-hostapd.conf` + `telwifi` + dnsmasq + TCP). RE remains on **who/what starts `start_telwifi_service.sh`** and how wireless vs generic hotspot is decided (does FeatureDiscovery detect a wireless phone → launch telwifi? user setting? option coding?). RE of `start_telwifi_service.sh` + the connection manager + `libfeature-discovery`.
4. ~~**TCP/WiFi lib dependencies**~~ **ALMOST RESOLVED [V]:** `libaauto-tcp-transport.so` → only `libaauto-receiver`+`libaauto-common` (the GR86 has them) + system libs; `libTelWifiServicesvcontainer.so` → system libs only. **Isolated port**, BUT the CP1.5 `libaauto-receiver` (+216 KB, `CarConnectedDevices`) must be updated → verify the CP1.5 receiver's ABI against the GR86 AA stack (remains as a risk, §4bis).
5. **QNX hardware identity:** is the GR86's QNX board (TG7CMM/D8CP1M) the same as the CP1.5's (FM1W)? Look at device tree / partitions / SoC. This conditions path (b).
6. **Bench test:** mount CP1.5 (or port the libs) and verify whether wireless AA starts + pairs. **With an original backup dump (CONTRIBUTING §7).**

## 6. Concrete implementation of wireless AA (CP1.5) [V]

Breakdown of how it actually works, read from scripts/configs/binaries:

**WiFi AP (hostapd):**
- `start_telwifi_service.sh`: creates `/data/telwifi` + `/tmp/telwifi` (owner `ivilinux`) and launches **`/usr/bin/proc_wifi`**. `stop_telwifi_service.sh`: kills `proc_wifi`.
- **`proc_wifi`** = the **TelWifi service daemon** (svcontainer: links `libTelWifiServicesvcontainer.so`, `sc::ServiceFacade::Start`, `dlt_register_app`). Implements `TelWifiServiceService` with: `_WifiScanResultReq` (scan), `_WifiCnctApReq`/`_WifiCnctApWithPbcReq` (connect to AP, **with WPS PBC** = Push Button Connect), `_WifiCnctApStatus`, `_WifiCnctInfo`, `WifiFactoryTest`, `WifiMode_t`/`_WifModeConfig`, `WifiAPType_t`, `_WifiApChannel_t`, `AutoConnect…`. → AP mode (hostapd) + client mode (connect to AP/phone) + factory test + antennas.
- **`/etc/hostapd/aauto-hostapd.conf`** (Android Auto AP): `interface=wlan0`, `driver=nl80211`, **`ssid=AAUTO-WiFi`**, `hw_mode=g` (2.4GHz), `ieee80211n=1`, `channel=6`, `country_code=DE`, **`wpa_key_mgmt=WPA-PSK`, `wpa_passphrase=aauto1234`, `wpa=2`** (WPA2-PSK, passphrase `aauto1234`), `wpa_pairwise=TKIP`, `rsn_pairwise=CCMP`.
- **`/etc/hostapd/cplay-hostapd.conf`** (CarPlay AP): `ssid=CarPlay-WiFi`, same channel/mode, + **`vendor_elements=dd4b…`** containing the ASCII **"ADIT-CarPlay-Model"**/"ADIT" = *vendor information elements* for CarPlay (so the beacon advertises wireless CarPlay support), `interworking=1`, `venue_group=10` (Vehicular), `venue_type=1` (Automobile), `ctrl_interface=/var/run/hostapd`.
- **DHCP (dnsmasq), `/usr/etc/telwifi/dhcpd-telwifi.conf`:** two subnets — **CarPlay `192.168.50.0/24`** (range .2–.102, router .1) and **AndroidAuto `192.168.60.0/24`** (range .2–.102, router .1, `option vendor-encapsulated-options "ANDROID_METERED"` = metered network for Android).

**Flow:** the HU brings up the `AAUTO-WiFi` AP (hostapd, WPA2 `aauto1234`) + DHCP dnsmasq (192.168.60.x) → the phone associates with that WiFi → Android Auto runs **over TCP** (`libaauto-tcp-transport.so`) on that network. Wireless CarPlay works the same way with `CarPlay-WiFi` + 192.168.50.x. `proc_wifi` (TelWifi) orchestrates AP/client/scan/WPS.

**Platform scripts (`kns_wifi_*`, also present on GR86):** `kns_wifi_setup.sh`/`kns_wifi_teardown.sh` load/unload the WiFi module **`wlan.ko`** (`/home/root/wlan.ko`, rmmod/insmod with retries). `kns_wifi_recv.sh` = factory WiFi reception test (RSSI, antennas 1/2, freq 2412).

**GR86 vs CP1.5 — what each one has [V]:**
- The GR86 **already ships** `cplay-hostapd.conf` + `cplay-dhcpd.conf` **identical** to CP1.5 (AP `CarPlay-WiFi`, same vendor-elements) + `dhcpd-hostapd.conf` (subnet `10.0.0.0/24`, router `10.0.0.1`, WPAD) + `kns_wifi*` scripts + `hostapd`/`dnsmasq`/`wpa_supplicant`.
- The GR86 does **NOT** ship: `aauto-hostapd.conf`, the `telwifi`/`proc_wifi` component, `libaauto-tcp-transport.so`, nor `libTelWifiServicesvcontainer.so`. Also no visible CarPlay-wireless transport lib (`libcarplay-*` = ail/uspi-touch/composite, no tcp/wifi).
- → The GR86's WiFi AP infrastructure exists (hostapd + CarPlay config), but **it is missing the wireless AA pieces** (AA config + TelWifi/proc_wifi + TCP transport + updated receiver).

**WiFi chip discrepancy — to verify [GAP]:** `wifi-setup.conf` (kmodule_loader_cfg) says `mwifiex_pcie` (Marvell PCIe) on **both**, but the GR86 ships `unifi_sdio.ko` + `csr_wifi_application` + `kns_wifi.sh` (which does `modprobe unifi_sdio` via hydra bridge `/dev/ttyS1` + `csr_wifi_application --wifi-on --wifi-address 00:02:5b:77:88:99`), and **CP1.5 has no** csr/unifi. `mwifiex_pcie.ko` was not found among the GR86 modules. → **Confirm the GR86's actual WiFi chip/driver** (Marvell mwifiex_pcie or CSR/unifi_sdio?) — this conditions whether the hostapd AP behaves the same. The presence of `cplay-hostapd.conf` on the GR86 suggests its WiFi does support AP.

## 6bis. Startup trigger + shared firmware base + WiFi chip correction [V]

**Wireless AP startup trigger — RESOLVED:** `telwifi` is launched by the **PRCM component launcher** via `usr/etc/prcm/component_launcher_static_startup_*.xml` (kenpro/accon/emergency/canwakeup variants). Component block: `<name>telwifi</name>`, `groupOperation=eComponentGroupDefault`, `startupPhase=StartupPhase2nd`, `priority=100`, `requestPowerEvents=271` (+ shutdown block `PrepareComponentShutdown1st`). It is not "FeatureDiscovery decides": the launcher starts telwifi statically during the startup phase; FeatureDiscovery (match USB vendor/product/serial → "Switch to start AOAP") is the **wired** phone detection, a separate path.

**The GR86 ALREADY wires telwifi at startup but is missing the files [V — key]:** the **GR86's `component_launcher_static_startup_*.xml` contain the `telwifi` block identical** to CP1.5, **but `find` for `*telwifi*`/`proc_wifi` on the GR86 = empty** (no binary or library). → **The GR86 firmware is a "USB-only" variant of the same base as CP1.5**: the startup *wiring* of the wireless component is present; the component's files were removed from it (proc_wifi, libTelWifiServicesvcontainer, aauto-hostapd.conf, libaauto-tcp-transport). **Enabling wireless AA on the GR86 = re-adding those files** (the launcher already expects them); no startup changes needed.

**Shared firmware base GR86 ↔ CP1.5 [V]:** the PRCM startup configs list practically the same components on both: `beep, key, system_setting_service, stc, voiceout, audioapp, du, modemediator, `**`adobeair`**`, ViewManager, dsrcservice, naviservice, drl, tilt, ShortcutService, tel, carplay_ps, connectmanager, def_checker, vr_ddfw, vr, vrh, `**`telwifi`**`, starlinkservice, TravelLinkService, tcf_network_manager…`. Diff: CP1.5 adds `appsutilityservice`, `valetmode`; GR86 adds `tcf_smartphone_networkmanager`, `tcf_dcmbridge`. Same vendor/denso/ADIT, same IAS+PRCM component architecture.

**WiFi chip CORRECTION [V]:** previously stated "same WiFi chip (mwifiex_pcie)". **False — correction:**
- **GR86 = CSR (Cambridge Silicon Radio) via SDIO:** the GR86's `kns_wifi` binary is full of **`CsrWifiHip*`/`CsrSched*`/`WCM`** symbols (CSR WiFi driver), ships **`unifi_sdio.ko`** + **`csr_wifi_application`**, and `kns_wifi.sh` does `modprobe unifi_sdio` (via hydra bridge `/dev/ttyS1`) + `csr_wifi_application --wifi-on --wifi-address 00:02:5b:77:88:99`.
- **CP1.5 = a different WiFi (not CSR):** its `kns_wifi` has **no** CSR symbols, does **not** ship `csr_wifi_application` nor `unifi_sdio.ko`; `wifi-setup.conf` says `mwifiex_pcie` (Marvell, possibly built into the kernel).
- `wifi-setup.conf` (`mwifiex_pcie`) is identical on both but **does not reflect the GR86's actual chip** (CSR) — it is a template/config from another variant or is not used on the real path (the GR86 initializes via `kns_wifi.sh`/CSR).
- **Both support hostapd AP** (`cplay-hostapd.conf` identical + `WifiHotspot` + hostapd/dnsmasq present + cfg80211/mac80211) → the wireless AA port remains viable, but **verify the GR86 CSR chip's AP behavior on the bench** (it is not the same driver as CP1.5's).

**`.swf` engine = Adobe AIR [V]:** the **`adobeair`** component is in both startups; `usr/etc/adobeair/etc/air_hibernation.dat.lz4` exists; and the embedded XML of the `VIEW_MODE_*.swf` files carries metadata **`asc:compiler`** (Adobe compiler) + **`rdf:RDF`/`dc:format`** (XMP). → The HMI views/backgrounds are **Adobe Flash/AIR apps**; the backgrounds are Flash assets inside the `.swf`. Changing a background = editing the `.swf` (Flash/AIR tooling or SWF editor) and replacing the asset.

## 7. Format of the HMI backgrounds/views (.swf) [V]

The `VIEW_MODE_*.swf` files in `usr/etc/hmi_contents/` are **uncompressed Flash SWF**: header **`FWS`** (`46 57 53`) + version byte (`0x15`=21) + u32 LE length; the payload carries XMP metadata **`asc:compiler`** (Adobe compiler) + `rdf:RDF`/`dc:format`. Companion `VIEW_MODE_*-app.xml` = app descriptor. **Render engine confirmed [V]: Adobe AIR** (`adobeair` component in startup + `usr/etc/adobeair/etc/air_hibernation.dat.lz4`). → The backgrounds/screens are **Adobe Flash/AIR apps**; the backgrounds are Flash assets (bitmaps/images, `background`/`image`/`Asset` refs in the content) inside the `.swf`. Customizing backgrounds = **editing the `.swf`** (Flash/AIR tooling or SWF editor) and replacing the asset, or replacing it with a custom `.swf`. Rendered on screen by AnimationManager/windowrouter via QNX screen+EGL/GLES.

## 8. Files/packages involved

- `<private-lab>/cp15_FM1WxM073-980.zip` — **CP1.5/FM1W** package (Subaru): `MSOC/FM1WBM|FM1WHM|FM1WMM/ALLUPD-NAVI.pkg` + `CID/F61GBC|F61GHC`. **Contains the wireless AA stack.**
- `<private-lab>/intake.zip` — **Subaru Fx1CMM16x** package (Version14 RC2404): `MSOC/F41CMM|FG1CMM|FJ1CMM` (+ T variants = Toyota). AA **USB-only** (same as GR86).
- `<private-lab>/gr86_rb_update_*_GR86_HU_A_11..14.zip` — GR86 packages (AA USB-only on v11–v14).
- `<private-corpus>/Linux_rfs.img` — CP1.5 Linux rootfs (with `libaauto-tcp-transport.so`, `libTelWifiServicesvcontainer.so`, `libfeature-discovery.so`).
- `<private-corpus>/ifs-basefs/usr/lib/libAndroidAutoServicesvcontainer.so` — QNX CP1.5 (with `WifiReconnectingStatusProperty`).