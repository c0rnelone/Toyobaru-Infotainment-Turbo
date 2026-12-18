# VM radio emulation — setup guide (how to mount and run it)

Date: 2026-12-17 · Status doc: `2026-12-17-vm-radio-emulation-status.md` (same folder)

This guide is self-contained: anyone with the two disk images extracted from a
unit's eMMC can bring the emulated radio Linux side up to the point where the
update service (MVUPService / `soft_vup`) runs and answers RPCs over the
kernel service bus. No local paths are used; substitute your own locations.

## 0. Inputs

- `rfs.img` — the Linux rootfs image (ext4) extracted from the unit.
- `bzImage` — the unit's kernel (extracted from the boot image; version
  `4.9.52-i915-gvt_qnx-gbee1507` for the 2023 EU/US CP1 generation).
- Two FAT directories to act as USB sticks (vVFAT): one for the *update
  media* (`stick/`), one for the *destination* (`dest/`).
- KVM-capable x86_64 host (the unit is Apollo Lake x86_64).

## 1. QEMU launch

```
qemu-system-x86_64 \
  -machine q35 -cpu host -accel kvm -m 3072 \
  -kernel <bzImage> \
  -drive file=<rfs.img>,format=raw,if=virtio \
  -drive file=fat:rw:<stick-dir>,format=raw,if=none,id=stick \
  -drive file=fat:rw:<dest-dir>,format=raw,if=none,id=dest \
  -device qemu-xhci \
  -device usb-storage,drive=stick \
  -device usb-storage,drive=dest \
  -netdev user,id=n0,hostfwd=udp::54322-:54321 \
  -monitor tcp:127.0.0.1:4445,server,nowait \
  -display none \
  -serial tcp:127.0.0.1:4444,server,nowait \
  -append "root=/dev/vda rw console=ttyS0 panic=-1 init=/bin/sh" \
  -daemonize
```

Notes:
- `init=/bin/sh` gives a bare busybox-ish shell; nothing auto-starts. That is
  intentional — the whole stack is started by hand (step 3).
- The serial console accepts **one connection at a time**. Use
  `tools/vm-emulation/vm_console.py` (marker-based request/reply).
- virtio-net panics this kernel: the network is a **USB cdc_ether hotplug**
  (step 2), attached in the order hub → net → storage. Do **not** add
  `-device virtio-net-pci` — verified live that this kernel panics under
  virtio-net traffic (2026-12-18); usb-net + `cdc_ether` is the only safe NIC.
- `hostfwd udp::54322-:54321` exposes the bus discovery port to the host.
- KVM access: if your session predates being added to the `kvm` group, the
  process won't inherit the group and `/dev/kvm` gives `Permission denied`.
  Launch with `sg kvm -c '...'` (or `sudo`, passwordless here) or open a fresh
  terminal.
- Before launching, kill any previous instance — it holds ports 4444/4445 and
  a new `-daemonize` QEMU dies on bind:
  `pgrep -af qemu-system-x86_64; kill <PID>; ss -ltn | grep -E ':(4444|4445)\b'`

## 2. Network (USB hotplug + host alias)

In the guest, after boot, the USB NIC appears as `usb0` once hotplugged.
From the QEMU monitor (port 4445):

```
device_add usb-net,id=net0,netdev=n0
```

Guest side (slirp gives 10.0.2.15/24, gateway 10.0.2.2):

```
ip link set usb0 up
ip addr add 10.0.2.15/24 dev usb0        # or udhcpc -i usb0
ip route add default via 10.0.2.2
```

Host side: the QNX side of the unit talks to `172.16.21.2`. Add it as a loopback
alias so guest traffic to it lands on the host (where a peer stub or the fake
bus can answer):

```
sudo ip addr add 172.16.21.2/32 dev lo
```

`tools/vm-emulation/fake_bus.py` implements the inbound WebSocket servers
(7681/7682) the QNX side connects to, per the protocol doc
`2026-12-17-service-bus-protocol.md`.

## 3. Stack startup (inside the guest, in order)

All guest commands below assume a root shell on the serial console.

