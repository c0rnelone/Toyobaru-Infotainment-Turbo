# CSR WiFi reality on the GR86: hostapd cannot bind `unifi_sdio`

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** `TG1CMM160-980` (US v14) · **Region:** US
**Date:** 2026-12-17
**Sources:** US v14 Linux rootfs: kernel config, `lib/modules/denso/unifi_sdio.ko`, `etc/hostapd/cplay-hostapd.conf`, `wifi-setup.service`, `etc/kmodule_loader_cfg/wifi-setup.conf`, `csr_wifi_application`, kenpro `kns_wifi*.sh` maintenance scripts, the full systemd unit graph, IAS component manifests and launcher configs.
**Method:** offline static analysis (string/import sweeps of every binary referencing the AP stack; unit-graph and manifest enumeration; kernel-config audit). Nothing booted, flashed, or modified.
**Convention:** **[V]** verified directly (files/symbols/strings/config) · **[I]** inference · **[GAP]** no evidence yet.

Answers offline — **negative** — the "biggest physical risk" of the wireless-AA port plan (`2026-12-16-wireless-aa-port-plan.md`, step 4 + risks) and the open end of the CP1.5 comparison's chip correction (`2026-12-16-wireless-aa-cp15-subaru.md` §6bis: "both support hostapd AP … verify the GR86 CSR chip's AP behavior on the bench"): **hostapd cannot run an AP on the GR86's CSR radio.** The bench test is settled before spending a bench session on it; what the port needs is a redesign, not a test.

## 1. hostapd/nl80211 has no driver to bind [V]

- The GR86's only radio driver is `lib/modules/denso/unifi_sdio.ko` (CSR UniFi over SDIO, ~914 KB). It contains **zero** cfg80211/nl80211/wiphy strings — it does not register with cfg80211, so `hostapd driver=nl80211` (as in the shipped `etc/hostapd/cplay-hostapd.conf`) has no driver to talk to.
- `CONFIG_CFG80211=m` and `mac80211.ko` ship, but `# CONFIG_MWIFIEX is not set` and no mwifiex module exists in the image. The nl80211-oriented plumbing (`wifi-setup.service`, `wifi-setup.conf` → `mwifiex_pcie`, `mlan0`→`wlan0` rename) targets a **Marvell** radio from Denso's unified codebase — compiled out on this build. `wlan0` never exists.
- **Correction to the §6bis inference:** "cfg80211/mac80211 present + cplay-hostapd.conf present ⇒ both support hostapd AP" does not hold — the presence of the cfg80211 *framework* is not a cfg80211 *driver*. Consequence: copying the CP1.5 hostapd configs/units (`aauto-hostapd.conf`, `aautowifi-hostapd.service`, `aautowifi-dhcpd.service`) onto the GR86 rootfs achieves nothing against this radio.

## 2. CSR AP mode exists only in proprietary userspace, at the cost of Bluetooth [V]

- The CSR chip's SoftAP lives in CSR's proprietary userspace stack (`csr_wifi_application`, SoftAP + NAT code present), not in the kernel driver.
- That stack is started **only** by the kenpro factory-maintenance scripts `kns_wifi*.sh`, and those first **kill the Bluetooth stack** (`proc_tel`) before reloading `unifi_sdio` — BT/WiFi contention on the single chip is resolved by exclusion, not coexistence.
- This also answers the supra-idrive6 open question (`2026-12-16-supra-idrive6.md`: "sustained AP operation coexisting with Bluetooth on one CSR chip needs independent confirmation"): the stock design's answer is **no coexistence** [V for the stock scripts; any non-stock coexistence scheme remains [GAP]].

## 3. No stock trigger starts any AP anyway [V]

- The only executable in the image referencing `cplay-hostapd`/`cplay-dhcpd` is Denso's factory `carplay-smoketest` (driven by `opt/platform/` smoketest scripts, nothing in the boot path). No systemd enablement link, socket, or D-Bus activation starts the AP services; no production binary (`carplay_ps`, `carplayd`, `libCarPlayServicesvcontainer.so`, `bluetoothd`, `connectmanager_ps`, `tcf_*`, `starlinkservice`) references them.
- The HMI Wi-Fi Hotspot UI ships (all languages, including the "Wi-Fi Hotspot is currently unavailable" failure string), but its backend component `telwifi` has **no binary, no systemd unit, and no IAS manifest** on this build — a name in the launcher startup lists only. (Matches §6bis: the GR86 wires `telwifi` at startup but the files were removed.)
- The active `etc/pfcfg/carplay.cfg` comments out the wireless extended features (`vocoderInfo`, "Required when accessory supports CarPlay over wireless"); CarPlay on this build is USB-only end to end, and no production binary implements the BT→AP credential handoff wireless CarPlay needs.

## 4. Consequence for the port plan

Port step 4 ("hostapd brings up `AAUTO-WiFi` on the GR86's CSR chip via nl80211 — risk point, bench test") is **answered offline: it fails by construction.** A working AP on the GR86 radio requires a **CSR-SoftAP-based redesign** of the port: drive `csr_wifi_application` (the `kns_wifi1.sh` sequence: kill `proc_tel`, reload `unifi_sdio`, start the CSR stack) and accept losing Bluetooth while the AP is up — which also breaks the port's own RFCOMM-over-Bluetooth pairing flow, so the pairing leg would need rework too. The CSR stack's config surface (SSID/passphrase/channel control outside the kenpro scripts) is unmapped [GAP]. Bench time is better spent characterizing that stack than re-testing nl80211.

Cross-references: `2026-12-16-wireless-aa-port-plan.md` (step 4, risks), `2026-12-16-wireless-aa-cp15-subaru.md` (§6bis chip correction, telwifi wiring), `2026-12-16-supra-idrive6.md` (BT/AP coexistence question).
