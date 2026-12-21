# Linux-side storage map and the live-door route — desk findings

**Context:** owner question (2026-12-20): can the access work stay Linux-side — "leave the door
open on Linux" — and is a Linux-only dump enough? Desk RE against the extracted US v14 Linux
rootfs corpus. No bench, no unit touched, nothing flashed.
**Date:** 2026-12-20
**Method:** offline inspection of the v14 Linux rootfs (`blockmount_*.sh`, `ifup_debug.sh`,
`judge_kenpro.sh`, stock `sshd_config`, udev rules) + cross-reference with the live-image-path
review (`docs/reviews/Toyobaru-live-image-path-review-ddec91e.md`) and the stock guest-config
notes.
**Legend:** `[V]` verified against corpus artifacts · `[I]` inference · `[GAP]` needs VM/bench or
the EU corpus.

---

## 1. What the Linux guest sees of storage [V]

The Linux guest does **not** see the raw eMMC. The hypervisor presents individual partitions as
virtio block devices; the rootfs scripts map them:

| Device | Mount / use | Source |
|---|---|---|
| `/dev/vdd` | `/data` (ext4 rw) | `blockmount_data.sh` |
| `/dev/vdf` | `/log` (ext4 rw; also the kdump `dump_device`) | `blockmount_log.sh`, `kdump.service` |
| `/dev/vde` | `/pdm` (ext4 rw, journal) | `blockmount_pdm.sh` |
| `/dev/vdc` | `/usr/etc/audio/gracenote` (ext4 ro) | `blockmount_gracenote.sh` |
| `/dev/vdh` | ramdisk mount (ext4 ro) | `mount-ramdisk.sh` |
| `/dev/vdg` | SDC mount point (SDC-key install) | `blockmount_sdc.sh` |
| rootfs | `/` | kernel cmdline supplied by the QNX side; exact device not visible offline [GAP] |

- The **USB host controller belongs to the Linux guest** [V — review `ddec91e` / stock guest
  config]; removable media mounts via udev (`20-auto-mnt-usb.rules` → `mount_chk.sh` →
  `/media/usb-*`) [V — appdoor design doc]. `mmcblk2` appears only as an example of removable
  device naming in `mount_chk.sh` comments — it is not the eMMC [V].
- The QRFS/QNX side and the raw eMMC stay outside the Linux guest's view — consistent with review
  `ddec91e`: the production hypervisor image owns the eMMC driver and block copier, while the
  guest configuration lists individual Linux partitions (backup-data, application, logging, root
  filesystem) and assigns USB to Linux.
- **Consequence — Linux-side dump:** feasible bit-exact from a Linux root shell: `dd` the virtio
  partitions (rootfs ≈ 3.5 GB; plus `/data`, `/log`, `/pdm` as needed) to a USB stick on the HU —
  or to storage exported by the trigger device over the same USB connection. A **full-eMMC dump
  is not reachable from Linux**; that remains the QNX-side domain (update hook, FHI-sd service
  image, or physical acquisition) [V review `ddec91e`].

## 2. The door is entirely Linux-side [V]

- `ifup_debug.sh` (DENSO, 2015) brings up `eth_debug`; it calls `judge_kenpro.sh`, which reads
  the kenpro boot factor from the exfm shared-memory segment `/dev/shm/exfm_shm_001` (exactly
  15 bytes; the od field chars 8–11 = **byte 0**; `KENPRO_BIT = (byte0/2) % 2` — empirically
  `byte0 ∈ {2,3,6,7,…}` → gate 1; retried up to ~30 s when missing/invalid). The factor value
  is written by the QNX side; the consumer is a Linux script [V]. The shm *file* is recreated
  at boot by the guest's own `exfm` service [V — VM dry-run 2026-12-20: file present after a
  full reboot, `exfm` is a boot service]; who writes byte 0 on a real unit stays [GAP].
- `ifup_debug_monitor.service` / `ifup_debug_monitor.sh` supervise the interface [V].
- Naming/trigger: `60-persistent-net-kp.rules` renames a USB netdev matching `KERNEL=="eth*"`
  to `eth_debug` and runs `ifup_debug.sh` — CDC-NCM gadgets enumerate as `usb0` and do
  **not** match (an r8152/asix dongle presents `eth0` and does) [V] — this confirms the
  roadmap §K car-probe naming failure at the rule level. (The `remove` rule references
  `/etc/udev/scripts/ifup_debug.sh`, which does not exist in the corpus — stock quirk.)
- sshd is **socket-activated**: `sshd.socket` carries `ListenStream=0.0.0.0:5657` [V] — the
  port question is settled (the `#Port 22` comment in `sshd_config` is irrelevant). The
  `adit-service` account exists in `/etc/passwd` [V]; stock `sshd_config`: `PermitRootLogin no`,
  `AuthorizedKeysFile .ssh/authorized_keys` already configured [V].
