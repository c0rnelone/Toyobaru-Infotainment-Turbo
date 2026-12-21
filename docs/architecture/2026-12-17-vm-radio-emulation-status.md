# Emulating the HU in QEMU — status & roadmap

**Goal:** a virtual test bench for the v14 firmware stack (update gates, service bus,
eventually the UI) so that risky operations are rehearsed on the VM before touching real hardware.

**Status: boots and runs headless. Update-service RPC under active RE (round 3). The factory HMI now renders and is controllable in the VM via the built-in dev-mode patch ([hmi-lab findings](2026-12-18-hmi-lab-visualization-findings.md) §24); the full vehicle-data stack is still not exercised.**

> Reproduction guide (QEMU launch, stack startup, PRCM activation, RPC test,
> stick layout, pitfalls): `2026-12-17-vm-setup-guide.md` (same folder).
> Tools: `tools/vm-emulation/` in the repo root.

## What works

### Boot
- Kernel `NAVIHVOS_09_bzImage` (4.9.52-i915-gvt_qnx-gbee1507) boots under QEMU/KVM in ~23 s.
- Rootfs: a read-write copy of `NAVILRFS_00_Linux_rfs.img` (3,670,016,000 B) attached as a raw virtio disk.
- Only hardware-dependent daemons fail (JHI, dal0, dwc3) — expected, they talk to real silicon.

```bash
sudo -n qemu-system-x86_64 -machine q35 -cpu host -accel kvm -m 3072 \
  -kernel v14_hvos/NAVIHVOS_09_bzImage \
  -drive file=vmtest_rfs.img,format=raw,if=virtio \
  -append "root=/dev/vda rw console=ttyS0 panic=-1" \
  -nographic -serial mon:stdio
```

Notes:
- `/dev/kvm` permissions: launching via `sudo -n` sidesteps the `kvm` group not applying to a live session.
- **`virtio-net` panics this kernel.** Networking goes through hot-plugged USB Ethernet from
  the QEMU monitor: `device_add usb-net` → guest picks it up as `cdc_ether` → `usb0`
  (guest `10.0.2.15`, host `10.0.2.2`).

### Networking / service bus
- Host forwards: `udp::54322-:54321` (discovery), `tcp::17681-:7681`, `tcp::17682-:7682`.
- A loopback alias `172.16.21.2/32` on the host satisfies `soft_vup`'s client connection to `172.16.21.2:60001`.
- The fake QNX peer (`fake_bus.py` / `ronda2_fakebus_ctl.py`) speaks the real protocol:
  discovery UDP 54321 (`{"MsgType":"discover","DeviceName":"ive"}` → response with `SequenceId: 0`)
  and raw TCP 65432 with `[u32 BE len][body]` framing (outbound-only).
- **Key architecture correction (round 2):** the *inbound* service channel is a
  **WebSocket server on guest TCP 7681/7682** — the QNX side connects *into* the guest.
  Text frames `<Cmd>:<device>:<payload>`, commands include `SendMessage`, `GetServiceList`, `Start:ServiceBusLog`, …
- `bus_proxy` starts with the fake bus; `soft_vup` runs as a full daemon (23 threads,
  POSIX mqueues `/MVUP_event`, `/RPRC_event`, …) once `service_bus.ko` is loaded.
- Full protocol write-up: [2026-12-17-service-bus-protocol.md](2026-12-17-service-bus-protocol.md).

### Update RPC contract (verified by static RE)
The media-scan trigger `Mvup_req_soft_ver_chkOps` expects (jansson; type 0 = object, 3 = integer):

```json
{"ver":1, "minor_ver":1, "param":{"req_chk":{
  "funckind": <int>,
  "media": {"mediakind": <int>, "slot_num": <int>}
}}}
```

Chain: `OnReceiveMessage` decodes `req_chk{funckind, mediakind, slot_num}` → service
`OnMessage` resolves `ServiceName2ReplyId` (failure = `0x80000005`, seen with a truncated
`to`) → signal → `ciup_ctrl_module` → `g_sRpciupExeInfo` (0x1a8 B) → `pthread_cond_signal`
→ verup task #5 = `CID_rp_update_exec`, which requires `gState==1` and accepts kind **1 or 3** only.

