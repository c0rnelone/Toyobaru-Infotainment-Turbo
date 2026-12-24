# CSR SoftAP reality + the exact wireless-AA port delta (v14)

**Unit:** Toyota GR86 (EU owner unit `TG7CMM130-680`; analysis base US v14 `TG1CMM160-980`) · **Date:** 2026-12-24
**Method:** offline static analysis of the local firmware corpus (binutils/strings/decompiler); nothing booted, flashed, or contacted.
**Convention:** [V] verified · [I] inference · [GAP] undecidable statically · [E] external claim.
Companion living docs: [hardware](../hardware/README.md) / [wireless-aa](../wireless-aa/README.md).

# Wireless AA port — definitive offline engineering map (GR86 v14 base)

**Port target:** GR86 v14 US `TG1CMM160-980` Linux rootfs (``, from `gr86_rb_update_2025_GR86_HU_A_14.zip`) · **Owner unit:** EU `TG7CMM130-680` · **Source of portables:** Subaru CP1.5 `FM1WMM073-980` Linux rootfs.
**Date:** 2026-12-24 · **Method:** offline static analysis only (strings/nm/objdump/script reads on both mounted rootfs). Nothing flashed, nothing installed, no network.
**Corpus state:** the CP1.5 mounts were stale/empty; the CP1.5 rootfs was re-extracted from the `FM1WxM073-980` package zip (member `MSOC/FM1WMM/ALLUPD-NAVI.pkg` → `Linux_rfs.img`, ~2.7 GB), mounted read-only for this analysis, then removed [V]. Same procedure as the 2026-12-17 wireless-port corpus work.
**Convention:** **[V]** verified directly this session · **[I]** inference from verified evidence · **[GAP]** no evidence yet.
**Not re-derived here:** pairing flow, the 5-lib port list, pre-wiring of telwifi, appdoor-vs-FW-package delivery analysis — see README + the 2026-12-16/17/18 notes; this doc goes deeper and **corrects two claims** of the 2026-12-18 kenpro note (§1.5).

## 1. CSR driver API — the SoftAP path is IN the shipped files

Everything below is `/lib/modules/denso/unifi_sdio.ko` (913,960 B, x86-64 relocatable, not stripped; `modinfo`: "UniFi Device driver", author Qualcomm Technologies International Ltd., license "GPL and additional rights", `depends: sdio,hydra_core,hydra_sdio,oska`, vermagic `4.9.52-i915-gvt_qnx-gbee1507`) unless cited otherwise [V].

### 1.1 Userspace interface [V]

Three surfaces, no cfg80211 anywhere (re-confirmed):

1. **Char device `/dev/unifi0`** — the SME/control channel. `csr_wifi_application` documents it: `--wifi-char-device <char device> : Linux char device to use connecting to the kernel driver. (Default "/dev/unifi0")`. Driver creates nodes via `uf_create_device_nodes`/`__class_create`.
2. **Char device `/dev/unifiudi%d`** — UDI log/trace interface: driver string `unifi%d: Client is registered to /dev/unifiudi%d`; ioctls `UNIFI_GET_INIT_STATUS`, `UNIFI_SME_PRESENT`, `UNIFI_SET_UDI_ENABLE`, `UNIFI_SET_UDI_LOG_MASK`.
3. **Netdev private ioctl dispatcher `UNIFI_CFG`** (`uf_net_ioctl` @ `0x2b701`, strings `unifi%d: UNIFI_CFG: Command is %d (t=%u) sz=%d`) with per-command handlers exported as symbols: `unifi_cfg_set_ap_config` @ `0x28672` (**AP config is a first-class driver command**), plus `unifi_cfg_power`, `unifi_cfg_power_save`, `unifi_cfg_power_supply`, `unifi_cfg_packet_filters`, `unifi_cfg_wmm_qos_info/addts/delts`, `unifi_cfg_strict_draft_n`, `unifi_cfg_get_info`. Also `UNIFI_SET_MIB`/`UNIFI_GET_MIB`, `UNIFI_CFG_PERIOD_TRAFFIC`, `UNIFI_CFG_UAPSD_TRAFFIC`, `UNIFI_CFG_CORE_DUMP`. Legacy wireless-extension priv commands exist in-driver: **`iwprivsapconfig` / `iwprivsapstart` / `iwprivsapstop`** (strings `unifi%d: iwprivsapconfig: Starting the AP`, `AP START failed : %d`).

