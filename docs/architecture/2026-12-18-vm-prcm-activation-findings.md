# VM bench: PRCM activation findings (2026-12-18)

Status: phase 1c (VM validation bench for custom packages) — in progress.
Companion: `docs/architecture/2026-12-17-vm-setup-guide.md` (GitHub repo) and the
`tools/vm-emulation/` scripts referenced below.

Goal of the bench: drive `soft_vup` (the update daemon) to a state where the
version-check RPC (`Mvup_req_soft_ver_chkOps`) returns a real handler result, so a
custom package can be validated end-to-end inside the VM before any bench/vehicle work.

## Verified findings

### [V] 1. Power events start the PRCM phase machine (era #9, 2026-12-18)

With the SlaveController emulator (`slc_emulator.py`, guest-side, listening on
`0.0.0.0:54534`; guest `lo` carries the `172.16.21.2/32` alias that `exfm` dials)
and `exfm` restarted so it connects, `prcm` showed real phase activity:

- era without power events: `mkdir /tmp/prcm/current_phase/*` count = 0, timerfd calls = 0
- era with power frames flowing: mkdir count = 210, timerfd count = 211, `current_phase/1` present

Verified call chain (static RE + runtime correlation):

```
slc frame [h=0x20, j]  ->  exfm uart_recv_Event_Change_Power_State_Req
                       ->  shm_write_power_state(j) + ioc_Notify_power_state(j)
                       ->  IOC dgram to prcm endpoint (ioc_00000300)
                       ->  EXFMLibIoc_ioc_callback_power_state -> user callback
                       ->  prcm_exfm_wrapper_notify_change_power_state(uint)
                       ->  prcm_common_send_Message_high_priority(...)   [prcm 0x43c290]
                       ->  phase matrix processing (mkdir current_phase, phase timers)
```

`EXFM_registChangePowerState` (libexfm 0x3002008100) only binds the IOC endpoint
(`EXFMLibIoc_ioc_bind_power_state`) and logs — it does NOT push the current state at
registration time. The callback fires only on real power-state changes.

### [V] 2. Repeated identical-j frames CYCLE the phase machine instead of progressing it

Every frame that passes the rolling duplicate-memcmp (the emulator varies a scratch
byte) re-triggers the power event and restarts phase processing. With frames every
~2-5 s the machine stayed in `current_phase/1` (mkdir churn, timers alive) and
`soft_vup` never converged (bitmask 0, slot0=1/slot1=6, Invalid/Dead).
Use ONE-SHOT frames (`interval_s=3600`) for progression tests.

### [V] 3. prcm's phase push is NOT lost on late registration (corrects the old recipe claim)

The kernel bus driver logs all traffic to dmesg (`[BUS] register/unregister/receive`
with full JSON). Observed: `prcm` pushed the family
`callChangeComponentState{Startup3rd,PrepareShutdown1st,ExecuteShutdown}Property`
(`{"effective": false}`, type `Property`, ver 1) and
`callChangeComponentStateSpecificProperty` (`{"compNo": -2, "state": 0}`) to
`soft_vup` even though it registered AFTER prcm started. The previous recipe note
"push lost on late registration -> Invalid forever" is refuted as stated; the
recommended order (components registered before prcm restart) still stands as an
empirical rule from the 2026-12-17 eras, but the mechanism was misattributed.

### [V] 4. soft_vup is not blocked waiting for a UFIPC connection

strace of a fresh `soft_vup` (syscall list proven against strace 4.13 of the guest):
after `XM-libusc init`, the main thread sits in the bus polling loop
(`ioctl(4, _IOC(R|W, 0x62, 0x05, 0x10))`), one thread in `mq_timedreceive` on its
internal mqueue (fd 16), one in `nanosleep({1,0})`. No thread is stuck in
`sem_wait`. The static lead "PRCM_init blocks on UFIPC connection" is dead for
soft_vup: `PRCM_init` completes and the process lives in its normal event loop.

### [V] 5. soft_vup keeps an idle peer channel to 172.16.21.2:60001

soft_vup holds a TCP connection to `172.16.21.2:60001` (server-speaks-first pattern
like 54534): it connects, sends nothing, waits ~300 s, times out, reconnects.
A passive capture stub on the host recorded only 0-byte connections in BOTH the
2026-12-17 progressing era and the 2026-12-18 stuck eras -> not a differentiator,
but a documented channel (the real QNX side presumably speaks there).

### [V] 6. prcm -> srm notification `\x23\x02\x00` at ~+4-5 min is deterministic, NOT a trigger

prcm sent the same 3-byte `mq_timedsend` to `srm_mq_main` ~4-5 minutes after start in
three consecutive eras, with no phase progression following it in any of them.
(The slc-verification era saw a different 2-byte message `\x81\x0f` alongside
`mkdir current_phase/1` — different meaning, different context.)

### [V] 7. Consumer-side JSON contract (libPRCMServicesvcontainer.so)

