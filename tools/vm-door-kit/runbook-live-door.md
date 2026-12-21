# Runbook — live-door prototype in VM

Phased test plan for the live-door route (`docs/access/2026-12-20-linux-storage-map-and-live-door.md`).
Run everything **as root inside the guest** (serial console). VM flavors: bare QEMU (rootfs on
vda, serial TCP) or 68RG-based `headunit-emu` (root + vdb–vdh partition drives, serial unix
socket). Phases 1–3 and 6 work in either; phases 4–5 depend on VM networking.

Record results in the evidence log of `docs/access/README.md` when done (that integration lands
with PR #96 / a follow-up).

---

## Phase 0 — prerequisites

- [ ] Guest boots to a root shell on the real v14 rootfs.
- [ ] `od`, `sha256sum`, `awk`, `sed -i`, `dd` present (coreutils).
- [ ] Kit files copied into the guest (e.g. `/root/vm-door-kit/`).
- [ ] Baseline snapshot: `patch-live-door.sh --verify-only --rootfs /` (or run the equivalents
      live) and save the output — this is the "before" state.

## Phase 1 — gate logic against STOCK scripts (no patching yet)

1. `exfm-inject.sh off` → expect `KENPRO_BIT=0`, `judge_kenpro.sh exit=0`.
2. `exfm-inject.sh on` → expect `KENPRO_BIT=1`, `judge_kenpro.sh exit=1`.
3. Malformed size: truncate the shm to 14 bytes → expect the retry path (~30 s) then exit 0,
   with `unkwon data format` messages. (Confirms the 15-byte contract.)
4. `exfm-inject.sh status` with the file removed → expect the "(no shm present ...)" note.

**Pass criteria:** bit derivation matches `byte0 ∈ {2,3,6,7,…} → 1` empirically.

## Phase 2 — apply the patch

- Offline (rootfs image mounted): `patch-live-door.sh --rootfs /mnt/guest --pubkey <test key>`
- Live (running guest): `patch-live-door.sh --live --pubkey <test key>`
- Then `patch-live-door.sh --verify-only` (live) or re-run offline → expect: judge final line
  `exit 1`, `PasswordAuthentication no`, authorized_keys present.
- Check the backup dir was created and holds the originals.

## Phase 3 — door mechanics WITHOUT a USB adapter

The stock `ifup_debug.sh add` needs an `eth_debug` interface; simulate it:

1. `ip link add eth_debug type dummy && ip link set eth_debug up` (if the kernel module allows;
   fallback: any placeholder interface renamed to eth_debug). **2026-12-20 dry-run:** the v14
   guest kernel has no `dummy` module — and it is not needed: the stock script installs its
   rules *before* touching interfaces, so the rule installation can be tested without any
   placeholder. Run `ifup add` under `timeout` (it does not return on an interface-less VM).
2. `/bin/sh /usr/bin/ifup_debug.sh add`
3. Verify iptables state:
   - `iptables -L INPUT -n -v` contains the eth_debug rules: ICMP ACCEPT, TCP/5657 --syn
     limit 1/m burst 8 ACCEPT, DLT 3490, SPM 7681/7682, ESTABLISHED,RELATED.
   - `iptables -t nat -L PREROUTING -n` contains the DNATs to 172.16.22.2 (5656→22, 3491→3490,
     10000:10005, 8000).
   - `iptables -N` listing shows chain `ETH_DBG_I`.
   - `cat /proc/sys/net/ipv4/ip_forward` = 1.
4. `ifconfig eth_debug` / `ip addr show eth_debug` → 192.168.3.55/24 attempted (netdev_manager
   may fail on a dummy interface — that is OK; we test the rule installation, not the link).
5. Cleanup: `iptables -F INPUT` is NOT acceptable on a live unit — in VM only, or restore the
   guest. Note: `ifup_debug.sh remove` does not delete the rules (stock behavior — the remove
   branch only logs).

**Pass criteria:** all stock rules install when the gate passes (patched), and do NOT install
when it fails (test both with `exfm-inject` before/after patch understanding — after the patch
the gate always passes, so test the failing path pre-patch).

## Phase 4 — sshd (socket-activated, :5657)

0. `mkdir -p /var/run/sshd && chmod 755 /var/run/sshd` — **required**: the stock image does
   not ship the privilege-separation directory and `sshd` treats its absence as fatal
   (`sshd -t` fails; per-connection daemons would not start). [V 2026-12-20 VM]
1. `systemctl status sshd.socket` → listening on 0.0.0.0:5657.
2. From the VM host: TCP connect to the guest's :5657 (user-mode networking: add
   `-netdev user,hostfwd=tcp::5657-:5657`; headunit-emu flavor: depends on its netdev setup).