### 1.2 AP/SoftAP primitives present in the driver [V]

- Full CSR **NmeAp** message family serialized in-module: `CsrWifiNmeApStartReq/Cfm/Ind`, `CsrWifiNmeApStopReq/Cfm/Ind`, `CsrWifiNmeApStationInd`, `CsrWifiNmeApBlackListReq/Cfm`, `CsrWifiNmeApStaRemoveReq`, `CsrWifiNmeApWpsRegisterReq/Cfm`, plus `CsrWifiNmeApManager`/`CsrWifiNmeApConnectionManager` components.
- **Router mode control**: `CsrWifiRouterCtrlModeSetReq(Handler)` (63 `CsrWifiRouterCtrl*` message types total), virtual-interface support: `CsrWifiHipInterfaceAddReq` ("Invalid interfaceTag (%u)"), `CsrWifiHipVifModeSetReq`, `CsrWifiHipVifDelReq` — multi-VIF STA/AP is modeled in the HIP layer.
- Module parameters incl. `use_5g` ("Use the 5G (802.11a) radio band"), `kenpro_mode`, `disable_wifi_onoff_API` ("Disables Wifi ON/OFF through SME API").
- MLME-level strings: `CSR_MLME_START_AGGREGATION_CONFIRM_ID`, `unifi_siwmlme`, `CsrWifiHipMlmeIndInject`; AP BSS signals `(AP_BSS_START`, `(AP_BSS_STOP`.

### 1.3 Shipped firmware images [V]

`/lib/firmware/`:
- `CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf` — **403,456 B, the real WiFi firmware blob** (all other `.hcf` are 42–548 B config/patch stubs).
- `CSR_4422666C_subsys1_config3.hcf` → symlink to `/data/tel/` (chip config lives under the telematics data dir, as reported).
- `ptest_unifi_93xx_a07_ptdl.xbv` — production-test download image (that is what the kenpro flow loads, not this 4422 blob).
- Driver loads firmware itself via `request_firmware` (`CsrWifiHipRawSdioFirmwareDownload`, `card_wait_for_firmware_to_start`); a usermodehelper `/usr/sbin/unififw` exists in strings and can be suppressed with `no_helper=1`. `unififw` is absent from the rootfs [V] — the helper path is not needed for the standard load (the radio comes up on stock boot via `unifi_sdio_load.service`), but this is boot-path inference, not a load test [I].

### 1.4 `csr_wifi_application` — the CSR userspace that drives it [V]

`/usr/bin/csr_wifi_application`, 4,290,024 B. **It ships.** Qualcomm "wifi application" 7.1.12 (build path string `…/MR3_2404_mid_linux_tel_kns_wifi1_XM_build/tel/maintenance_app/kns_wifi1/synergy/wifi/7.1.12/…`):

- CLI: `--wifi-on` (start stack), `--wifi-char-device /dev/unifi0`, `--wifi-mib <file>` (multiple), `--wifi-add-interface <MAC>` (**creates the second interface/VIF used for AP**), `--wifi-address`, `--wifi-te` + `--wifi-te-sock <port>` (**Test Engine TCP socket, default port 9000**), `--wifi-ptest*`, `--wifi-coredump-file`.
- **Embedded WFA certification command set (driven over the TE socket)** [V, strings]: `ap_config_commit`, `ap_set_wireless`, `ap_set_security`, `ap_set_11n_wireless`, `ap_set_11d`, `ap_set_staqos`, `ap_set_apqos`, `ap_get_info`, `ap_state`, `ap_deauth_sta`, `ap_reset_default`, `ap_override`, `ap_set_radius`, `ap_send_addba_req`, `ap_reboot`, `ap_ca_version` — plus a full **P2P GO** implementation (`p2p_start_autonomous_go`, group-owner-intent, operating-channel) and `Invalid AP mode` handling.
- **NAT/SoftAP plumbing built in**: `CsrIpIfconfigNatReq/Cfm`, iptables string `-A POSTROUTING -o %s -j MASQUERADE`, `/dev/ptap` (proxy-tap), `/dev/net/tun`, DHCP client lease paths.
- It embeds the same `CsrWifiNmeApStart*` serialization as the driver → the app is a complete AP-mode controller for this radio.