Full literal key inventory from .rodata: `param`, `compNo`, `currentState`,
`currentSubState`, `targetState`, `targetSubState`, `state`, `subState`,
`sequenceNo`, `valid`, `effective` (bool), `powerState`, `name`, `type`, `ver`,
`minor_ver`, `reply`, `Return`. Pack schemas: `{s:s,s:s,s:i,s:i,s:o}` and
`{s:s,s:s,s:i,s:i,s:b,s:o}`.

The `prcmservice_s::*Property8OnUpdate` handlers are the ENCODER side (service
side: json_pack/json_dumps build the message); component-side decoding is generic
(vcontainer Ops: `GetcompNo`/`Getstate`/`decode_*`). `soft_vup` itself only imports
`PRCM_responseComponentState` from libprcm — the rest of the consumption lives in
the vcontainer library. `eventPowerStatusChangedProperty` uses the `powerState` key.

### [V] 8. Bus stub tooling (sanctioned path, no memory patching)

`tools/vm-emulation/ows_stub.py` registers an endpoint on `/dev/service_bus`
(ioctls `0xc0186201` REG / `0xc0186203` SEND / `0xc0206206` RECV / `0xc0086202`
UNREG) and pushes an `OverWriteStatus`/`Property` message to a target endpoint —
mimicking prcm's own push format with attacker-chosen `effective`/`param`/`valid`.
Variants via argv: target, api name, effective, custom param JSON, valid.
Transfer to guest: the vVFAT sticks are host directories (`fat:rw:<dir>` in the QEMU
command line) — copy into the stick dir, read from `/media/usb` in the guest.

### [V] 9. Guest environment pitfalls (cost hours this session)

- The guest console shell is **bash 3.2 interactive WITH history expansion**: any
  command containing `!` (e.g. `CPID=$!`) dies with `sh: !: event not found` and the
  whole line never runs (this explained "commands that vanish"). Fix: send `set +H`
  as a STANDALONE command first — expansion happens at read time, so `set +H` inside
  `{ ...; }` arrives too late. It persists for the session.
- strace 4.13 of the guest rejects names it does not know: `mq_send`, `mq_receive`,
  `mq_getattr` are INVALID (use `mq_getsetattr`). One bad name aborts the whole
  strace (the target process never starts). Proven list: the prcm F-list plus
  `futex,mmap,munmap,semop`.
- `<unfinished ...>` at the end of a strace = thread blocked in that syscall at
  capture time (useful to classify "healthy" vs "wedged" processes).
- `/dev/mqueue` does NOT need to be mounted for `mq_open`/`mq_timedsend` to work
  (kernel namespace; the mount only adds userspace visibility). An empty or missing
  `/dev/mqueue` does NOT mean queues are broken.
- dbus-daemon revival: a stale `/var/run/messagebus.pid` blocks startup ("if the
  message bus is not running, remove this file"); `/usr/share/dbus-1/system.conf`
  ships `<user>messagebus</user>` and that user does not exist in the image ->
  `sed` user/group to root (the rootfs persists across guest reboots but NOT across
  VM rebuilds). **srm dies instantly without dbus** (its connection closes:
  `read=0 -> close -> exit_group(0)`) — dbus must precede srm.
- `connectmanager_ps` stays resident from the infra phase even when early notes say
  it died; prcm still lists it Dead/Dead (never activated).

## Verified findings (late 2026-12-18, part 2 — RPC path closed end-to-end)

### [V] Era #11 result — power event starts the phase machine, then it stalls in Phase 2

- With slc frames + full stack: MK/TF went 0 -> 15/14 (+75 s) and stabilized at 16/16
  (no cycling after convergence); `current_phase/2` created ~+60 s; SoftVup reached
  Active through the MVUP activation chain (bitmask `0xaeacf6`=0x07, slot0=2, slot1=8).
- The machine NEVER reached Phase 3: nine components got marked **Running** without ever
  being launched (prcm execve count = 0; `audioapp` has no binary in the image at all).
  Phase-2 blockers: `vr_ddfw`, `audioapp`, `vr`. Manifest timeouts only arm in the
  Starting state; a Running component has no timeout -> `waitingNum > 0` forever ->
  `prcm_mtx_PhaseChange_StartupPhase2nd` never fires.
- Consequence: `PhaseChangeProc(3)` -> `prcm_cl_matrix_cc_taget_nti` (@0x456b70, only
  caller `PhaseChangeProc` @0x458050) never runs -> the NTI service never auto-starts ->
  the version-check RPC gets NO reply (soft_vup DOES receive it — dmesg `[BUS] receive`
  with the 5-digit-padded pid, e.g. `[ 1277]` — then stays silent).

### [V] Breakthrough — legitimate NTI start over the service bus + verchk `reply:6`

- **`Mvup_regist_service_start_ntiOps`** (type Call, ver=1, minor_ver=1, **param = the
  integer 0**, not an object) sent to `MVUPService@MVUPService` -> Response
  `{"reply":0}` (outlen ~209) and `gu1_service_start_nti_flag` (soft_vup @0xaeaceb)
  flips to **01**. Same API that started NTI in the 2026-12-17 era (ronda3g_test3:
  outlen=208, REPLY_RECEIVED True, nti_flag=01 with slot0 still 1).
- With NTI started, version-check with non-media tuples answers synchronously:
  - `funckind=3, mediakind=1, slot_num=1` -> `{"reply":6}` in <1 s (outlen 201)
  - `funckind=1, mediakind=0, slot_num=0` -> `{"reply":6}` in <1 s
  - `funckind=1, mediakind=1, slot_num=1` (USB media scan) -> **no reply** even with a
    60 s window and the stick mounted at /media/usb carrying
    `MSOC/TG7CMM/ALLUPD-NAVI.pkg`; zero activity in /data/swupdate — the media-probe
    mechanism does not exist in the VM. Confirms the old note: tuple 1/1/1 is NOT the
    established USB-scan tuple.
- RE of `Mvup_req_soft_ver_chk` (@0x4b68e0): builds an event struct
  `{1@0x20, ?@0x22, 6@0x24, 9@0x26 (event id), 3@0x2c, ...}` -> `mvup_matrix_snd_event`
  (@0x4b6b17). The `reply:6` in the bus Response is that 6 field; semantics still
  undecoded (treat as "real handler result", not success).
- `Mvup_get_soft_ver_check_result` (with and without the `Ops` suffix, param=0): no
  reply — the check never completes without the media path. Other MVUP wire APIs
  present in soft_vup: `Mvup_get_verup_sta`, `Mvup_get_verup_filepath`,
  `Mvup_req_soft_dl`, `Mvup_req_soft_ud`.

### [V] Eras #12/#13 — soft_vup restart and no-power-event negatives

- Era #12: soft_vup restarted while `componentPhaseInfo` existed -> re-registers ~30
  endpoints and re-activates on a fresh power frame (bitmask 07 again in ~2 min), but
  **PRCMServiceUser stays 0** — and the RPC still works via the bus NTI API + correct
  tuples. PRCMServiceUser is therefore NOT an RPC prerequisite (the Dec-17 observation
  was coincidental, not required).
- Era #13: no power event at all (killed prcm/exfm/slc; cleaned /tmp/prcm,
  /tmp/ioc_object and /dev/mqueue/prcm_mq_*; wrote shm power-on bytes; started prcm
  fresh WITHOUT exfm) -> MK=0/TF=0 even after 5+ min. The phase machine does NOT
  self-start in the current VM; the Dec-17 "progresses on its own (~4 min)" is
  environment-dependent and unreproduced so far.