- Edge case: `ifup_debug.sh` suppresses `eth_debug` while `/tmp/exfm_all_data_clear_retry`
  exists ("All delete retry" boot mode) [V].

## 3. The live-door route (no flash) [I]

- The Linux rootfs is ext4 **read-write with no verity**, and the hypervisor does not checksum
  it — "the mod persists (rw ext4, no verity, hv never checks the rootfs)" (SSH path doc, [V]
  there).
- [I] A root shell on Linux can therefore patch the door components **live**: `judge_kenpro.sh`
  final line → `exit 1` (the same edit the package route uses), `adit-service` `authorized_keys`,
  and — if the stock firewall policy blocks it — a small unit re-inserting an ACCEPT rule for
  TCP/5657 at a ~15 s period (the pattern the external source uses against the libiptc blob).
  Nothing reverts these edits, so they persist across power cycles.
- [V — VM dry-run 2026-12-20] The live patch is confirmed in VM: a full guest reboot keeps the
  judge patch (forces exit 1 even with the boot factor off), the `authorized_keys` (600,
  adit-ser) and `sshd.socket`; the socket-activated sshd accepts key login on :5657 as
  `adit-service` (uid 6498; password auth off). Two corrections to the desk picture:
  (a) the stock image does not ship `/var/run/sshd` and sshd treats its absence as fatal —
  `mkdir -p /var/run/sshd` is a required kit step; (b) iptables rules are **not** persistent
  (kernel memory only: baseline 17 rules back after reboot, chain and DNATs gone, ifup did
  not run at boot) — the door rules need an ifup execution event (udev/gadget/monitor); the
  patched gate makes every such run pass. Also: `ifup add` does not return on an
  interface-less VM after installing the rules (hangs at interface configuration — run under
  `timeout`; real-unit behavior is a bench item).
- [I] While no package is flashed, the §7 dump-first golden rule is **not triggered**: the live
  door is a reversible file-level change, and the Linux partition dump (§1) is the experiment
  safety net (rollback = `dd` back), not a flash prerequisite.
- [GAP] What would erase the door: an official/custom update rewriting the LRFS → that is
  roadmap §L (update resilience). Update-resistant delivery remains the §J bake route (flash +
  full dump per §7).
- [V] The firewall is **not a separate barrier**: stock `ifup_debug.sh` itself installs the
  door rules when the gate passes — ICMP ACCEPT, TCP/5657 `--syn` limit 1/m burst 8, DLT 3490,
  SPM 7681/7682, ESTABLISHED,RELATED on `eth_debug`, plus DNATs to the hosted hypervisor
  (172.16.22.2: 5656→SSH, 3491→DLT, 10000–10005 gdb, 8000 Momentics) and configures
  `eth_debug` 192.168.3.55/24 + `eth_exter` 172.16.22.3/24. The gate is the only barrier.
  **VM-verified (2026-12-20 dry-run, stock scripts + patched gate):** +7 INPUT rules (17→24),
  chain `ETH_DBG_I` created but empty (0 references — the rules live in INPUT, not the chain),
  all four DNATs present in nat PREROUTING, `ip_forward=1`, re-run guard idempotent
  (`Chain already exists` + kmsg `packetfilter is already created`, no duplication).
  - [GAP] libiptc blob ordering at boot: if `tcf_network_manager` reloads after `ifup_debug`
    ran, the rules could be flushed — test in VM (runbook phase 3); if confirmed, the ~15 s
    re-insert unit pattern (external source) applies.
  - [GAP] **Hypervisor-side exposure:** the DNAT map means an open door potentially exposes
    QNX/hypervisor services (ssh via 5656→22, DLT, gdb, Momentics). Whether the hosted
    hypervisor runs an accepting sshd is a bench/RE question; if it works, QNX-side RE — and
    possibly a full-eMMC dump path — would not need a separate QNX-side route.
- [GAP] **EU applicability:** all observed door/exploit data is USDM `TG1CMM`; our unit is EU
  `TG7CMM130-680`. Verify the same scripts, gates and stack in the EU corpus before any bench
  work.

## 4. What this changes in the plan [I]

- If the live door is confirmed in VM/bench, the MSOC/bake route (flash + full dump + brick risk)
  becomes **optional/deferrable**: live door for development and bench work; bake only if
  update-resistance (§L) is ever required.
- Recommended order: VM prototype of the live patch (roadmap §K step 1) → bench unit → car.
  Own vehicle only, parked; §7 applies to any flash.

## 5. Feeds

- Roadmap §K (debug-access-door workstream, PR #94): gate-bypass details + firewall/port open
  items.
- Access living doc (`docs/access/README.md`, PR #96): integrate this note into the evidence log
  once that section lands on main.
- Prototype kit: `tools/vm-door-kit/` (live-door patch, exfm injector, phased VM runbook,
  dump/restore rehearsal) — **VM dry-run completed 2026-12-20: all phases executed; results,
  the kit verification fix, and the serial-harness lessons live in the runbook.**
