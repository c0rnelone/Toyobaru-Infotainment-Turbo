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
- The CSR chip's SoftAP exists **only in proprietary userspace** (`csr_wifi_application`, driven by the kenpro factory scripts `kns_wifi*.sh`) — and those scripts **kill the Bluetooth stack first**. Stock answer: **no BT/WiFi coexistence on the single chip**.
- Consequence: the port's AP step fails by construction; a working AP needs a **CSR-SoftAP-based redesign**, and since AA pairing rides BT RFCOMM, the pairing leg needs rework too. The CSR stack's config surface (SSID/pass/channel control outside the kenpro scripts) is unmapped [GAP].

## Open questions [GAP]
- Receiver ABI: CP1.5 hotfix `2403` vs GR86 `1606` — verify the CP1.5 libs load on the GR86 rootfs (`ldd` on the bench).
- `GetSTCParam dest_part_no` gate in `androidauto_ps`: does wireless depend on part/grade?
- Whether the phone initiates RFCOMM by itself (BLE/prior pairing) or a first USB connection is required.
- Which mechanism actually starts `proc_wifi`: PRCM component launcher vs `telwifi.service` systemd unit.

## Precedent
- Supra NBT-AAD (different platform: Harman/ARM/QNX 6.6, Gen3): tooling transfers, exploits may not — [supra-idrive6](2026-12-16-supra-idrive6.md).

## Evidence log
- 2026-12-16 [CP1.5 stack](2026-12-16-wireless-aa-cp15-subaru.md) · [port plan](2026-12-16-wireless-aa-port-plan.md) · [Supra precedent](2026-12-16-supra-idrive6.md)
- 2026-12-17 [port verification & corrections](2026-12-17-wireless-aa-port-verification.md) · [CSR WiFi AP reality](2026-12-17-csr-wifi-ap-reality-gr86.md)
- In review: PR #63 (kenpro/CSR WiFi path RE). Port verification landed via PR #57.
