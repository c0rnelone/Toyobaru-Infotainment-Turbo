# Wireless Android Auto — living doc

Current state of the wireless-AA port from Subaru CP1.5: what exists, what the port needs, and the decisive offline finding about the GR86's WiFi chip. Deep dives are the dated notes in this folder (evidence log at the bottom).

## Verified state [V]

### The stack exists in CP1.5; GR86 is a USB-only variant
- The wireless AA stack **ships in the Subaru CP1.5 package (FM1W)**: `libaauto-tcp-transport.so`, `libTelWifiServicesvcontainer.so` (+ `proc_wifi` daemon, hostapd/DHCP configs, PRCM wiring), `libfeature-discovery.so`, Bluetooth pairing handler.
- GR86 base already **pre-wires `telwifi`**: PRCM startup configs (`component_launcher_static_startup_{accon,kenpro,canwakeup}.xml`) contain full `telwifi` component blocks, and `reset_exclusion.list` names its scripts. The GR86 just lacks the files. Port = copy files + complete registration (`component_manifests/telwifi.xml` + the `Manifests.bin` entry — how the binary manifest is generated is [GAP]).
- Pairing flow decoded end-to-end [V]: BT RFCOMM → `handleWiFiInfoRequest` → `sendWifiInfoResponse(SSID, pass, IP, port)` → phone associates to the `AAUTO-WiFi` AP → DHCP → AA over TCP. GR86 receiver already carries the needed protobufs.

### Port list — verified/corrected (2026-12-17)
- **Missing libraries: exactly 5** (not 6): `libTelWifiServicesvcontainer`, `libaauto-tcp-transport`, `libaauto-btrfcomm-msghandler`, `libValetModesvcontainer`, `libwpa_ctrl`. `libexfm.so` **is** in the GR86 (/lib64) — the earlier "missing" row was wrong.
- **5 systemd units to add** (not in the original plan): `telwifi`, `aauto-bluetooth`, `aautowifi-hostapd`, `aautowifi-dhcpd`, `dhcpd-telwifi`.
- DHCP is **ISC `dhcpd`**, not dnsmasq (correction to the first plan). `run_dhcpd_no.sh` + `udhcpd_*.conf` are a dead path — `udhcpd` is absent from both rootfs.
- `aautowifi-dhcpd.service` **Conflicts** with the stock `dhcpd.service`/`cplay-dhcpd.service` — coordination needed so AA and CarPlay wireless DHCP don't fight [I].

### The decisive negative: hostapd cannot run an AP on the GR86 radio [V]
- The GR86's only radio driver is `unifi_sdio.ko` (CSR UniFi over SDIO): **zero cfg80211/nl80211 strings** — it never registers with cfg80211, so `hostapd driver=nl80211` has no driver to talk to. The nl80211 plumbing in the image targets a Marvell radio, compiled out on this build; `wlan0` never exists.
- **The kenpro WiFi test mode cannot run on consumer units and cannot coexist with BT** (kenpro/CSR RE — PR #63, merged): `kns_wifi*.sh` invokes `csr_wifi_application` + `hydra-synergy-reload-modules` with relative paths — **neither ships in the rootfs** (production-line material; only the kernel driver, loader script and firmware images `CSR_4422666C_subsys*.hcf` are present, config symlinked under `/data/tel/`). The reload re-flashes the BT+WiFi Synergy combo chip **through the BT UART** (`/dev/ttyS1` @ 921600) after killing `proc_tel` → BT and test-WiFi are **mutually exclusive by design**.
- Consequence: the port's AP step fails by construction; the kenpro path is research-grade only. Remaining theoretical route: a custom daemon speaking CSR's proprietary `CsrWifiRouterCtrl` protocol (the driver exports the API) to attempt SoftAP while BT stays up — unproven, and the shipped firmware's AP capability is unknown [GAP]. Practical pivots: (a) wired AA only on this radio, (b) external bridge hardware.

## Open questions [GAP]
- Receiver ABI: CP1.5 hotfix `2403` vs GR86 `1606` — verify the CP1.5 libs load on the GR86 rootfs (`ldd` on the bench).
- `GetSTCParam dest_part_no` gate in `androidauto_ps`: does wireless depend on part/grade?
- Whether the phone initiates RFCOMM by itself (BLE/prior pairing) or a first USB connection is required.
- Which mechanism actually starts `proc_wifi`: PRCM component launcher vs `telwifi.service` systemd unit.
- CSR `CsrWifiRouterCtrl` custom daemon (SoftAP with BT up): feasibility + AP capability of the shipped `CSR_4422666C` firmware — unproven (kenpro RE, PR #63).

## Observation (2026-12-18): the persistent-install channel cannot deliver this stack

The appdoor channel ([appdoor design](../apps/2026-12-18-appdoor-persistent-install-design.md)) delivers **SWF apps only** — committed to `/data/apps` by a daemon running as `ivilinux`. The wireless-AA stack is system-level payload and must ride the **custom FW package** instead. Verified against the v14 image [V]:

- The 5 port libraries are absent from `/usr/lib64` and the 5 systemd units from the unit dirs; system paths are `root:root 755` — the door's uid cannot write them.
- `/data` is a separate ext4 rw mount (`/dev/vdd`, per `blockmount_data.sh`); no runtime overlay/remount mechanism for the rootfs was found in init/systemd — LRFS changes ride the flash/update flow.
- PRCM registration needs `component_manifests/telwifi.xml` + a `Manifests.bin` regeneration (`prcm_manifest_db_writer`) — privileged, and the binary-manifest generation stays [GAP].
- telwifi pre-wiring re-verified on GR86 v14 [V]: `usr/etc/prcm/component_launcher_static_startup_{accon,kenpro,canwakeup,emergency}.xml`, `StartupFile.bin` and `reset_exclusion.list` all reference telwifi.
- Even a perfect FW delivery does not lift the AP barrier above: the radio cannot host the `AAUTO-WiFi` AP, so wireless AA stays blocked at hardware level regardless of the channel. Realistic routes remain (a) wired AA, (b) external bridge (HU side = station mode, unverified), (c) CSR proprietary `CsrWifiRouterCtrl` daemon (research-grade).

Note: the door's own WiFi delivery channel (phase 4, companion-gadget softAP + HTTP poll) depends on the same unverified HU station mode.

## Precedent
- Supra NBT-AAD (different platform: Harman/ARM/QNX 6.6, Gen3): tooling transfers, exploits may not — [supra-idrive6](2026-12-16-supra-idrive6.md).

## Evidence log
- 2026-12-16 [CP1.5 stack](2026-12-16-wireless-aa-cp15-subaru.md) · [port plan](2026-12-16-wireless-aa-port-plan.md) · [Supra precedent](2026-12-16-supra-idrive6.md)
- 2026-12-17 [port verification & corrections](2026-12-17-wireless-aa-port-verification.md) · [CSR WiFi AP reality](2026-12-17-csr-wifi-ap-reality-gr86.md)
- 2026-12-18 [kenpro/CSR WiFi path RE](2026-12-18-kenpro-csr-wifi-re.md) — BT and test-WiFi mutually exclusive by design; CSR userspace tooling absent from the consumer rootfs (PR #63, merged).
- 2026-12-18 observation: delivery channel for this stack = custom FW package, not the appdoor (SWF-only, `ivilinux`); telwifi pre-wiring re-verified on the v14 image — see the observation section above.
- Port verification landed via PR #57.