3. `ssh -p 5657 adit-service@<guest>` with the test key → expect key auth OK, password auth
   refused, root login refused (`PermitRootLogin no` untouched).
4. Check `journalctl -u sshd*` / auth logs for the session.

## Phase 5 — persistence across reboot

1. Reboot the guest.
2. Re-verify: judge final line, authorized_keys perms/owner, sshd socket on :5657.
3. Expect: patch survives (ext4 rw, no verity — [V] corpus claim; this phase is its VM test).
4. Expect: exfm injection does NOT survive a real-unit reboot (QNX side owns the shm) — in VM
   the shm may or may not persist; either way the patched gate no longer depends on it.

## Phase 6 — dump/restore rehearsal

1. Pick sources: real partition devices (`--devices "vda vdb ..."`) or loop images
   (`--loops img1.img,img2.img`).
2. `dump-rehearse.sh --dest /tmp/dump-test --devices "..."` → manifest + hashes.
3. `dump-rehearse.sh --restore --dest /tmp/dump-test --devices "..." --force` → re-hash compare
   all OK.
4. Time it: report throughput (dd bs=1M) — extrapolate to the real USB-Ethernet path
   (~10–40 MB/s expected) for the bench plan.

## Phase 7 — record

Paste into the evidence log: phase results, iptables dumps, timings, surprises. Open questions
that this runbook feeds back into the notes: libiptc blob ordering vs ifup_debug rules at boot
(the ~15 s re-insert pattern may still be needed on a real unit), hypervisor DNAT targets
(172.16.22.2 sshd presence — VM has no QNX side), udev CDC-NCM naming if a usb0 gadget is used.

---

## Dry-run results — 2026-12-20 (VM appdoor, v14 rootfs `vmtest_rfs.img`)

All phases executed end-to-end on the bare-QEMU flavor (rootfs vda, serial TCP 4444).
Summary; details per phase below.

- **Phase 1 — 5/5.** off → `KENPRO_BIT=0`, judge exit 0 (`not ken pro mode.`); on (byte0=2) →
  `KENPRO_BIT=1`, judge exit 1 (`ken pro mode!`); malformed 14 B → ~34 retries of
  `unkwon data format` (stock typo) over ~30 s → exit 0; reset off; negative pre-patch:
  `ifup_debug.sh add` with gate closed installed nothing (no `ETH_DBG_I`, INPUT 17→17).
- **Phase 2 — kit bug found and fixed.** The stock judge ends with a trailing blank line, so
  `tail -1` returns an empty last line and the old `tail -1`-based verification failed
  *after* a successful `sed` (and aborted edits 2–4). Fixed to content-based verification
  (`exit ${KENPRO_BIT}` gone + `^exit 1$` present) and a proper idempotent re-run branch.
  Also: `sshd -t` is fatal without `/var/run/sshd` — the stock image does not ship it;
  `mkdir -p /var/run/sshd` (755) is required before the first connection (see phase 4).
  Re-run applied: judge (already-patched branch), `PasswordAuthentication no`,
  authorized_keys for `adit-service` (uid 6498, home `/home/adit-service`, 700/600),
  udev skipped. Backups mirror the tree under `/var/backups/live-door-<UTC ts>/`.
- **Phase 3 — positive + guard pass, with findings.** Patched gate → stock `ifup_debug.sh add`
  installed: **+7 INPUT rules (17→24)**, chain `ETH_DBG_I` created **empty (0 references)** —
  the rules live in INPUT, not in the chain [V]; **4 DNATs in nat PREROUTING** (5656→22,
  3491→3490, 10000:10005, 8000 → 172.16.22.2) exactly as documented; `ip_forward=1`.
  Re-run guard: `Chain already exists` + kmsg `[ifup_debug] packetfilter is already created`,
  no duplication. Findings: (a) the `dummy` kernel module is absent from the v14 guest kernel
  (4.9.52-i915-gvt_qnx) — and not needed, rules install without the interface; (b) **`ifup
  add` does not return on an interface-less VM** (hangs after the netdev errors, even with
  stdin redirected) — run it under `timeout` or in background; Ctrl-C recovers the shell;
  on a real unit (interfaces present) the behavior is a bench question.
