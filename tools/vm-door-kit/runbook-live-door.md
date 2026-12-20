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
   fallback: any placeholder interface renamed to eth_debug).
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

## Known VM limits (bench items, not VM failures)

- No real USB-Ethernet dongle: r8152/asix naming + link behavior = bench.
- No real iAP2 trigger (ESP32/RPi) against a real `iap2_service` = bench.
- No QNX/hypervisor side: the DNAT targets (172.16.22.2:22 sshd, DLT, gdb) cannot be reached
  in VM — whether the hosted hypervisor even runs an sshd = [GAP] for bench.
- No radios: wireless AA/CarPlay = bench (HU-side logic only here).
- Power management / "All delete retry" mode behavior = real unit.