- `slc_emulator.py` interval bug (fixed in this branch): the recv wait used to break
  on the 2 s socket timeout, sending a frame every ~2 s regardless of `interval_s`.
  Now the timeout continues the wait until the interval elapses (true one-shot with
  interval=3600). Repeated frames no longer cycle a converged machine (era #11:
  MK 15 -> 16 stable), but they are no longer one-shot either.

## Gaps

- [GAP] Root cause of the 2026-12-17 progression WITHOUT any slc frames is unknown.
  Six+ eras on 2026-12-18 (recipe-exact, virgin reboot, srm/dbus revived,
  connectmanager alive) never progressed on their own. The Dec-17 eras may have had
  an unrecorded trigger (the progression window was ~+40 min after the last recipe
  step, not the ~+4 min originally noted).
- [GAP] Which power-state values (j) / sequences drive progression vs cycling.
  Only j=1 tested so far.
- [GAP] Whether soft_vup (or the bus layer) validates the sender of
  `OverWriteStatus` pushes. No longer a blocker: the update RPC path works without any
  stub (legitimate `Mvup_regist_service_start_ntiOps` + correct verchk tuples). Kept
  open only for other push consumers.
- [GAP] Media-probe mechanism: how does the real HU's verchk USB scan discover media
  (udev / mount notifications / raw block probing)? Required for true end-to-end
  package validation inside the VM (tuple 1/1/1 never answers here).
- [GAP] Semantics of `reply:6` (event field @0x24 sent via `mvup_matrix_snd_event`,
  event id 9 @0x26).
- [GAP] What marks components as phantom Running on the power-event path, and whether
  a legitimate clearing path exists (launching the components, a power-off frame,
  h=0x24 Shutdown_Req, ...).
- [GAP] The QNX-side protocol of the 60001 channel (never observed a speaker).
- [GAP] bus_proxy discovery in the VM: it sends `{"MsgType":"discover","DeviceName":"ive"}`
  over UDP 54321 and logs a 42-byte receive (its own echo?) — no visible IVS
  services response processing. Unknown whether the 2026-12-17 eras completed
  discovery (candidate differentiator).

## Tools added (this branch)

- `tools/vm-emulation/slc_emulator.py` — SlaveController (exfm UART-over-TCP) emulator:
  9-byte frames, duplicate-memcmp defeat via scratch byte, one-shot or periodic.
- `tools/vm-emulation/ows_stub.py` — service-bus stub pushing OverWriteStatus
  Property messages to any endpoint (variant matrix via argv).
- `tools/vm-emulation/chain_probe.py` — reads soft_vup's internal state
  (slots_base via 0x8d47c0, gState, active_wait_flag, bitmask, initNum,
  svc_start_nti_flag) from /proc/pid/mem. Observation only — no writes.