- **Phase 4 — 8/8.** `sshd.socket` active, `0.0.0.0:5657` LISTEN; host keys present
  (dsa/ecdsa/ed25519/rsa); loopback key login → `SSH_OK`, `uid=6498(adit-service)` with
  groups `systemd-journal, shell, media, mnt-suid, busynosuid, dlt` [V — the service account
  already holds media/DLT-adjacent capabilities]; no-key attempt → `Permission denied
  (publickey)` (password auth off confirmed). Prerequisite: `mkdir /var/run/sshd` (phase 2).
- **Phase 6 — 4/4.** Loop images 4+2 MB dumped (6,291,456 B + sha256 manifest) → 64 kB
  urandom corruption of t1 → restore (3 s grace, `ctrl-c to abort`) → re-verify `OK`/`OK` →
  cleanup. The dump/restore toolchain works in the guest as-is.
- **Phase 5 — persistence confirmed.** `systemctl reboot` → qemu (`-no-reboot`) exited after
  94 s (slow systemd shutdown: DLT flush et al.) → relaunch from the reconstructed cmdline
  (new pid) → boot finished in 23.3 s, serial prompt back at ~5 s (`serial-shell.service`,
  `Restart=always`). Survived: judge `exit 1` — functional proof: judge exits 1 even with
  inject OFF (byte0=0); authorized_keys (600, adit-ser); `sshd.socket` active. **The exfm shm
  is recreated at boot by the guest's own `exfm` service** [V] — the file is a Linux-side
  artifact; on a real unit who writes byte 0 remains [GAP]. **iptables does not persist**:
  INPUT back to 17, chain gone, DNATs gone, kmsg empty (ifup did not run at boot) → the door
  rules need an ifup execution event (udev/monitor/gadget); the patched judge then makes the
  gate pass on every invocation. Boot failed units (8, all VM artifacts — no real hardware):
  audio-setup-virtio, dwc3-setup, early-devices-setup, heartbeat_load, jhi-dal-vm-reset,
  kdump, usb-setup, weston (IVI shell — no display in VM).

### Harness lessons (serial-driven guest)

- Commands that spawn children need `< /dev/null` when driven over serial, or they consume
  the queued lines (the tty echoes them; the shell never runs them).
- No unquoted parentheses in `echo` strings sent to the guest sh — a parse error kills the
  whole line (cost two measurements in this run).
- `stty -echo` first to cut echo noise; the tty input buffer is lost when the serial client
  disconnects (qemu chardev), so keep one connection per batch and end with a trailing sleep.
- If no HTTP transfer is available, serial base64 chunking works (8,949 B script in ~24
  chunks of 500 chars, sha256-verified after decode).
- qemu relaunch reference (bare-QEMU flavor, from the image directory):
  `qemu-system-x86_64 -machine q35 -cpu host -accel kvm -m 3072 -kernel <bzImage>
  -drive file=<rootfs>,format=raw,if=virtio -device virtio-net-pci,netdev=n0,mac=<mac>
  -netdev user,id=n0 -monitor tcp:127.0.0.1:4445,server,nowait
  -serial tcp:127.0.0.1:4444,server,nowait -display none -daemonize -no-reboot
  -append "root=/dev/vda rw console=ttyS0,115200 panic=-1 virtionet=<mac>;<if>;<ip>;<mask>"`

---

## Known VM limits (bench items, not VM failures)

- No real USB-Ethernet dongle: r8152/asix naming + link behavior = bench.
- No real iAP2 trigger (ESP32/RPi) against a real `iap2_service` = bench.
- No QNX/hypervisor side: the DNAT targets (172.16.22.2:22 sshd, DLT, gdb) cannot be reached
  in VM — whether the hosted hypervisor even runs an sshd = [GAP] for bench.
- No radios: wireless AA/CarPlay = bench (HU-side logic only here).
- Power management / "All delete retry" mode behavior = real unit.
