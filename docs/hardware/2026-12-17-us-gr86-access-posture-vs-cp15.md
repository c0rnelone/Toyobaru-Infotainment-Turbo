# GR86 US build access-posture differences vs CP1.5 (platform-defect documentation)

> **Review correction.** The USB netdevice naming rule and address setup are separate. See the [US v14 Ethernet interface evidence](2026-12-18-us-v14-ethernet-interfaces.md) for driver coverage and bench limitations.

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** `TG1CMM160-980` (US v14) · **Region:** US
**Date:** 2026-12-17
**Sources:** US v14 Linux rootfs full listing (19,408 entries with mode/uid/gid), all 45 systemd enablement links, all 220 unit files, `sshd_config`/`passwd`/`shadow`/`/etc/shells`, sshd binary, root-run service scripts, udev rules, `ifup_debug.sh`/`judge_kenpro.sh`/`exfm`, hostapd/dhcpd configs, IAS component manifests and launcher configs; disassembly-level string/import sweeps of the CarPlay and Wi-Fi stacks.
**Method:** offline static analysis of the US v14 update-package carve; nothing booted, flashed, or modified. Defensive framing: this doc records **stock-platform defects and dead ends**, not an exploit guide.
**Convention:** **[V]** verified directly (files/symbols/strings/config) · **[I]** inference · **[GAP]** no evidence yet.

Corrects and extends the CP1.5-based access picture in `2026-12-13-iap2-interface-behaviour.md` §6 for the GR86 US build: the serial root console **ships disabled**, the image has **no PAM at all**, sshd :5657 offers an empty-password account, world-writable service scripts and CA stores form a configuration-level privilege-escalation chain, the debug Ethernet profile is gated on the factory kenpro boot factor, and the CarPlay-WiFi AP never starts.

## 1. Serial root console ships DISABLED — correction to the CP1.5 autologin assumption [V]

The CP1.5 doc (`2026-12-13-iap2-interface-behaviour.md` §6) describes `serial-getty-ttySC0.service` (`agetty --autologin root`) as a factory-open root shell on the UART. On the GR86 US build that service exists in `/lib/systemd/system/` but is **not linked into any boot target**:

- All 45 wants/requires enablement links in the image were enumerated: no link for `serial-getty-ttySC0.service`, none for the `ttySC0.service` driver loader (`modprobe sc16is7xx`), none for `tty-console.service` (the second direct root bash console), none for emergency/rescue. The preset file explicitly disables `console-getty`/`console-shell`/`debug-shell`. [V]
- The guest cmdline (carved NAVIHVOS `linux.config_1`) has **no `console=` token**, and the emulated 8250 COM1 is wired to `/dev/null` (`vdev ser8250 hostdev >/dev/null`). The kernel has `CONFIG_SERIAL_SC16IS7XX=m` but nothing loads it at boot. [V]
- On the QNX side the physical UART is a bridge, not a login: basefs runs `devc-serpci` → `xm_uartbridge`; the production QNX image has no shell, getty, or console login. [V]

**Correction:** the passwordless serial root shell is an install-time option (add one wants symlink in a modified rootfs), not a door the factory leaves open on this build. The CP1.5 §6 text remains valid for CP1.5; it does not transfer to the GR86 US build. (Cross-reference: this section corrects `2026-12-13-iap2-interface-behaviour.md` §6 for this platform.)

## 2. No PAM in the image; sshd :5657 with an empty-password account [V]

- **No PAM at all:** zero `pam.d`, zero `libpam`, zero `pam_*.so` in the 19,408-entry rootfs listing. sshd (OpenSSH 7.3p1) authenticates directly against `/etc/shadow`. [V]
- `sshd.socket` (`ListenStream=0.0.0.0:5657`) is enabled; `sshd_config` has `PermitEmptyPasswords yes`, `PermitRootLogin no`, `UsePAM` absent. Account `adit-service` (uid 6498) has an **empty shadow field** and `/bin/bash` (present, executable); group membership steers it to the nosuid busybox; no sudo/pkexec exists. [V]
- Residual runtime gates [GAP]: whether the CarPlay-WiFi AP is ever up with a known passphrase (§5 says it is not, on stock), and whether OpenSSH 7.3p1's `valid_shell()` rejects `/bin/bash` given `/etc/shells` lists only `/bin/sh` — one bench `ssh -p 5657` attempt decides.
- Network posture: the shipped hostapd config has **no `ap_isolate`** (client-to-client allowed), iptables installs NAT only with INPUT default ACCEPT, so sshd is reachable from any associated Wi-Fi client and from the inter-VM link. [V]

## 3. World-writable service scripts and CA stores: a configuration-level privesc chain [V/I]