## What is missing

1. **Gate trace not captured yet.** The RPC reached the kernel queue (ret 0) with the old
   (wrong) payload; the corrected contract is being validated in the VM. Once the handler
   runs we expect the full trace: media → `REPRO_MNG.csv` → ASSY match → version check → `HASHLISTEX`.
2. **Partition sizes / eMMC geometry** are not extractable from DLT logs; they only appear
   live (`fdisk.txt` written by the dump hook before dumping, or `Rpmuf_get_partition_size`
   during a real update flow — absent from all captured logs).
3. **HMI / UI — QNX-side visible UI not emulated; the Linux-side AIR HMI now renders in the VM ([hmi-lab §24](2026-12-18-hmi-lab-visualization-findings.md)).** The visible UI is not the Linux side:
   - `MIDDraw`-style UI runs on the **QNX** side (HMI frameworks on `NAVIQRFS`, launched from the
     QNX IFS via `hvImage`); the Linux guest only exposes the service bus the QNX side talks to.
   - No GPU: the kernel is an `i915-gvt` build; without pass-through of the real iGPU device
     there is no display. `-device i915`/`vfio-pci` of an Intel GPU + the original QNX
     graphics binaries would be the path, which is a much bigger lift (QNX guests on QEMU are
     possible but this IFS expects specific platform devices: dwc3, J17X bootchain, etc.).
   - Interim option: drive the *logic* through the service bus (as we do) and render the HMI
     expectations from the QNX binaries statically (they are ARM QNX ELF — `MIDDraw`, launcher,
     screen config files in the QNX rfs image).
4. **USB stick hot-plug simulation** for the update sticks works by attaching extra `-drive`
   as raw disks (`sda1`, `sdb1`); real USB mass-storage emulation is not needed for gate testing.

## Repo artifacts

- `docs/architecture/2026-12-17-service-bus-protocol.md` — full protocol RE (rounds 1-2).
- Local-only (not committed): rootfs/kernel images, fake bus scripts, extracted binaries —
  firmware binaries are excluded from this repo by policy.

### Update RPC — round 3b/3c refinements (verified live)
- Kernel-level ioctl wants **bare JSON** (no `SendMessage:ive:` prefix; that prefix is the WS-7681 framing only). `to` must be the *registered* short name, e.g. `MVUPService@MVUPService`.
- `from` must be an **endpoint registered on the local bus** (e.g. `RPVCUP@QMVUPService`) — unknown sources are silently dropped.
- `api.name` is the op name **without** the `Ops` suffix (`Mvup_req_soft_ver_chk`); the framework appends it for lookup (`GetOpsOp`).
- Delivery and wake-up verified (kernel `dmesg=Y` logs, reader thread wakes ms-synchronized). Remaining blocker: the op's **listener list is empty** — `libcm` cannot complete its handshake with `connectmanager_ps` (`Connection refused` on `@/tmp/SockConnectmanager_`; the process runs but never listens). That handshake is what wires the op listeners; no bus message reaches an op handler until it completes.
- `gState` (0xb7b528, non-PIE so absolute) was already 1 — it is *not* the gate.

### Round 3d — wiring fixed, kernel receive semantics is the last gap
- **`connectmanager_ps` root cause found:** its main thread died at `mq_open(..., mq_maxmsg=80)` with `EINVAL` because `/proc/sys/fs/mqueue/msg_max=10` (kernel default). With `msg_max=100`, CM binds `@/tmp/SockConnectmanager_` + listens, `libcm` connects — `Connection refused` spam gone, production wiring complete (op map populated, op+0x30 has its listener, handler slot connected, service init flag set).
- **`gState` gate cleared** (see below) — writing `gState=1` via `/proc/pid/mem` changed nothing.
- **Last gap:** the kernel module (`service_bus.ko`) receives (`dmesg [pid] [BUS] receive`) and wakes the reader (`ioctl 0x62/0x06`), but the reader returns to the `0x62/0x05` wait without consuming. Suspected tid/queue semantics of the receive path — round 3e documents the exact registration vs fetch rules.