```sh
# 3.1 basics
dmesg -n 1                                  # keep the serial console usable
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs dev /dev                  # "already mounted" is fine

# 3.1b FIX 1 (REQUIRED): /dev/shm does not exist under the bare devtmpfs —
# create the mountpoint, then mount it. Without it, `exfm` and `prcm` die
# silently (exit 1, empty log).
mkdir -p /dev/shm
mount -t tmpfs -o mode=1777 tmpfs /dev/shm

# 3.1c FIX 2 (REQUIRED): prcm opens POSIX queues with mq_maxmsg up to 2048;
# the old `echo 100` left the limit below that and mq_open failed with EINVAL
# → silent exit(1). 4096 covers it. VOLATILE: re-apply after every boot.
echo 4096 > /proc/sys/fs/mqueue/msg_max

# 3.2 kernel service bus (dmesg trace optional but useful)
export PATH=/sbin:$PATH                     # insmod lives in /sbin, not in the
                                            # init=/bin/sh default PATH
insmod /lib/modules/denso/service_bus.ko    # creates /dev/service_bus
echo "service_bus rc=$?"                    # must be 0

# 3.3 DLT daemon BEFORE exfm (it creates the /tmp/shared/dlt/dlt socket)
mkdir -p /tmp/shared/dlt
dlt-daemon >/tmp/dltd.log 2>&1 &

# 3.4 bus proxy (talks to the host over usb0)
LD_LIBRARY_PATH=/usr/lib64:/usr/lib \
  nohup /usr/bin/bus_proxy --timeout=-2 --nic=usb0 --ip=10.0.2.2 \
  --buscomport=65432 --dscvrtxport=54321 --dscvrrxport=54321 \
  --debugout=stdout > /tmp/busproxy.log 2>&1 &

# 3.5 service manager + connect manager + exfm (as the production user,
# ~2 s apart; they register on the bus in this order)
su ivilinux -c '/usr/bin/service_manager'   >/tmp/sm.log   2>&1 & sleep 2
su ivilinux -c '/usr/bin/connectmanager_ps' >/tmp/cm.log   2>&1 & sleep 2
su ivilinux -c '/usr/bin/exfm'              >/tmp/exfm.log 2>&1 & sleep 2
# connectmanager only listens after msg_max>=80 (it mq_opens with maxmsg=80);
# verify: ls /tmp/Sock* and 2 ESTABLISHED connections on @/tmp/SockConnectmanager_

# 3.6 PRCM power framework (stock binaries)
rm -rf /tmp/prcm                               # IMPORTANT: daemon ctor aborts
                                              # ("MAKE PATH False") if the dir
                                              # already exists
su ivilinux -c '/usr/bin/prcm'              >/tmp/prcm.log 2>&1 & sleep 3

# 3.7 update service LAST, after /tmp/prcm/componentPhaseInfo exists
LD_LIBRARY_PATH=/usr/lib64:/usr/lib HOME=/home/ivilinux \
  nohup su ivilinux -c '/usr/bin/soft_vup' > /tmp/sv.log 2>&1 &
```

Stack-up check: `pidof service_manager connectmanager_ps exfm prcm` must show
4 PIDs, `ls /dev/shm/` shows `exfm_shm_001`, `ls -l /dev/service_bus` shows
the char device (247:0).

Timing rules discovered the hard way:
- `/usr/bin/prcm` creates its POSIX queues (`/prcm_mq_main`, `/prcm_mq_psm`,
  `/prcm_mq_cl_power`) **~2 minutes after start**. Don't conclude they are
  missing before then.
- `soft_vup` must start **after** `componentPhaseInfo` exists:
  `prcmServiceGetMyComponentInex` opens `/tmp/prcm/componentPhaseInfo` and
  aborts silently (no syscall at all) on ENOENT — that was the root cause of
  the "PRCMServiceUser::Initialize fails without emitting a single syscall"
  mystery. The daemon writes that file in its constructor (~60 KB, records of
  0x410 bytes: name[0x400] + meta[0xc] + u32 bitmask @0x40c).

## 4. PRCM activation (make soft_vup reach the Active state)

soft_vup's state machine only advances after the PRCM platform tells it the
component is Active (`PRCM_init("ivi.plat_update.SoftVup")` waits for
`PRCM_EV_ACTIVE`). In the real unit that event is published by the platform;
in the VM we feed the real daemon with:

```sh
python3 prcm_boot_inject.py     # tools/vm-emulation/
```

It writes the EXFM shm (`/dev/shm/exfm_shm_001`: bootFactor 0x20, WUR=2,
powerState=1 — verified: WUR=0/1 takes the shutdown path) and sends
`[0x0b,0x00]` on `/prcm_mq_cl_power`.

Verify with `tools/vm-emulation/peek_slots.py <soft_vup_pid>`:
- before: control (slot 0) state 1, start (slot 1) state 6,
  bitmask `0xaeacf6` = 0, `active_wait_flag` = 0.
- after full activation: control state 2, start state 8, bitmask
  `0xaeacf6` = **0x07** (rpmc+rprc+rppost fan-in complete), and the RPC below
  stops being rejected.

## 5. RPC test (update version check)

Contract (verified end-to-end; see the service-bus protocol doc):
bare JSON through the kernel ioctl — no WebSocket envelope. The op name in
the map carries **no `Ops` suffix**; `from` must be an endpoint registered on
the local bus; `ver` must be exactly 1.

```sh
python3 rpc_probe.py <payload.json>   # tools/vm-emulation/ (registers a probe endpoint, sends, waits for reply)
```

Payload (`req_chk` decode reads only `funckind` int + `media` object):

```json
{"msg":{"route":{"type":"Request","from":"<probe>@<bus>","to":"MVUPService@MVUPService","id":"302"},
 "api":{"name":"Mvup_req_soft_ver_chkOps","type":"Call","ver":1,"minor_ver":1,
 "param":{"req_chk":{"funckind":1,"media":{"mediakind":1,"slot_num":1}}}}}}
```

(`rpc_probe.py` rewrites `from` to its own registered endpoint automatically.)

Reply semantics observed so far:
- `reply:-5` — state machine rejected the sequence (service not Active).
- `reply:6` — handler ran; a real update-logic result code. With the correct
  Active state this is the first non-rejection response (2026-12-17).

## 6. Update package layout on the stick

`soft_vup` searches (verbatim string from the binary):

```
Search of [SOFTPKG/COMMON/ALLUPD-NAVI.pkg] and [SOFTPKG/[Own model ID]/ALLUPD-NAVI.pkg]
```

So the media must contain, at the FAT root:

```
REPRO_MNG.csv                      (ASSY/part-number table; header: ASSY 品番,MSOC,VCPU,CID,AUDIO,RADIO,DTV,SXM,MAP,GRC)
SOFTPKG/COMMON/ALLUPD-NAVI.pkg     (or SOFTPKG/<own model id>/ALLUPD-NAVI.pkg)
```

A layout with `MSOC/<model>/ALLUPD-NAVI.pkg` is **not** found — that was the
dummy stick's original layout and is a likely cause of a "package not found"
style reply. Model id for the 2023 EU unit: `TG7CMM130-680` (short form
`TG7CMM` appears in MSOC listings).

## 7. Current state (2026-12-17)

- Full stack boots and runs: service bus kernel module, bus_proxy,
  service_manager, connectmanager, exfm+prcm (stock), soft_vup.
- PRCM activation chain completes naturally (bitmask 0x07, control state 2,
  start state 8) — the round-3g stall (control stuck in state 1, RPC always
  `-5`) is gone.
- The version-check RPC now reaches `Mvup_req_soft_ver_chkHandler` and returns
  a real result code (`6`) instead of the state rejection (`-5`).
- Open: decode reply `6` exactly (handler `Mvup_req_soft_ver_chk` @0x4b68e0
  builds the response; result codes are not yet mapped), and confirm the gate
  trace (REPRO_MNG → ASSY → version → HASHLISTEX) fires with a well-formed
  package on the stick.
- The internal matrix queues carry raw in-process heap pointers (msgsize 8),
  so events cannot be injected from outside — activation must come through the
  PRCM path (step 4) or the in-process API.

## 8. Pitfalls checklist

- `msg_max` must be **≥2048** (use 4096) — it is volatile, re-apply after every
  reboot or `prcm` dies with `mq_open(...) = EINVAL` (silent exit 1, empty
  log); `connectmanager` additionally needs ≥80.