### 1.5 Verdict — and two corrections

**Verdict [I]: SoftAP is statically reachable with the files that ship in v14, without the kenpro chip re-flash and without killing Bluetooth.** Driver AP primitives (§1.2) + firmware blob (§1.3) + userspace controller with NAT (§1.4) are all present. The kenpro sequence (`kns_wifi1.sh`) kills `proc_tel` and runs `hydra-synergy-reload-modules` **only to swap the chip into production-test firmware** (`ptest` image, fixed MAC `00:02:5b:77:88:99`); a plain `csr_wifi_application --wifi-on` against the normally-loaded 4422 firmware needs none of that [I — the script's own logic shows the reload is for the ptest swap].

**Correction 1 [V]: `csr_wifi_application` ships.** The 2026-12-18 kenpro note says "`csr_wifi_application` and `hydra-synergy-reload-modules` are NOT in the rootfs". Both are present: `/usr/bin/csr_wifi_application` (4,290,024 B) and `/usr/bin/hydra-synergy-reload-modules` (2,598 B bash script; also `select_config.sh` 3,903 B, which the same note's flow references). Only the *ptest* tooling conclusion stands as documented.

**Correction 2 [V]: the CSR "BT UART" ownership story needs one nuance** — `kns_wifi1.sh` kills `proc_tel` before the reload because the reload must own `/dev/ttyS1`; it kills it *unconditionally* in the script, but the "BT and WiFi are mutually exclusive by design" conclusion only holds for the ptest-reload sequence. Nothing observed prevents `csr_wifi_application` (WiFi/SDIO side) from running while `proc_tel` (BT/UART side) is up; that coexistence is precisely what bench must prove. Note the driver itself depends on `hydra_core`/`hydra_sdio` (same chip's low-level transport) — shared with the Synergy BT side.

**Remaining hard unknowns for AP verdict:** (a) does the shipped `CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf` build support AP mode (host-side support is proven; firmware capability is not provable from strings — see §7.1); (b) BT+AP coexistence on the single combo chip. hostapd/nl80211 remains dead on this driver [V, per prior notes and re-confirmed: zero cfg80211 symbols].

## 2. CP1.5's AP chip — a different, cfg80211 radio

All on the CP1.5 rootfs [V]:

- `etc/kmodule_loader_cfg/wifi-setup.conf` → `[kernel modules] mwifiex_pcie` (+ `mlan*` net-attr → wlan rename). **Marvell mwifiex PCIe** is the *framework* bring-up.
- `lib/systemd/system/wlan_load.service` → `/usr/bin/start_wlan_ko.sh`: loads **`cfg80211` first** (`lsmod | grep -c cfg80211` → `modprobe cfg80211`), then `insmod /home/root/wlan.ko` — a **Qualcomm wlan driver, not shipped in the rootfs** (`find` = only `lib/firmware/wlan/qcom_cfg.ini`, the qcacld-style config, and legacy `lib/firmware/athwlan.bin`). GPIO dance on gpio450/451 = PCIe/WLAN reset of a *second* radio.
- `usr/bin/proc_wifi` drives **`/usr/local/bin/hostapd` + `wpa_supplicant -Dnl80211 -ip2p0 -iwlan0`**, selects among `usr/etc/telwifi/hostapd-{2_4g,5g-W52,5g-W58,…}.conf`, checks `getChannelList` via `iwpriv`, error strings `(modprobe cfg80211)or(insmod wlan.ko) Error!`, Miracast/P2P mode handling.
- `etc/hostapd/aauto-hostapd.conf`: `interface=wlan0`, `driver=nl80211`, `ssid=AAUTO-WiFi`, `wpa_passphrase=aauto1234`, `channel=6`, `country_code=DE`, WPA2-PSK/CCMP. `aauto-dhcpd.conf`: ISC dhcpd, `192.168.0.0/24`, range `.3–.254`, router `.1` [V — full text read].

**Conclusion [V]: CP1.5 runs its AP on a cfg80211/nl80211-capable radio (Marvell mwifiex + proprietary qcacld `wlan.ko`), a completely different chip than GR86's CSR unifi.** Therefore `aautowifi-hostapd.service` + `aauto-hostapd.conf` and the whole `usr/etc/telwifi/hostapd-*.conf` family are **dead-on-arrival on GR86 hardware** — they call `driver=nl80211` on a driver that has no cfg80211. The GR86 AP must be CSR-native (§1) or external hardware. The CP1.5 *userspace layer* (`proc_wifi`, TelWifi services, DHCP units) still ports; its *AP backend calls* do not.

**Exact CP1.5 paths of the portable payload [V]** (all under the CP1.5 rootfs):

- `usr/lib64/libTelWifiServicesvcontainer.so` (2,137,544), `usr/lib64/libaauto-tcp-transport.so` (20,048), `usr/lib64/libaauto-btrfcomm-msghandler.so` (45,440), `usr/lib64/libValetModesvcontainer.so` (683,824), `usr/lib64/libwpa_ctrl.so` (44,264), **plus `usr/lib64/libaauto-audio-codec.so` (44,112 — 6th lib, in CP1.5's `androidauto_ps` NEEDED set, absent from v14; not in the README's list)**.
- `lib/systemd/system/`: `telwifi.service`, `aauto-bluetooth.service`, `aautowifi-hostapd.service`, `aautowifi-dhcpd.service`, `dhcpd-telwifi.service`, and also `iap2-wireless.service`, `iap2-wrapper.service`, `iap2_bluetooth.service`, `iap2_service.service` (iAP2 wireless core units — separate workstream).
- `usr/bin/proc_wifi` (1,927,080), `usr/bin/start_telwifi_service.sh` (mkdir `/data/telwifi` + `/tmp/telwifi`, chown ivilinux, exec proc_wifi), `usr/bin/stop_telwifi_service.sh`.
- `usr/etc/component_manifests/telwifi.xml` (879 B, componentName `telwifi`, group `telwifi_group`, startup timeout 5000 ms ×3 retries, die → Ignore).
- `usr/etc/platform/poweroff/telwifi.sh`, `etc/hostapd/aauto-{hostapd,dhcpd}.conf`, `usr/etc/telwifi/*` (8 hostapd confs + 2 legacy udhcpd), `opt/platform/{prepare-aauto-wifi,aaauto-wifi-demo,aaauto-wifi-smoketest}.sh` (the README's `opt/` names match: `aauto-wifi-smoketest.sh` etc.).
- `usr/bin/androidauto_ps` (6,459,000 B) and the CP1.5 `libaauto*` generation (see §3/§5 — VEREDICTO: 16 `libaauto*` libs md5-differ from v14; mixing generations is risky).

## 3. Receiver side — what decides wired vs wireless

- **GR86 v14 `usr/bin/androidauto_ps` (3,603,608 B)** contains the STC/part plumbing but **no wireless classes** [V]: strings give `GetSTCParam`, `GetSTCParam: dest_part_no = %d`, `SPAA_DEST_PART_NORTH_AMERICA_STC`, symbol `_Z11GetSTCParamv` — and *zero* hits for `wireless|telwifi|proc_wifi|tcp-transport|btrfcomm`. The wireless capability is binary-absent, not merely gated.
- **CP1.5 `androidauto_ps` (6,459,000 B)** carries the whole wireless layer [V]: `CAndroidautoWirelessControl`, `CAndroidautoWirelessStateMachine`, `CAndroidautoAccessor::StartWirelessConnection`, `CreateWirelessSocketServer`, `StopWirelessTCPConnection`, `TelWifiService_user.cc` ("TelWifiService started" — the receiver **talks to `proc_wifi` through `libTelWifiServicesvcontainer`**, so the daemon must be alive for wireless), and the `BtRfCommMsgHandler` callback set (`WifiInfoRequestCb`, `WifiStartRequestCb`, `WifiStartResponseCb`, `WifiVersionResponseCb`, `WiFiConnectStatusCb` — `wifi_discovery.pb` protobufs, messages "Received … from MD" = mobile device over RFCOMM).
- **Trigger model [I]:** wired-vs-wireless is not a config toggle in the receiver; wireless starts when the BT leg delivers a `WiFiInfoRequest`/`WiFiStartRequest` (phone-initiated RFCOMM) — `SmartPhonestate is not Wireless` / `WirelessState:%d` state machine guards it. No `dest_part_no` branch is visibly attached to the wireless classes; the NA-string STC use in v14 is a different consumer [I — needs disasm to fully rule out, §7.3].
- **Grade gate [V strings / GAP semantics]:** CP1.5 `androidauto_ps` reads `G_u1grade` / `paramAllData.indata.grade` against `SPAA_GRADE_{BASE,MID,HIGH,HIGH_PLUS}`. Whether wireless requires ≥ MID/HIGH is not determinable from strings (needs objdump xrefs or bench). Same class of question for Ian's EU part number: no `TG7CMM130`-specific string exists in either rootfs; part identity enters via STC/can data at runtime [GAP].
- **pfcfg is the parameter channel [V]:** `/etc/pfcfg/aauto-demo.cfg` differs exactly where wireless params live. CP1.5-only blocks (diff vs v14): `aaw-demo-tcpserver-ip 192.168.0.1`, `aaw-demo-tcpserver-port 5555`, `aaw-demo-wifi-ssid AAUTO-WiFi`, `aaw-demo-wifi-password aauto1234`, `aaw-demo-wifi-security-mode 8` (WPA_PERSONAL range), `aaw-demo-wifi-frequency-band 1` (2.4 GHz), `aaw-demo-wifi-supported-channel channel1/2/3/4 = 1/6/11/14`, **`aaw-demo-btrfcomm-channel 5`**, `adit-wifi wifi-ssid/wifi-password/wifi-security-mode`, `adit-bt aauto-bt-pairing-method BLUETOOTH_PAIRING_OOB`, plus AAC-LC `audio-sink-media-aac-lc` block and `libaauto-uspi-video.so`. v14's `adit-video-sink GstreamerVideoSink` vs CP1.5 `UspiVideoSink` — keep GR86's value. **The SSID/pass/subnet the docs cite from CP1.5 configs are duplicated in this cfg — it is the authoritative runtime source for the AA wireless demo params.**

## 4. BT side — where the RFCOMM bootstrap lives

- `libaauto-btrfcomm-msghandler.so` is a passive reader/writer on a **file descriptor handed to it** (`RfCommRWFd (fd:%d)`, "rfCommReader Thread for client fd %d"); it contains **no socket paths, no SDP/UUID strings** [V]. The fd and the pairing arbitration live upstream.
- The upstream is proc_tel/AAAM [V]: GR86 `usr/lib64/libaaam.so` holds `/tmp/AAAM_plugin_sock`, `/BTArbit/CP161`, `Aaam_ascSetup_Open/Recv/Send` family; `usr/bin/proc_tel` (708,120 B) links `libAndroidAutoServicesvcontainer.so`, `libCarPlayServicesvcontainer.so`, and the whole iAP2 plugin set incl. `libipod-iap2_bluetooth_plugin.so` — iAP2-over-BT rides AAAM exactly as the parallel investigation established. **The AA wireless RFCOMM channel is most plausibly another AAAM-arbitrated RFCOMM channel (`/BTArbit/…` keyed), served by proc_tel's BT stack** — the phone's messages arrive as `wifi_discovery` protobufs on channel `aaw-demo-btrfcomm-channel 5` [I].
- **No RFCOMM SDP UUID string exists anywhere in the Linux rootfs of either platform** (proc_tel CP1.5 768,720 B: zero UUID-shaped strings; `/etc/bluetooth/` holds only `input.conf`/`network.conf` on both). Service/SDP registration is therefore inside the BT-stack binary/data (proc_tel side or BT controller config) [GAP — §7.2].
- `aauto-bluetooth.service` (CP1.5) is `bluetoothd --compat` on dbus `org.bluez`, `WantedBy=bluetooth.target` [V]. GR86 has `bluetoothd` (913,872 B) + `bluetooth.target` but **no unit references bluetoothd** [V, re-grepped] — GR86's BT lives in proc_tel. **Recommendation: do NOT add `aauto-bluetooth.service` to GR86**; the AA BT leg is proc_tel's job and a second BT stack would fight it [I]. The unit's role in CP1.5 (BlueZ SDC/auth for the aauto stack) has no counterpart need on GR86 until proven otherwise [GAP].

## 5. The engineering delta (v14 base → wireless AA, CSR-native AP)

### 5.1 Files: source (CP1.5 the CP1.5 rootfs) → destination (v14 rootfs path)

| # | Source | Dest | Note |
|---|---|---|---|
| 1 | `usr/lib64/libTelWifiServicesvcontainer.so` | `/usr/lib64/` | core TelWifi service proxy |
| 2 | `usr/lib64/libaauto-tcp-transport.so` | `/usr/lib64/` | AA-over-TCP transport |
| 3 | `usr/lib64/libaauto-btrfcomm-msghandler.so` | `/usr/lib64/` | BT pairing leg |
| 4 | `usr/lib64/libValetModesvcontainer.so` | `/usr/lib64/` | proc_wifi dep |
| 5 | `usr/lib64/libwpa_ctrl.so` | `/usr/lib64/` | proc_wifi dep |
| 6 | `usr/lib64/libaauto-audio-codec.so` | `/usr/lib64/` | **add to the official list** (AAC-LC decode for wireless audio; in CP1.5 `androidauto_ps` NEEDED) |
| 7 | `usr/bin/proc_wifi` | `/usr/bin/` | TelWifi daemon — **its AP backend calls must be reworked for CSR (§5.3)**; the wpa/hostapd logic is DOA |
| 8 | `usr/bin/androidauto_ps` (CP1.5, 6,459,000) | `/usr/bin/androidauto_ps` | replaces v14 3,603,608 B build |
| 9 | `usr/bin/start_telwifi_service.sh`, `usr/bin/stop_telwifi_service.sh` | `/usr/bin/` | reset_exclusion.list already names start+proc_wifi [V] |
| 10 | `usr/etc/component_manifests/telwifi.xml` | `/usr/etc/component_manifests/` | 879 B |
| 11 | `etc/hostapd/aauto-dhcpd.conf` | `/etc/hostapd/` | DHCP config only (usable) |
| 12 | `usr/etc/telwifi/dhcpd-telwifi.conf` | `/usr/etc/telwifi/` | 2nd DHCP instance config; hostapd-*.conf family: carry as inert reference only |
| 13 | `usr/etc/platform/poweroff/telwifi.sh` | `/usr/etc/platform/poweroff/` | systemctl kill telwifi |
| 14 | CP1.5 `libaauto*` / `libipod*` set (16 md5-differ) | `/usr/lib64/` (as a set) | **generation-consistent swap** — VEREDICTO: mixing CP1.5 binary with v14 libaauto is ABI-unguaranteed |
| 15 | `usr/bin/iAP2WirelessCore.out` + `libipod-iap2_usb_multi_host_mode_plugin.so` | `/usr/bin/`, `/usr/lib64/` | only if the iAP2-wireless workstream is included |

### 5.2 systemd units: adapt, don't copy

| CP1.5 unit | v14 adaptation |
|---|---|
| `telwifi.service` | Deps `After/Wants: sinf.service cfg80211_load.service wlan_load.service usr_systemctld.service` — **cfg80211_load/wlan_load don't exist on v14 and are the wrong radios anyway.** Point deps at `unifi_sdio_load.service` (v14's actual radio bring-up) + `sinf.service` + `usr_systemctld.service`. Keep `User=ivilinux`, caps as shipped. |
| `aautowifi-hostapd.service` | **Drop.** No nl80211 driver. Replaced by the CSR AP unit (§5.3). |
| `aautowifi-dhcpd.service` | Port, but `wlan0` never exists on v14 (`wifi-setup.service` renames `mlan0→wlan0` and targets mwifiex — inert here). Retarget `ExecStartPre` ifconfig and dhcpd interface to the CSR data interface (the `csr_wifi_application` ptap/tun or its added VIF — bench-determined name). `Conflicts=dhcpd.service cplay-dhcpd.service` — both exist on v14; coordinate (Conflicts is actually the desired behavior: take over while AA wireless is up) [I]. |
| `dhcpd-telwifi.service` | Port as-is except interface name (same wlan0 issue); leases `/tmp/telwifi/`. |
| `aauto-bluetooth.service` | **Skip** (§4 — GR86 BT is proc_tel; avoid double stack). |
| `wifi-setup.service` (v14 stock) | Leave; it no-ops for CSR. `udhcpd` absent on both — ignore the `udhcpd_*.conf` legacy path as already documented. |

### 5.3 The AP bring-up redesign (the actual blocker, §1)

New unit (name e.g. `csr-aauto-ap.service`), replacing `aautowifi-hostapd.service`:

```
ExecStart=/usr/bin/csr_wifi_application --wifi-on \
    --wifi-char-device /dev/unifi0 \
    --wifi-add-interface <AP-MAC> \
    --wifi-mib /usr/etc/telwifi/csr-ap.mib \
    --wifi-te-sock 9000
# then the controller leg configures the AP over the TE socket:
#   ap_set_wireless (ssid AAUTO-WiFi, channel 1/6/11, 2.4 GHz)
#   ap_set_security (WPA2-PSK, aauto1234)
#   ap_config_commit
```

- `/dev/unifi0` and the TE socket are v14-static facts [V]; exact MIB file + TE command sequence is bench work [GAP].
- No `proc_tel` kill, no `hydra-synergy-reload-modules`, no gpio434 dance — those exist in `kns_wifi1.sh` solely for the ptest firmware swap [V script logic / I conclusion].
- NAT is available from the same app (`CsrIpIfconfigNat`, MASQUERADE, `/dev/ptap`) if the AA TCP path needs routed mode; CP1.5's flow gives the phone `192.168.0.1` directly, so a bridged/ptap config with dhcpd on the CSR interface may suffice [I].
- kenpro bit (`exfm_shm_001` byte0 bit1) stays 0 — normal consumer profile.

### 5.4 PRCM manifest regeneration — **former GAP closed [V]**

`/usr/bin/prcm_manifest_db_writer` **ships on v14** (GR86 and CP1.5 both). Usage string: `Usage: prcm_manifest_db_writer [-c|-s] [FilePath|DirectoryPath]`; `-c` = Component Manifest DB, `-s` = StartupFile DB. The factory script `usr/etc/component_manifests/manifests_db_update.sh` (present on v14) does the whole dance:

```sh
rm /usr/etc/component_manifests/Manifests.bin
/usr/bin/prcm_manifest_db_writer -c /usr/etc/component_manifests
rm /usr/etc/prcm/StartupFile.bin
/usr/bin/prcm_manifest_db_writer -s /usr/etc/prcm/component_launcher_static_startup_accon.xml
```

So the port step is: drop `telwifi.xml` into `component_manifests/`, run the shipped writer (`-c`), and regenerate `StartupFile.bin` if the launcher XMLs changed (`-s` takes the accon startup XML; telwifi is pre-wired in accon/kenpro/canwakeup/emergency — `emergency` contains 2 telwifi references [V]). No build-time tool is missing; the README's "[GAP] how Manifests.bin is generated" is answered.

### 5.5 Delivery vehicle

Unchanged from the README observation [V]: LRFS is root-owned (`root:root 755`), `/data` is a separate ext4 (`/dev/vdd`), no runtime overlay found; appdoor delivers SWF-only as `ivilinux`. The stack (≈10 MB libs + 3 binaries + units + regenerated `Manifests.bin`/`StartupFile.bin`) must ride a **custom FW package over the hv_soft_vup update path**, as a v14-style update image. Region note: port base = US `TG1CMM160-980` (the mounted rootfs verifies as exactly this via `usr/etc/version/linux/msoc_ver` [V]); Ian's EU `TG7CMM130-680` will need the same delta evaluated on its own rootfs before flashing — the wireless-AA file set shows no obvious region lock, but the `SPAA_DEST_PART_*` STC logic (§3) is NA-flavored in v14 [GAP].

## 6. What GR86 already provides (reuse; unchanged from verification doc)

`hostapd`, `dhcpd` (ISC), `wpa_supplicant` (unused for CSR), `csr_wifi_application` + `hydra-synergy-reload-modules` + `select_config.sh` (§1.5 correction), `unifi_sdio_load.service`/`unifi_sdio_load.sh` (radio bring-up at boot), the telwifi PRCM pre-wiring in all four startup XMLs + `StartupFile.bin` + `reset_exclusion.list`, `prcm_manifest_db_writer` + `manifests_db_update.sh` (§5.4), and the whole wired-AA core lib set.

## 7. Ranked decisive unknowns (with the experiment that settles each)

1. **CSR AP-mode capability of the shipped firmware + BT coexistence** (blocks §5.3): VM/bench: `modprobe unifi_sdio kenpro_mode=0` (stock `unifi_sdio_load.service`), leave `proc_tel` up, run `csr_wifi_application --wifi-on --wifi-te-sock 9000`, drive `ap_set_wireless`+`ap_set_security`+`ap_config_commit` over the socket, watch for `CsrWifiNmeApStartCfm`/beacon + whether BT stays alive. Evidence: AP comes up with proc_tel alive → port is viable as designed; AP rejected by firmware → fallback = kenpro ptest route (loses BT) or external bridge.
2. **RFCOMM service registration for the wifi_discovery bootstrap** (blocks §4): disasm/string-diff CP1.5 vs GR86 `proc_tel` + `libaaam.so` around `/BTArbit` channel tables and the AA plugin registration; on bench, `sdptool search`/BT HCI trace while a phone attempts wireless AA. Evidence: a GR86 proc_tel AA channel exists → BT leg needs no port; absent → CP1.5 proc_tel (768,720 B) must be ported too — a much bigger delta touching `/dev/BT`/`/dev/ttyS1` arbitration.
3. **Grade/part gate semantics in `androidauto_ps`** (blocks §3): objdump xrefs of `G_u1grade`/`GetSTCParam` comparisons vs the `CAndroidautoWirelessControl` construction site in the CP1.5 binary; bench on the EU unit (TG7CMM130) if the grade threshold proves restrictive. Evidence: wireless classes construct unconditionally → no gate; gate present → STC/grade spoof or patch needed.
4. **telwifi launch authority: PRCM vs systemd** (blocks §5.2): VM: register telwifi.xml + regenerate `Manifests.bin` with the shipped writer, boot the VM replica, observe via DLT whether PRCM spawns `proc_wifi` or `telwifi.service` does. Evidence also validates §5.4 end-to-end.
5. **Receiver ABI swap** (blocks §5.1 rows 8/14): VM `ldd` + load test of CP1.5 `androidauto_ps` with the full CP1.5 `libaauto*` set against the v14 rootfs's non-aauto deps (Poco, protobuf, gstreamer versions). Evidence: clean load + DLT init → swap approved; version traps → rebuild against v14 libs.
6. **EU rootfs delta**: extract the EU `TG7CMM130-680` package and re-run this map (the five port libs' absence, unifi_sdio.ko build identity, msoc_ver) before treating US v14 conclusions as valid for the owner's unit.

Cross-references: README (living doc), `2026-12-16-wireless-aa-cp15-subaru.md`, `2026-12-16-wireless-aa-port-plan.md`, `2026-12-17-wireless-aa-port-verification.md` (§3 port list, corrected here by row 6), `2026-12-17-csr-wifi-ap-reality-gr86.md`, `2026-12-18-kenpro-csr-wifi-re.md` (§1.5 corrections), the internal wireless-port verdict note (libaauto generation set).
