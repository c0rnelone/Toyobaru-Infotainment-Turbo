# kenpro / CSR WiFi path — reverse-engineered on the v14 rootfs (2026-12-18)

| Unit | GR86 HU (TG7CMM130-680) |
| Firmware | v14 EU rootfs |
| Region | EU |
| Date | 2026-12-18 |
| Sources | Rootfs binaries/scripts: `unifi_sdio.ko`, `unifi_sdio_load.sh`+`.service`, `judge_kenpro.sh`, `kns_wifi*.sh`, `hostapd`, service units |
| Method | String scan, script read, symbol/protocol inventory |

Input for the wireless-AA pivot decision (workstream B). Everything below is
verified against the v14 rootfs (`/usr/bin`, `/lib/modules/denso`, `/lib/systemd/system`,
`/usr/etc/prcm`) — binary evidence, no speculation.

## The kenpro gate is one bit of the EXFM shared memory

Both `judge_kenpro.sh` and `unifi_sdio_load.sh` compute the boot factor identically:

```
IVE_NOTIFY_INFO = byte 0 of /dev/shm/exfm_shm_001   (od -t u1, the 15-byte EXFM shm)
kenpro_bit = (IVE_NOTIFY_INFO / 2) % 2              # == bit 1 of that byte
```

- `kenpro_bit == 1` → "ken pro mode" (production-test profile).
- **This is the same `exfm_shm_001` the dump/flash hook already interacts with** — the
  flag is writable by anyone who can write that shm byte (exit code of the judge = the bit).

## The CSR radio is a Synergy combo chip; WiFi has NO cfg80211

- `lib/modules/denso/unifi_sdio.ko` — CSR UniFi SDIO driver. **Zero `cfg80211` strings**
  (verified by string scan) → hostapd (which ships with nl80211 support, 457 hits in the
  binary) **cannot bind it**. Confirms PR #55's `csr-wifi-ap-reality-gr86` [V].
- Module parameters: `kenpro_mode`, `run_bh_once`, `sdio_byte_mode`, `sdio_clock`,
  `buswidth`. Control API in the driver: `CsrWifiRouterCtrl*` (CSR's proprietary
  "router" protocol — no netlink/genl standard interface found).
- `unifi_sdio_load.service`: writes `1 > /sys/module/slab/parameters/csr_reserved_alloc_available`,
  then runs `unifi_sdio_load.sh` as `ivilinux` with `CAP_SYSLOG CAP_KILL CAP_SYS_ADMIN
  CAP_SYS_MODULE CAP_DAC_OVERRIDE`.
- `unifi_sdio_load.sh`: same kenpro-bit check → `/sbin/modprobe unifi_sdio kenpro_mode=$KENPRO_BIT`.
- Firmware: `CSR_4422666C_subsys*.hcf` (Synergy combo images; `subsys1_config3` symlinks
  to `/data/tel/` — **the config lives under the telematics data dir**) and
  `lib/firmware/ptest_unifi_93xx_a07_ptdl.xbv` (production-test download image).

## What the kenpro WiFi flow actually does (`kns_wifi.sh`)

```sh
kill -9 <proc_tel pid>                 # kills the telematics/BT daemon
echo 0 > /sys/class/gpio/gpio434       # CSR chip disable
modprobe -r unifi_sdio                 # unload WiFi driver
./hydra-synergy-reload-modules -p /dev/ttyS1 -b 921600   # reload chip firmware VIA THE BT UART
modprobe unifi_sdio                    # WiFi driver back, chip now in test firmware
echo 1 > gpio434; echo 0; echo 1       # reset dance
./csr_wifi_application --wifi-on --wifi-address 00:02:5b:77:88:99 &
./kns_wifi                             # production-test tool
```

Mechanically verified consequences:

1. **Bluetooth dies by design, not by accident**: the chip is a BT+WiFi combo; the
   kenpro flow re-flashes/reloads the whole Synergy chip **through the BT UART**
   (`/dev/ttyS1` @ 921600 baud, `hydra-synergy-reload-modules`) after killing
   `proc_tel` (the telematics daemon that owns that UART). BT and the kenpro WiFi
   test mode are mutually exclusive on this hardware.
2. **`csr_wifi_application` and `hydra-synergy-reload-modules` are NOT in the rootfs** —
   `kns_wifi.sh` invokes them with `./` (relative), and no `/usr/bin`/`/libexec` copy
   exists. Only the kernel driver, the loader script and the firmware images ship.
   The userspace CSR control tooling is production-line material.
3. The related QNX-transport modules exist (`hydra_sdio.ko`, `hydra_core.ko`,
   `hydra_proxy.ko` + `hydra_*_load.service` units) — the BT/Synergy side of the same chip.

## Consequences for wireless AA (workstream B)

- hostapd/nl80211 path: **dead** [V — our binary evidence, agreeing with PR #55].
- kenpro path: **research-grade only** — it is a production-test mode that swaps the
  chip into test firmware and is *defined* by killing BT; the userspace to drive it is
  absent from the consumer rootfs. Wireless AA needs BT pairing + WiFi/AP
  simultaneously, which this flow structurally cannot provide.
- Remaining theoretical route: speak CSR's proprietary `CsrWifiRouterCtrl` protocol from
  a custom daemon (the driver exports the API) to attempt SoftAP on the WiFi side while
  BT stays up — unproven, and the AP capability of the shipped firmware is unknown
  [GAP]. Practical pivot options remain (a) wired AA only on this radio, or (b) external
  bridge hardware.