- `/dev/shm` must exist and be mounted (FIX 1 above) — otherwise `exfm`/`prcm`
  also die silently. Diagnostic pair:
  `ls -ld /dev/shm; cat /proc/sys/fs/mqueue/msg_max`.
- To trace a still-crashing daemon: `su ivilinux -c 'strace -f -s 160
  /usr/bin/prcm'` and look for the first `mq_open(... maxmsg=N ...) = -1
  EINVAL`, then raise `msg_max` above that N.
- Serial console: one connection; if the shell hangs (echo but no execution),
  the only recovery is `system_reset` on the monitor + full stack rebuild.
- Do not `cp` into the vVFAT mount from inside the guest while the console is
  the only interaction channel — a hung `cp` took the shell down once; the
  sticks are host directories, edit them from the host instead.
- `prcm` daemon: remove `/tmp/prcm` before starting it, start `soft_vup`
  after `componentPhaseInfo` exists.
- Never flash anything in the VM; the real unit's eMMC is read-only mounted
  when used as a reference (`/mnt` read-only).

## 9. Tools in this folder

- `vm_console.py` — serial console request/reply helper (marker protocol).
- `xfer_to_guest.py` — send a host file to the guest over the serial console
  (base64 chunked, md5-verified).
- `inject_rpc.c` — minimal ioctl injector for `/dev/service_bus`
  (REG 0xc0186201 / SEND 0xc0186203); compile static, no libc deps.
- `rpc_probe.py` — generic request/reply probe: registers an endpoint, sends
  a JSON payload, waits for the reply, unregisters. No ptrace, no state writes.
- `peek_state.py <pid>` / `peek_slots.py <pid>` — read soft_vup memory
  (gState, flags, matrix slots) via /proc/pid/mem. Read-only.
- `snapshot_state.py <pid>` — full state snapshot for before/after diffs.
- `prcm_boot_inject.py` — EXFM shm + power-queue injection (step 4).
- `fake_bus.py` — inbound WS servers (7681/7682) standing in for the QNX side.
- `sweep_params.py` — parameter sweep helper for RPC field discovery
  (set `VMBUS_DIR` env to the artifacts directory).

## 10. HMI display — current status (2026-12-18)

Why the HMI does **not** render natively in QEMU on a host without an Intel
iGPU:

- The kernel's only DRM driver is `i915` (built-in); no virtio-gpu, no bochs,
  no vkms. `i915` needs a real (or GVT-g virtual) Intel GPU; QEMU emulates
  none.
- GVT-g (vfio-mdev) requires an **Intel iGPU on the KVM host**. On a host that
  is itself a VM (only a virtio-gpu device visible) there is no path to one.
- The rootfs weston 2.0 ships only `drm-backend.so` and `wayland-backend.so`
  (no headless/fbdev/rdp), and its mesa (`/usr/lib64/mesadri`) has only
  `i915_dri.so`/`i965_dri.so` — no swrast. With no DRM device, weston cannot
  start regardless of QEMU's `-display`.
- Whatever is on the VGA framebuffer (e.g. the console) can be captured from
  the monitor with `screendump <out.ppm>`.

Working display route (full-system systemd boot, §23 of
`2026-12-18-hmi-lab-visualization-findings.md`): boot the real rootfs with
systemd (`service_bus.ko` loads, `service_manager`/`stc` active) and make the
AIRPlayer a **wayland client of a host weston** through a TCP bridge:

```
AIRPlayer(guest, WAYLAND_DISPLAY=/tmp/wbridge.sock)
  → unix→TCP bridge (slirp 10.0.2.2) → host socat → host weston socket
```

The chain was verified ESTABLISHED end-to-end (AIRPlayer renders with
host-built swrast at `/opt/swgl/lib/dri`); the **remaining blocker** is that
wayland passes file descriptors (SCM_RIGHTS: keymaps, shm buffers) and a
byte-only bridge (socat or a plain socket proxy) drops them — the client
fails with `file descriptor expected, object (10), message keymap(uhu)`.
Next step: rewrite the bridge with `recvmsg`/`sendmsg` ancillary-data
forwarding on both ends, or use `waypipe`. Guest-side requirements found the
hard way: add `172.16.21.2/32` to the guest loopback before starting `stc`
(it binds the unit's IP).