### Round 3g — startup state machine fully mapped
The `-5` rejections and the stalled state share one cause: soft_vup's control state machine
never receives the PRCM activation chain. Verified chain (all links from live disassembly):
1. `PRCM_init("ivi.plat_update.SoftVup")` waits for `PRCM_EV_ACTIVE` (never published in the VM —
   the publisher is a platform service absent from the guest).
2. → control ev81 → PDM init + `Rpmc/Rprc/Rppost_request_active` (10 retries; failure = stays in state 1 — the observed stall)
3. → per-matrix callbacks → control ev82 ×3 → `gu1_active_wait_flag=1` → start-matrix ev81 → start 6→7/8 → media scan reachable.

Also verified live: `Mvup_regist_service_start_ntiOps` executes via the injector (`reply:0`,
`gu1_service_start_nti_flag` 00→01) — but its event `{matrix=0, ev=23}` is a state dump, not an advance.
`Mvup_Judge_RemoteFunc` is a stub (responds −1). No bus op maps to control ev81/ev82 — those events
come from the PRCM channel, not the service bus.

### Round 3h/3i — PRCM chain activated, handler runs
The full PRCM stack (`exfm` + `prcm`, stock binaries) now runs in the VM. After writing the
EXFM shm (bootFactor 0x20, WUR=2, powerState=1) and restarting the daemon so its ctor writes
`/tmp/prcm/componentPhaseInfo`, the phase machine dispatches SoftVup to Active.

**Verified live state (soft_vup PID 991):**
- Bitmask `0xaeacf6 = 0x07` — all three activation modules (rpmc/rprc/rppost) reported success.
- Control matrix state 2, start matrix state 8 (past the 3g stall at state 1).
- `PRCMServiceUser` instances present in memory (2 found via vtable scan).
- `active_wait_flag = 0` (consistent with ev82 having run and cleared it).

**RPC result changed from `-5` to `6`:**
- `Mvup_req_soft_ver_chkOps` with `req_chk {funckind:1, mediakind:1, slot_num:1}` now returns
  `reply:6` instead of the state-machine rejection `reply:-5`.
- The handler `Mvup_req_soft_ver_chkHandler` (0x5a0d90) executes and calls
  `Mvup_req_soft_ver_chk` (0x4b68e0), which builds a response with result code 6.
- The dummy stick (REPRO_MNG.csv EU + MSOC/) is mounted at `/media/usb`.
- Reply 6 is a real update-logic result code (not a state rejection). Exact semantics
  (no-package / version-OK / scan-complete-no-match) pending further RE.

### Round 3h — the PRCM path is emulable with real binaries
- The guest ships **`prcm_cl_tool`** ("Switching %s's state to Active is success",
  `eIasComponentGroupStateActive`, Ufipc channel) and **`prcm_manifest_db_writer`**.
- The component-launcher XMLs (`/usr/etc/prcm/component_launcher_static_startup_*.xml`)
  register **SoftVup** as a component (`StartupPhase3rd`, priority 100).
- Plan: run the real PRCM daemon/launcher (or stub the Ufipc server, sparktour-style) →
  `prcm_cl_tool` switches SoftVup to Active → the 3g chain advances naturally → fire the
  verified RPC → capture the gate trace.

## Next steps

- [x] Round 3h/3i: PRCM channel up with stock binaries; SoftVup reaches Active
      naturally (bitmask 0xaeacf6=0x07, control state 2, start state 8).
- [x] RPC reaches `Mvup_req_soft_ver_chkHandler`: reply changed `-5` → `6`
      (first real update-logic response, 2026-12-17).
- [ ] Decode reply `6` (result-code enum in `Mvup_req_soft_ver_chk` @0x4b68e0).
- [ ] Confirm gate trace with a well-formed package: stick must use
      `SOFTPKG/COMMON/` or `SOFTPKG/<model-id>/ALLUPD-NAVI.pkg` + root
      `REPRO_MNG.csv` (old dummy used `MSOC/<model>/`, which is not searched).
- [ ] Map `funckind`/`mediakind`/`slot_num` value semantics (barrier: handler-side switch).
- [ ] Enumerate all `Mvup_*Ops` + `REPRO/*` service calls relevant to update flows.
- [ ] Evaluate QNX-side emulation for the HMI (vfio iGPU vs static UI analysis).