- `/usr/etc/starlinkservice/init_ssl_cert.sh` is mode **777 inside the rootfs** and runs as `ExecStartPre` of `starlinkservice.service`, which executes as `User=ivilinux` with `AmbientCapabilities` including **CAP_SYS_ADMIN** and `Restart=always`. Any local user appends a payload; at the next service start it runs as ivilinux+CAP_SYS_ADMIN. [V for modes/units]
- The same ivilinux+CAP_SYS_ADMIN pattern repeats for `dlt-daemon`, `dlt-system`, `pdmd`, and `weston`. [V]
- `/data` is mode **777** on the rootfs (persistent app-data partition, `chmod 757` fallback in the mount script; `/pdm` likewise). `/usr/etc/smartaccess/**` is world-writable, including the SDL HMI content and **both TLS root-CA stores (`ssl/root_cert/`, `ssl/verify_cert/`, `cacert.pem` 777)** — local users can inject rogue root CAs and replace HTML/JS executed by the browser/SDL runtime. [V]
- Terminal step [I]: CAP_SYS_ADMIN as a non-root user on a DAC-only 4.9 kernel yields root by a standard, well-documented technique (bind-mount prepared passwd/shadow over `/etc`, then `su` — SUID `su.shadow` exists). Kernel-CVE privesc is possible in principle (4.9.52, no LSM) but unnecessary: the config path is deterministic.
- SUID surface is thin: exactly two SUID-root binaries (`su.shadow`, group-gated `pppd`); neither helps `adit-service` directly. [V]

## 4. eth_debug wired debug network — fully plumbed, gated on the kenpro boot factor [V/I]

- Any USB-attached `eth*` adapter is renamed `eth_debug` by udev (`60-persistent-net-kp.rules`) and triggers `ifup_debug.sh`; the ASIX driver loads at boot. [V]
- `ifup_debug.sh` gates everything on `judge_kenpro.sh`. **Only if the kenpro (factory inspection-program) bit is set:** `eth_debug` gets 192.168.3.55/24, iptables accepts Linux ssh :5657 + DLT :3490, and DNAT forwards 5656→QNX-hv ssh, 3491→hv DLT, 8000→hv qconn, 10000–10005→gdb. **If not kenpro: no IP, no rules — nothing happens.** [V]
- The kenpro bit is read from exfm shared memory (`/dev/shm/exfm_shm_001`); `exfm` writes it from a **UART `Boot_Info` exchange with the QNX/vehicle side** — it is not settable from the HMI [V for mechanism; I that it is not owner-settable without dealer-diag/bootloader-level access].
- So a USB-Ethernet dongle in the car USB port is renamed and then inert in normal boot. The QNX pf.conf allowance for 192.168.3.0/24 onto ssh/DLT/qconn ports is real but unreachable until the gate is satisfied. [V]

## 5. CarPlay-WiFi AP never starts on stock [V]

Two independent dead ends (full analysis: `../wireless-aa/2026-12-17-csr-wifi-ap-reality-gr86.md`):

- **No trigger:** the only executable referencing `cplay-hostapd`/`cplay-dhcpd` is Denso's factory `carplay-smoketest`; no systemd link, socket, D-Bus activation, IAS manifest, or production binary starts the AP services. The HMI Wi-Fi Hotspot UI's backend component `telwifi` has no binary, unit, or manifest on this build. [V]
- **No radio:** hostapd `driver=nl80211` cannot bind `unifi_sdio.ko` (zero cfg80211/nl80211 strings; `CONFIG_MWIFIEX is not set`). The CSR chip's SoftAP exists only in CSR's proprietary userspace, started only by the kenpro `kns_wifi*.sh` scripts at the cost of Bluetooth. [V]

Defensive consequence: if a `CarPlay-WiFi` AP is ever observed broadcasting from a stock unit, treat it as a tamper indicator — stock firmware has no code path that starts it.

## 6. Platform-defect summary (defensive)

Recorded as stock-platform exposures, reachable at most from someone who can join the Wi-Fi AP or attach to the guest: unfirewalled empty-password sshd (:5657), world-writable service scripts and TLS CA stores feeding CAP_SYS_ADMIN services, world-writable persistent partitions, and a debug network one boot-factor byte away from full ssh/qconn/gdb forwarding. Owner-side mitigations: keep any AP passphrase non-default, treat USB "activation" gadgets as untrusted, and prefer installs that tighten (not replicate) these permissions.

Cross-references: `2026-12-13-iap2-interface-behaviour.md` §6 (corrected, §1 above), `../wireless-aa/2026-12-17-csr-wifi-ap-reality-gr86.md` (§5 detail), `../architecture/2026-12-17-hv-udp-control-plane.md` (guest→hv exposure), `../updater/2026-12-17-us-tg1cmm-v14-updater-gate-parity.md` (the updater path that remains the only stock install vector).
