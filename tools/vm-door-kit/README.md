# VM door kit — live-door prototype + dump rehearsal

Guest-side scripts and a runbook for prototyping the **live-door route** (see
`docs/access/2026-12-20-linux-storage-map-and-live-door.md`) and rehearsing the **Linux
partition dump/restore**, on a VM that boots the real v14 Linux guest — before any bench work.

**Status: desk kit — pending first VM run.** Every fact marked [V] was verified against the
extracted v14 rootfs corpus. Nothing in this kit has been run on a unit yet.

## Files

| File | Purpose |
|---|---|
| `patch-live-door.sh` | Applies the live-door patch: kenpro gate → always pass, sshd hardening, `adit-service` `authorized_keys`. Offline (`--rootfs DIR`) or live (`--live`) mode, with backups + rollback. |
| `exfm-inject.sh` | Writes the 15-byte exfm boot factor (`/dev/shm/exfm_shm_001`) for gate testing: `on` (byte0=2 → `KENPRO_BIT=1`), `off` (byte0=0), `status` (runs the stock judge pipeline). VM/testing only — on a real unit the QNX side owns this shm. |
| `runbook-live-door.md` | Phased VM test plan: gate logic → patch → door mechanics (iptables without USB) → sshd → persistence → dump rehearsal. |
| `dump-rehearse.sh` | Partition dump + sha256 manifest + restore-back rehearsal (real devices or loop-backed images). |

## Prerequisites

- A VM booting the real v14 Linux rootfs, with a root shell (serial). Two flavors observed:
  - Bare QEMU: `-kernel <NAVIHVOS bzImage> -drive <rootfs>,if=virtio -append "root=/dev/vda rw"`, serial on TCP.
  - 68RG-based `headunit-emu`: root + 7 virtio partition drives (vda–vdh), serial unix socket, `virtionet=…eth_inter…` on the cmdline.
- POSIX sh + coreutils on the guest (dd, sha256sum, od, awk, sed -i). No other dependencies.

## Safety

- VM only until bench sign-off. On a real unit: own vehicle, parked. The §7 rules apply to any
  flash — **this kit never flashes**.
- The patch is reversible: originals are backed up under
  `<root>/var/backups/live-door-<timestamp>/` before any edit; rollback = copy them back.
- Never touched by this kit: the sshd socket (:5657), the stock `ifup_debug.sh` iptables logic,
  the QRFS/QNX side, the libiptc firewall blob, `PermitRootLogin`.

## Mapping to the goals

- **Persistent install method:** the live door = access that survives power cycles **without
  flashing**; the installer flow (appdoor) builds on top of it.
- **Custom apps:** the door gives the deploy path (stick → install). App build toolchain:
  `tools/air-template` (needs AIR SDK 32 + JDK ≥ 11; `AMXMLC=/path/to/amxmlc sh build.sh`).
- **Wireless AA:** door/VM covers HU-side logic; real radios and phone = bench.
