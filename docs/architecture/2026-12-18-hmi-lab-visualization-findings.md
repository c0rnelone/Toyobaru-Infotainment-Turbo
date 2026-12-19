# HMI lab: driving the real AIRPlayer UI toward visualization — findings (2026-12-18)

- **Unit:** GR86 2023 · Denso CP1 HU · firmware `TG7CMM130-680` (v14 rootfs) · region EU.
- **Sources:** unit binaries from the v14 Linux rootfs (`/mnt/g86v14c` dump), live lab logs (sbfake4/busd/DLT), static RE (objdump/nm/strings), gdb observation breakpoints.
- **Paths are bench-local:** `/mnt/g86v14c` is this bench's mount of the rootfs dump (overlay upperdir at `/mnt/g86ovl`), `~/fw-intake` is the private lab workspace (not versioned, per CONTRIBUTING), scratch = a local scratch directory. Substitute your own locations.
- **Method:** host-chroot emulation bench; LD_PRELOAD bus emulation; binary patches for lab bring-up only (backups kept, restore when closing).
- **Status:** app boots to `Director20FHI Start` + Starling/OpenGL; frames captured but all-zero; blocked at `gradeDest.initialzed:false`. This note is the resumption point for the visualization/interaction goal.

## 1. Lab topology [V]

- The HMI lab runs as a **chroot on the host** (`/mnt/g86v14c`, overlay on the read-only rootfs dump) — NOT inside QEMU. The QEMU instance (update/PRCM bench line) is separate. Host processes are visible in host `/proc`; **host gdb can attach** with `set sysroot /mnt/g86v14c`.
- Stack (lineage `pruebaH25..H44.sh`): `busd` (broker) → `dlt-daemon` → `weston` nested (Xvfb `:9`) → `service_manager`, `exfm`, `srm`, `pdmd`, `prcm`, `stc`, `MySubaruService` → `AIRPlayer` with `LD_PRELOAD=sbfake4.so framedump.so`.
- GL: host Mesa 26.0.8 bind-mounted (`/opt/swgl/hostlibs` + `hostdri`, `GALLIUM_DRIVER=llvmpipe`); the guest Mesa 3.9 hangs in its JIT.
- AIR runtime env: `WAYLAND_DISPLAY=nestedHA`, `XDG_RUNTIME_DIR=/var/volatile/tmp`, `BUSD_SOCKET=/tmp/busbroker`, `FRAMEDUMP_DIR=/tmp/frames`, `FRAMEDUMP_INTERVAL_MS=1000`. Guest `/tmp` symlinks to `/var/volatile/tmp` (host path: `/mnt/g86v14c/var/volatile/tmp`).
- **Lab binary patches (restore when closing the lab):**
  - `usr/etc/adobeair/bin/AIRPlayer`: PT_INTERP (offset 568) → `/opt/swgl/hb/ld.so`. Backup: `~/fw-intake/AIRPlayer.orig.bak`.
  - `usr/bin/MySubaruService`: NOP at file offset `0xf375d`. Backup: verify/recreate.
  - `usr/lib64/libprcm.so`: jmp at file offset `0x2a1f0`. Backup: `~/fw-intake/libprcm.so.orig.bak`.

## 2. Emulated service bus [V]

- `/dev/service_bus` is emulated by `sbfake4.so` (LD_PRELOAD) over a unix socket broker (`busd`, socket `/tmp/busbroker`).
- **busd protocol:** header `{u32 op, u32 len}` + payload. Ops: `1`=REGISTER(name), `2`=SEND(`dest\0json\0`), `3`=PEEK, `4`=RECV(`u32 maxlen` → delivered bytes), `5`=EXIT. Reply `{u32 status, u32 len}` + payload — **always drain the reply** or the stream desyncs.
- **ioctl contract (type `0x62`):** `nr=1` register · `3` send `{dest*, json*}` · `4` set · `5` wait_receive `{cookie, pad, buf(bitmap 64B)}` · `6` receive `{h*, buf*, len, out*}` (returns `0x11` when more data pending) · `7` control · `8` register_ex `{name*, ..., handle@12}` · `9` register_multi · `0xA` unregister_multi · `0xB` receive_multi.
- **shm tricks [V]:**
  - `/dev/shm/LEGRES_STCL_shm` (323 B): `[0]=2` passes STC `ChkVehicleParamIndata`; `[71]=1` DCM enabled; `[240]` grade; `[241]` destination (`5`=EUROPE).
  - `exfm_shm_001` (15 B): byte8 high nibble `0x20` = boot factor (prcm passes the `Unexpected factor..` gate); byte10 = WUR (`0x80`=Sleep keeps prcm quiet; `WUR=1` triggers a CoLa "component die" storm, ~61k DLT lines/4 s).
- STC confirmation injected via `mqsend2.py` (value `2` into `STC_LIBQUE_NAME_<pid>`, `mq_timedsend` via librt — glibc 2.24 separates `mq_*` into librt).
- `stc` crashes without sbfake4 (ioctl register ENOTTY → SIGSEGV); with sbfake4+broker it runs. `MySubaruService` does not use `/dev/service_bus` directly (shm/mq for STC, vcontainers for DCM/vehicle).

## 3. App (AIRPlayer) observed behavior [V]

- **Registrations (register_ex):** `HOME_COMMON@PRCMService`, `HMI@ServiceManager`, `HOME_COMMON@VehicleParameter`, `HOME_COMMON@SystemInformation`.
- **Only bus SEND the app ever makes** (current instance, log-verified count = 1): `SubscribeOps` (type `Call`, ver 1, minor_ver 1) to `ServiceManager@ServiceManager`:
  `{"msg":{"route":{"type":"Request","from":"HMI@ServiceManager","to":"ServiceManager@ServiceManager","id":"0"},"api":{"name":"SubscribeOps","type":"Call","ver":1,"minor_ver":1,"param":{"target":"api","all":{"overwrite":true},"api":[{"name":"DeviceServiceStatusHistoryProperty","overwrite":true}]}}}}`
- **What the app receives:** at startup a `DeviceServiceStatusHistoryProperty` push (247 B, `OverWriteStatus` from `ServiceManager@ServiceManager`); test pushes sent to `HOME_COMMON@VehicleParameter` are delivered (sbfake4 RECV previews confirm content).
- **DLT flow:** `Director20FHI Start` → `PRCMStateMachine state change null ---> InitialState` → Starling/OpenGL init → `VehicleParameter Service Start on GradeDest` → `SystemInformation Service Start on SystemLanguage` → `Cannot systemInformation language. Launch with default language.` + `startLanguage is us-en by SINF value: -1` (graceful fallback) → `validateInitializeCompleteCheck() isLoadedAllwords:true gradeDest.initialzed:false` (logged only ~3×, then silence). **`VehicleParameter Service Started!` (the completion handler) never fires.** Watchdog keeps ticking; app idle-waits.
- **Frames:** framedump captures 1600×480×4 = 3,072,000 B per frame; **all bytes zero** (verified with byte histogram). UI never paints.

## 4. ServiceContainer ANE RE [V]

- `libHMIsvcontainer.so` (ServiceContainer.ane, ~13.3 MB) has a full `.symtab` (59,590 symbols). In the app it loads r-xp at file offset 0 with LOAD `p_vaddr=0` → **runtime address = load base + vaddr** (observed base `0x7fffe0857000`).
- `vehicleparameter_u::Param_Current_IndataProperty::OnReceiveMessage` @ vaddr `0x4b93f8`, signature `(const char*, const char*, unsigned int)`. Gate sequence:
  1. `json_loads(msg)` != NULL
  2. `ver` present + `json_integer_value` ok
  3. `minor_ver` optional (InitializeMember path)
  4. `valid` present
  5. `param` present and an object
  6. `param.Param_Current_Indata` present and an object
  7. → `decode_STR_Param_Indata(json&, _STR_Param_Indata&)`
- `decode_STR_Param_Indata` fields (13): byte arrays `pid, ppw, mac_addr, bd_addr, serial_no, part_no, ship_date, car_name, car_type, process_assy_no`; ints `car_mode_year, grade, dest_part_no`.
- A parallel `diagcoreservice_u::Param_Current_IndataProperty::OnReceiveMessage` exists @ `0x287cfe` (untested as delivery target).
- **Envelope** (`RouteParser::Encode`, libservice_container.so): `{"msg":{"route":{"type":"<T>","from":"<F>","to":"<T>","id":"<id>"},"api":{...}}}`. Observed types: `OverWriteStatus`, `Request`.
- `ServiceFacade::OnMessage` keys: `api, all, target, param, ver, minor_ver, Call, name, type`. `BaseService::OnMessage`: `SubscribeOps, UnsubscribeOps, ReceiveMessage, ReceiveMessageAnalyze`.
- `BusAdapter::OnMsgReceiveHandler` (ANE `0x4d6daa`): GetMessage loop → `RouteParser::Decode` → on success notifies a listener list (`BusAdapter+0x30`; each `listener->vtbl[2](&_UserEventType{ptr,ptr,dword})`); on Decode failure logs `[Error] OnMsgReceiveHandler : Decode error ...`. **airHA.log stays empty → test messages decode cleanly at this layer.**

## 5. GradeDest AS3 flow [V strings / I semantics]

From `Director20FHI.swf` + ANE `library.swf` strings:

- `framework.vehicleparameter:GradeDest` holds `_vehicleParameter` (type `model.service.vehicle_parameter.vehicleparameter.*`).
- Flow: `_vehicleParameter.start()` → logs `VehicleParameter Service Start on GradeDest` → on completion `vehicleParameterStartHandler` logs `VehicleParameter Service Started!` → subscribes `Param_Current_Indata` (`subscribeParamCurrentIndataRetryTimerHandler`) → data lands in `Param_Current_IndataHandler` (`valid Parameter on GradeDest... grade: / carType:` or `already initialized grade:`) → `gradeDestInitializedHandler`.
- Retry timers exist: `getGradeDestRetryTimer`, `VehicleParameter start retry:`, `ParamCurrentIndata subscribe retry:`; error strings `vehicleParameter is null`, `.start error!!`.
- `gradeDest.initialzed` gates `validateInitializeCompleteCheck()` → **UI stays black until true**.

## 6. ServiceManager RE [V]

- `sm::ServiceBusBC::OnTimerHandler` → `UpdateBusStatusHistory()` → calls **`svc_bus_control` twice** → `ioctl(fd, 0xC0106207, &{u32 cmd, char* buf})`; observed sub-command `0x11`. It enumerates registered services **from the bus** to build the status history.
- **13 CONTROL calls observed** in `sm_sbfake.log`. **sbfake4's case 7 is a stub** (logs hex, returns 0, does not fill the buffer) → the enumeration comes back empty.
- ServiceManager delivers via SET (ioctl `0xC0106204`; sbfake4 routes SET as SEND when p1 looks like JSON): 247 B → `HMI@ServiceManager`, 260 B → `<hash>@ServiceManager` clients.
- `sm::ServiceMonitorImpl::GetServiceStatus` exists; `sc::ServiceFacade::CheckServiceStatus` is linked in.

## 7. Decisive observation test (gdb) [V]

- Breakpoint at runtime `0x7fffe0d103f8` (= base `0x7fffe0857000` + `0x4b93f8`) on `vehicleparameter_u::Param_Current_IndataProperty::OnReceiveMessage`. Address validated in gdb (symbol resolved via ANE `.symtab` + sysroot; valid prologue `push %r12; push %rbp; xor %esi,%esi; push %rbx`).
- Sent a correctly shaped `Param_Current_IndataProperty` envelope **3×** (busd replies st=0; app RECV previews confirm delivery at bus level). **Breakpoint never hit.** App stayed healthy (State R, 5 threads, DLT watchdog advancing). gdb detached cleanly afterwards.
- **Conclusion:** the push reaches the bus layer but is NOT delivered to the VehicleParameter operation handler.

## 8. Inferences [I]

- The app's receive loop pulls the message, but dispatch does not deliver it to the operation: either **no listener is registered** for VehicleParameter (service never completes "start"), or the dispatcher filters before reaching operations (route.to / api.name / service state).
- The service "start" never completes (`Started!` never fires) → GradeDest never subscribes to `Param_Current_Indata` → any data push is ignored.
- Candidate cause: ServiceManager's status history is empty (CONTROL stub) → app never sees VehicleParameter as available → start stalls. **Counter-evidence:** SystemInformation proceeded with a fallback anyway — but it has a timeout/fallback path; GradeDest has none (it needs real grade/dest).
- The test payload shape is correct (passes every ANE gate documented in §4) — had it reached `OnReceiveMessage`, it would have decoded.

## 9. Open gaps [GAP]

1. **CONTROL (0xC0106207) response wire format** — *partially decoded 2026-12-18* (RE of
   `sm::ServiceBusBC::UpdateBusStatusHistory` @0x41bdb0 + the `svc_bus_control` wrapper @0x43826a
   in `service_manager`; the kernel `svc_bus_control` @service_bus.ko 0x58f4 has an unresolved
   jump-table so the consumer side was used):
   - `svc_bus_control(subcmd, ptr)` issues `ioctl(fd, 0xC0106207, &{subcmd, pad, ptr})`
     (dir=READ|WRITE, type=0x62, nr=7, size=16).
   - Subcmd **0x11** (loop body @0x41be35): struct `{1, 4, out_ptr}` → kernel writes a count/size
     to `out_ptr`; UpdateBusStatusHistory re-arms while `out_ptr > 3`.
   - Subcmd **0x12** (@0x41bdf0): `operator new[](count)` then struct `{1, count, buffer}` →
     kernel fills `buffer` = `{count:dword, entries[]}`; each entry = a NUL-terminated service
     name + `_ServiceRegInfo` fields (consumer parses with `strlen` +
     `vector<_ServiceRegInfo>::emplace_back`).
   - **Inferred entry layout [I]** (parse loop @0x41bee0): the raw buffer is walked with a
     **0x28 (40-byte) stride**; each entry ≈ `{dword @0 (len/offset), name @8 (NUL-terminated,
     read via strlen), status dwords}`, copied into `_ServiceRegInfo` fields `+0x20`/`+0x24`.
     Buffer = `{count:dword @0, entries[] @4}`.
   - **Still [GAP]:** confirm the 0x28 stride is the raw-buffer stride (not the parsed-vector
     stride), the exact status-field offsets, and the 0x12 return-value semantics (consumer does
     `cmp $0x11`). Required before implementing case 7 in sbfake4.
2. **What exactly completes the service "start"** (`vehicleParameterStartHandler`): provider connection? ServiceManager status? first data?
3. **Who registers as BusAdapter listeners and when** (operation registration timing vs. service start).
4. Whether dispatch filters by `route.to` or by `api.name`→service; whether the message lands in `diagcoreservice_u` instead (breakpoint not tried).
5. Valid `grade` / `dest_part_no` values for a real car (which values make GradeDest accept).
6. **Interaction path** (Wayland seat / ivi_input → bus): classes RE'd (`MuteStatusProperty`, `ChangeSoundModeAUXOps`) but nothing implemented.

## 10. Next steps (ordered)

1. ~~gdb observation breakpoints~~ **DONE 2026-12-18**: BusAdapter::OnMsgReceiveHandler hits
   (6×) but ServiceFacade::OnMessage + VehicleParameter/diagcore operations never hit →
   message reaches the bus adapter but is not dispatched (only PRCMServiceUser is a listener).
   See §8.
2. **IN PROGRESS** — Reverse the CONTROL response format → **protocol decoded (§9 gap 1 + §13)**;
   remaining: exact `_ServiceRegInfo`/history entry layout. Before the full sbfake4/busd
   implementation, a bounded hypothesis test is planned: **fake-history push** (§13).
3. If start still stalls: trace the native service-start path (`ServiceFacade::CheckServiceStatus` / connection handshake).
4. Once data flows: confirm `gradeDest.initialzed:true` + non-zero frames, then tackle input injection (Wayland seat) for radio-like interaction.

**Route A (PRCM/power via slc_emulator) — DONE, negative for the HMI goal: see §12.**

## 11. Tooling [GAP → migration]

Lab scripts/sources live in the private workspace `~/fw-intake/hmi-build/` (`busd.c`, `sbfake4.c`, `framedump.c`, `pruebaH25..H44.sh`, `mqsend2.py`, `patch_ms.py`, `patch_libprcm.py`, `miniprov.py`, `sendsend.py`, `cand1..3.json`). Per CONTRIBUTING §5 they should move to `tools/hmi-emulation/` with a README. **Binaries/firmware/personal data never go into the repo.**

## 12. Route A experiment — PRCM/power activation via SlaveController emulator (2026-12-18, after the gdb round)

User picked the PRCM/power route (simulate power-on). The VM-bench note
(`2026-12-18-vm-prcm-activation-findings.md`, PR #56) already verified that power chain in the
QEMU guest; this experiment replays it against the host-chroot HMI lab.

### [V] 1. The power event reaches exfm and starts the PRCM phase machine
- `tools/vm-emulation/slc_emulator.py` (SlaveController, UART-over-TCP, listens on
  `0.0.0.0:54534`; host `lo` carries the `172.16.21.2/32` alias exfm dials).
- The lab `exfm` (pid 1008680) **connected without a restart** (it re-dials), received frame
  `200100000000000000` (h=0x20 Change_Power_State_Req, j=1) and **acked with 11 bytes**
  (`0000000000000000004012`).
- `prcm/current_phase/1` was created (pre-experiment mkdir count = 0) → phase machine started.
  exfm rewrote `exfm_shm_001`: byte0=1, byte8 bootFactor `0x20→0x10`, byte10 WUR
  `0x80(Sleep)→0x03`, byte11 power=1.

### [V] 2. The host-chroot lab has no components → CoLa storm + phase machine stalls
- With WUR≠Sleep prcm expects running components: `Detect Component Die! : vr_ddfw / vrh / vr /
  key` + `TimeoutActionRestartComponent` loop (~400 die events per log window).
- `current_phase` stays at `1` (never reaches /2 or /3): the components prcm tries to start do
  not exist in this image/lab.
- prcm made **zero bus SENDs** during the storm → it does not broadcast component state to HMI.

### [V] 3. The app consumes nothing (the underlying blocker stands)
- AIRPlayer (1130969) stays idle: DLT is watchdog-only (`cyclicResetWatchdogTimer ret:0`), no
  gradeDest/PRCM/ComponentState activity, `gradeDest.initialzed:false` unchanged.
- The app's PRCM client never subscribes to `eventComponentStateChanged` (zero SENDs to
  `PRCMService@PRCMService`) — consistent with §8 (service framework never completes start).

### Conclusion [I]
The power route works mechanically (slc→exfm→ioc_Notify→prcm phase machine) but does NOT unblock
the HMI in the host-chroot lab: (a) missing components stall the phase machine and cause the
storm, (b) prcm never broadcasts over the bus, (c) the app's PRCM client is not subscribed
anyway. The real gate remains the app-side service-framework initialization (§8), not power.

### Side effects / lab state [GAP]
- After the experiment exfm overwrote the shm boot factor (0x20→0x10) and WUR (0x80→0x03); prcm
  is in a restart storm. Rollback = restart exfm/prcm and re-set boot factor 0x20 / WUR Sleep.
- [GAP] Which power-state value (j) / sequence drives phase progression in a lab that HAS the
  components; only j=1 tested here.
- **Lab environment note [V]:** the host also runs a QEMU VM (`qemu-system-x86` pid 858269, the
  VM bench of `2026-12-18-vm-prcm-activation-findings.md`) sharing the `172.16.21.2/32` `lo`
  alias. Both the host-chroot `exfm` and the VM-guest `exfm` target `172.16.21.2:54534`; in this
  run the host-chroot exfm connected to the host-side emulator without a restart (it re-dials).

## 13. DeviceServiceStatusHistory wire contract (RE 2026-12-18, option-B prep)

RE of the encoder (service side) and decoder (consumer side) of
`DeviceServiceStatusHistoryProperty`, all inside `service_manager` (dynamic symtab via `nm -D`).

### [V] Decoder (consumer side, `sc::DeviceServiceStatusHistoryProperty`)
- `OnReceiveMessage` @0x436de0: `json_loads` the message; reads `ver` (int), `minor_ver` (int),
  `valid`, `param`, and a `status` key; then array ops.
- `decode_DeviceServiceStatusHistoryInfo` @0x436970 reads from `param`:
  `device` (string), `services` (array), `reg_cnt` (int), `unreg_cnt` (int).
- Per-entry reads over `services[]`: 2 × (`json_array_get` + `json_string_value` + `strlen`)
  and 2 × (`json_array_get` + `json_integer_value`) → **2 strings + 2 ints per entry**.

### [V] Encoder (service side, `servicemanager_s::DeviceServiceStatusHistoryProperty`)
- `encode_DeviceServiceStatusHistoryInfo` @0x418d20: `json_pack` with "s"/"i" formats;
  `json_object_set_new` keys `device`, `services` (json_array + append), `reg_cnt`, `unreg_cnt`.
- Related: `OnUpdate` @0x419630, `OnInitialize` @0x418c60, `Setstatus` @0x41a860,
  `Getstatus` @0x41a880. `sm::ServiceMonitorImpl::get_service_status` @0x41dcf0 feeds it.

### [V] The history the app actually receives is EMPTY
- The app's only ServiceManager RECV (sbfake37.log) is ~247 B total; the 200-char sbfake4
  preview ends at `"minor` → the param tail is ≈47 B, consistent with
  `{"reg_cnt":0,"unreg_cnt":0,"services":[]}` (no services listed).

### [I] Why this matters (hypothesis link)
- miniprov registered `VehicleParameter@VehicleParameter` (handle 146) yet the app never
  started the service — consistent with the app's provider visibility flowing through
  ServiceManager's (empty) history rather than raw bus registration. UNCONFIRMED.

### [GAP]
- Exact per-entry field names/order (2 strings + 2 ints observed — likely
  service_name/device/status/+1; per-entry `json_object_get` keys were not captured, entries
  may be positional arrays).
- Whether the app's service-start logic consumes history UPDATES at runtime (the test below
  targets exactly this).
- Sender validation: does the app accept an OverWriteStatus push from a connection other than
  ServiceManager's?

### Planned bounded experiment — fake-history push
Push a populated `DeviceServiceStatusHistoryProperty` (type Property, route OverWriteStatus,
from `ServiceManager@ServiceManager`, to `HMI@ServiceManager`) via `sendsend.py`, with a
best-guess param (`device`, `reg_cnt`, `unreg_cnt`, `services[]` entries of
[str, str, int, int]). Outcome matrix:
- app reacts (services start / gradeDest progresses) → hypothesis confirmed + lightweight unblock;
- decode error in sbfake/DLT → format feedback, adjust entries;
- ignored → inconclusive → pivot to root cause (option C: native service-start completion).

### Experiment run (2026-12-18) — fake-history push: received, NO reaction
- Pushed (via `sendsend.py`, `routed=0`, 563 B) an `OverWriteStatus`
  `DeviceServiceStatusHistoryProperty` to `HMI@ServiceManager` with a populated param:
  `device="HU"`, `reg_cnt=3`, `unreg_cnt=0`, `services[]` of **3 OBJECT entries**
  `{"service_name","device","status","multiservice"}` (VehicleParameter / SystemInformation /
  PRCMService). Note: used object entries (codebase vcontainer convention) rather than the
  positional `[str,str,int,int]` the decoder's `json_array_get` pattern hinted at — entry
  shape remains UNVERIFIED.
- **Result:** app (1130969) **RECV'd it** — sbfake4 logged
  `RECV content={"msg":{"route":{...OverWriteStatus...},"api":{"name":"DeviceServiceStatusHistoryPropert...`
  at t=401760.844 — **no decode/JSON error**, but **no reaction**: no new app DLT after the
  push (only the 10:13 startup sequence + CoLa storm), `gradeDest.initialzed` still false, no
  service-start re-trigger.
- **Delivery CONFIRMED:** busd reply `routed=0` means destination found (`routed = d ? 0 : 1`,
  `busd.c:155`). sbfake4 logged `RECV h=237954000 len=4096 -> delivered=563 more=0` — the 563 B
  push landed on the app's `HMI@ServiceManager` bus connection. The app polls **4 bus handles**
  (h=237954000 / 237953616 / 242546272 / 245843152); the push reached one. So the bytes reached
  the app's bus layer cleanly.
- **Positional-format retry NOT delivered:** a second push with positional entries
  `[str,str,int,int]` returned `routed=1` → busd reported **destination not found**
  (`HMI@ServiceManager` not in the registry at that instant), even though the app process was
  alive (DLT watchdog still logging). Lab-registration instability — this retry is invalid as a
  format test.
- **Interpretation [I]:** inconclusive for the hypothesis, with confounds:
  1. **Timing** — the service-start decision appears to happen at APP STARTUP; a history
     update pushed post-startup cannot re-trigger it. A valid test needs the history present
     AT startup (→ requires the CONTROL impl so `service_manager` has it when the app starts).
  2. **Dispatch** — the §8 gdb finding (BusAdapter receives but never dispatches to
     `ServiceFacade`/op handlers) likely also drops this push: the bytes reached the bus layer
     (`delivered=563`) yet produced zero native reaction.
- **Refined conclusion [I]:** because a *delivered* populated history produced no reaction,
  option B (populated history at startup) will probably NOT unblock either — the bottleneck is
  the app-side **native dispatch / service-framework start**, not the history content. This
  shifts weight toward option C (root-cause why only `PRCMServiceUser` is a BusAdapter listener
  and the VehicleParameter/ServiceFacade handlers never fire).
- **Next:** pivot to option C — determine what registers the BusAdapter listeners / completes
  the service-framework start. Entry/`_ServiceRegInfo` layout remains a GAP only if B is
  attempted anyway.

## 14. Option C reconnaissance — native dispatch machinery (2026-12-18)
`libservice_container.so` (280 KB, **not stripped**; `.text` VMA base `0x3000412de0`, symbols
carry a `0x3000xxxxxx` prefix) holds the whole service-framework. Key dynamic symbols:
- `sc::BusAdapter::OnMsgReceiveHandler` `0x30004186e0` — the bus **router**.
- `sc::ServiceFacade::{Initialize 0x300041ff40, Start 0x3000420f50, Stop 0x300041f9c0,
  Subscribe 0x300041fd90, OnMessage 0x3000427b50, CheckServiceStatus 0x3000427460}`.
- `sc::BaseService::AddEventListener 0x3000415ff0` / `BaseOperation::AddEventListener
  0x300041cec0` (+`RemoveEventListener`) — listener registration.
- `sc::BaseBuilder::MakeBusAdapter 0x30004284b0`.

**[V] `OnMsgReceiveHandler` is a route-type router.** Its disasm references the envelope route
keys (`"from"`,`"to"`,`"id"`,`"type"`,`"api"`) and the route-type strings `Request`, `Response`,
`Status`, `OverWriteStatus`, `Get`, `OverWriteRequest`. So it parses the JSON route and branches
on `route.type`. The fake history push used `OverWriteStatus`; it reached this router (bytes
delivered) but produced no native reaction → the failure is **downstream of routing**, in
delivery to the concrete property/operation handler.

**[V] `ServiceFacade::Start` / `CheckServiceStatus` are coupled to the history status.** Their
disasm references the strings `@ServiceManager`, `DeviceServiceStatusHistoryProperty`,
`basic_string::append` (and `is_valid()` in `Start`). So the service-start path builds/queries
something around `DeviceServiceStatusHistoryProperty@ServiceManager` — i.e. **the service "start"
gates on the DeviceServiceStatusHistory status from ServiceManager.**

**[I] This refines the B/C picture (do NOT read it as "B is dead").** The §13 fake push failed on
**timing**, not necessarily on the hypothesis: the app checks the history **at startup**, whereas
the push arrived post-startup. The coupled start means a *valid history present when the app
queries it* is plausibly the real unblock. Two viable routes:
- **B (CONTROL impl):** make `service_manager` answer CONTROL `0xC0106207` so its history is
  populated → the app's `Start`/`CheckServiceStatus` sees a valid status at startup. Bigger effort;
  `_ServiceRegInfo`/CONTROL response layout still a GAP.
- **C (start gate RE):** pin down exactly what `Start`/`CheckServiceStatus` require (the
  `is_valid()` check + the `…@ServiceManager` query/response) and what makes it pass — this tells
  us the minimal condition B must satisfy.

**[I] Where C must look next:** the §8 gdb fact (only `sc::PRCMServiceUser` is a listener;
`ServiceFacade::OnMessage` + VehicleParameter handlers never fire) points at **listener
registration / service-start completion**, not routing. Concretely: who calls
`BaseService/BaseOperation::AddEventListener` for the VehicleParameter & DeviceServiceStatusHistory
clients, and what gate in `ServiceFacade::Start`/`CheckServiceStatus` keeps their start from
completing. This is the deep-RE target for unblocking the HMI.

### 14b. The gate mechanism — `CheckServiceStatus` dissected (2026-12-18)
`sc::ServiceFacade::CheckServiceStatus` (`0x3000427460`) flow (from disasm + PLT-resolved calls):
1. Builds the string `"DeviceServiceStatusHistoryProperty"` + appends `"@ServiceManager"`
   (`basic_string::_M_append`).
2. `sc::SCManager::GetObject(<built name>)` then `sc::BaseService::GetOperationObj(
   "DeviceServiceStatusHistoryProperty")` → the property object.
3. `pthread_mutex_lock` → **`sc::DeviceServiceStatusHistoryProperty::Getstatus(
   std::vector<sc::_DeviceServiceStatusHistoryInfo>&)`** → `pthread_mutex_unlock`. This reads the
   property's current history vector.
4. Compares the fetched vector against the previously-stored one (loop of `cmp`/`memcmp` over
   `_DeviceServiceStatusHistoryInfo` fields, incl. `+0x8` and `+0x34`); on change it emits a
   `boost::signals2` signal carrying `servicemanager::ServiceState`.

**[V] Conclusion:** the app's service state machine is driven by the
`DeviceServiceStatusHistoryProperty` vector. The vector is populated by bus messages delivered to
the property's `OnReceiveMessage`; `CheckServiceStatus` polls it and fires `ServiceState` on
change. The §13 fake push reached the bus layer but did **not** change this vector (no reaction) →
either the entry format was rejected or the message never reached `OnReceiveMessage` (the §8
dispatch gap). **Minimal unblock condition:** get a correctly-shaped history into that vector
(at startup, via ServiceManager/CONTROL — option B — or a valid push once dispatch/format are
proven). This is the concrete target.

### 15. Stabilization run + app-startup wire trace + push round 2 (2026-12-18, afternoon)

**[V] Lab stabilization.** Root causes of the dead lab found + fixed:
- `dlt-daemon`/`dlt-receive` were in an R-state spin (~18% CPU each) and the DLT log had stopped
  growing; log had ballooned to **3.3 GB** (mostly CoLa-storm junk). Fix: kill both by PID,
  truncate log, relaunch `dlt-daemon -d` + `dlt-receive -a localhost >> dlt_air33.log` inside the
  chroot. DLT capture restored (lab chatter runs hot: ~3.6 MB/s of `PRCM DC1- control response`
  + `SRMA 8APM log info` — noisy but functional).
- The app's earlier `exit 101` (~60 s after start) did **not** reproduce after stabilization: two
  consecutive AIRPlayer runs stayed alive (parent + 100 %-CPU softpipe render child), steadily
  producing 1600x480 frames. The exit was tied to the dead-DLT/registration window, not a app bug
  per se. **[GAP]** exact 101 trigger never captured (DLT was dead at the time).

**[V] App-startup bus wire trace (sbfake4 log).** Every AIRPlayer start does exactly:
1. `REG_EX "HOME_COMMON@PRCMService"` (handle N)
2. `REG_EX "HMI@ServiceManager"` (handle N+1)
3. `SEND "ServiceManager@ServiceManager"` with
   `{"msg":{"route":{"type":"Request","from":"HMI@ServiceManager","to":"ServiceManager@ServiceManager","id":"0"},
     "api":{"name":"SubscribeOps","type":"Call","ver":1,"minor_ver":1,
     "param":{"target":"api","all":{"overwrite":true},
     "api":[{"name":"DeviceServiceStatusHistoryProperty","overwrite":true}]}}}}`
   → **`routed=1` every single time** (see discrepancy below).
4. `REG_EX "HOME_COMMON@VehicleParameter"`, `REG_EX "HOME_COMMON@SystemInformation"`.

**[V] busd pending/flush mechanism.** busd logs `SEND sin ruta -> PENDIENTE para '<name>' (N en
espera)` and later `flush pendiente -> <name> (qlen=M)`: sends to not-yet-registered destinations
are queued and flushed when the destination registers. **This is how the app still receives the
history OverWriteStatus despite the failed SubscribeOps.**

**[V] The history ServiceManager sends is EMPTY.** App RECVs one
`OverWriteStatus` from `ServiceManager@ServiceManager` (246 B = envelope +
`{"reg_cnt":0,"unreg_cnt":0,"services":[]}`). Consistent with §13/§14b: empty history vector →
`gradeDest.initialzed:false` → all frames 100% black (verified byte-wise: 0/3072000 non-zero).

**[GAP] routed=1 discrepancy.** The app's SubscribeOps SEND to `ServiceManager@ServiceManager`
consistently returns `routed=1` (busd "destination not found"), yet `ServiceManager@ServiceManager`
IS registered (`REG_EX -> broker handle=100`, sm sbfake log) and a direct `sendsend.py` probe to the
same name returns `routed=0`, with busd logging `SEND routed: -> ServiceManager@ServiceManager
(fd=5, qlen=1)`. Same busd, same name, different result by client path (sbfake4 preload vs direct
socket). Not yet explained; does NOT block history delivery (pending/flush covers it).

**[V] Push round 2 (positional format, app alive).** With the app stable + registered, re-sent the
positional-entry payload (`services: [["VehicleParameter@VehicleParameter","HU",1,0], ...]`,
419 B) to `HMI@ServiceManager`: busd `SEND routed ... (fd=7, qlen=1)` + `RECV: entregados 419
bytes` — **delivery confirmed at the bus layer**, app alive the whole time. Result: **zero
reaction** — frames still 100% black, no gradeDest change, no new dispatch. Combined with §13
(round 1, object format, also delivered, also no reaction): **runtime OverWriteStatus pushes do not
reach the property's vector** — consistent with the §8 dispatch gap (BusAdapter receives,
`ServiceFacade::OnMessage` never fires) and/or the startup-only sampling of §14b.

**[I] Net conclusion.** The unblock condition stands (valid history in the vector **at startup**).
Two sub-problems remain, both pointing at option B:
1. ServiceManager's own history is empty because CONTROL `0xC0106207` subcmds 0x11/0x12
   (`UpdateBusStatusHistory`) are unimplemented in sbfake4 (case 7 = hex-log + `return 0`).
2. Even a correctly-shaped push is not dispatched at runtime (§8 gap), so pushing cannot substitute
   for startup-time population until dispatch is proven.
**Next step (option B):** implement CONTROL 0x11/0x12 in sbfake4 returning the registered-service
list in the `_ServiceRegInfo` layout (stride 0x28, name@+8 — layout still **[GAP]**), restart
`service_manager` so it populates its history, then relaunch the app and watch `gradeDest` flip.

### 16. Rendering chase — passive provider, app exit-101, VehicleParameter schema (2026-12-18, late)

**Goal pivot (user):** the bench is a **platform to test app-SW / wireless-AA / aesthetic mods**;
milestone 1 = the HMI renders. This section chases *what makes GradeDest draw*.

**[V] `miniprov.py` is passive.** It registers `VehicleParameter@VehicleParameter` +
`SystemInformation@SystemInformation` on busd and logs everything received, but **never sends
data**. `miniprov.log` shows **zero requests from the app** (only lab probes). → the app
subscribes but receives no vehicle parameters.

**[V] The app does not poll VehicleParameter.** No app request ever reached miniprov → the app
expects provider **pushes** (or a different mechanism), not request/response.

**[V] App-startup DLT trace** (ECU2, context `AIR-`, appIDs `2AIR`/`2BHM`/`2AHM`/`8APR`):
`AIRPlayer starting` → Wayland window 1600x480 → `Director20FHI Start` →
`SystemdWatchdog.start()` + `cyclicResetWatchdogTimer() ret:0` → `PRCM_init` +
`PRCMStateMachine null→InitialState` → Starling/OpenGL init → **`VehicleParameter Service Start
on GradeDest`** → **`SystemInformation Service Start on SystemLanguage`** → (some runs)
`validateInitializeCompleteCheck() isLoadedAllwords:true`.

**[V] App exits 101 recurrently, variable timing:** pid 2914487 ~60 s; 1089334 **53 s (WITH the
injected history — never reached validateInitializeCompleteCheck)**; 1284478 **167 s (clean)**.
Not a segfault (dmesg clean for AIRPlayer; the RecvBus/stc segfaults are old). Exit trigger not
captured — the app goes silent on DLT before exiting.

**[V] VehicleParameter service schema** (`libVehicleParametersvcontainer.so` dynamic symbols):
operations/params `Param_Can`, `Param_Meter`, `Param_Indata`, `Data_CPRMKey`, `Param_line_sp`,
`Param_metadd_sp`; state `vehicleparameter_s::Stc_StateProperty::Setstate(EN_ActStatus)`.
**No obvious "grade"/"dest" field** — [GAP] which field feeds GradeDest + its wire format.

**[V] DLT lab storms (noise, not causal):** prcm CoLa `Detect Component Die!` × ~15 components
(TravelLinkService, tcf_dcmbridge, sxedl, vlm, naviservice, MySubaruService, starlinkservice, …)
+ `TimeoutActionRestartComponent`; prcm `DC1- control response`; srm `8APM log info`. Log
ballooned to 2.3 GB; storms intermittently stall (log stops growing) which hides app logs.

**[I] Rendering-gap hypothesis:** GradeDest draws only with vehicle data (grade/dest) that nothing
currently provides (miniprov passive). Two open problems gate the render: **(1)** keep the app
alive past exit-101, **(2)** feed the correct VehicleParameter data at/before startup. Both need
RE + a data provider; outcome uncertain.

**[GAP] Remaining:** the exit-101 trigger; the VehicleParameter grade/dest field + wire format;
whether the app samples history/data only at startup; a stable DLT capture path.

### 17. GradeDest RE breakthrough — fields, handler, retry; app never sends to VehicleParameter (2026-12-18, late)

Strings de `Director20FHI.swf` (Robotlegs + SwiftSuspenders AS3 app) revelan el flujo de
GradeDest:
- Arranque: `VehicleParameter Service Start on GradeDest` → `vehicleParameterStartHandler()` →
  `VehicleParameter Service Started! on GradeDest`.
- Subscribe: **`subscribeParamCurrentIndata`** con **retry** —
  `subscribeParamCurrentIndataRetryTimerHandler`, `getGradeDestRetryTimer` ("is null"),
  `VehicleParameter start retry`, `ParamCurrentIndata subscribe retry`.
- Handler: **`GradeDest.Param_Current_IndataHandler`** procesa la api **`Param_Current_Indata`**
  (`STR_Param_Indata`). Campos logueados: **`grade:`**, **`carType:`** (también `car_type`,
  `defaultCarType`, `_carType`), **`dest_part_no:`** (`destPartNo`).
- Gate: **`gradeDest.initialzed:`** + `gradeDestInitializedHandler`;
  `validateInitializeCompleteCheck() isLoadedAllwords:`. Estado: `state.transition.hmi`,
  `gradeDest`; mediador `FilePrivateNS:GradeDest`, `GradeDestEvent`.
- View modes del app: Starlink, Sxmtravellink, StatusBar, **AndroidAuto** (`VIEW_MODE_ANDROIDAUTO.swf`).

**[V] The app NEVER sends to VehicleParameter.** sbfake across all runs: the only app SEND
destination is `ServiceManager@ServiceManager` (the §13 SubscribeOps). No SEND to
`VehicleParameter@VehicleParameter`, no Param_Indata traffic. → GradeDest's VehicleParameter
client **never reaches the bus-send stage** (stuck in start/retry), so miniprov never sees a
subscribe and can never answer it.

**[I] exit-101 hypothesis:** the `subscribeParamCurrentIndata` retry never succeeds → the app
gives up → exit 101 (variable 53–167 s ≈ retry budget). Consistent with the injected-history run
dying fastest (53 s).

**[I] Root-cause coupling:** the VehicleParameter client start likely depends on service
discovery (ServiceManager history — empty because CONTROL is unimplemented, §15) and/or the §8
dispatch gap. Feeding Param_Current_Indata data probably requires fixing discovery/dispatch FIRST —
a raw push likely won't be consumed (same reason the §13 history push did nothing).

**[GAP]** exact `Param_Current_Indata` wire format; why the client never sends (discovery? sc::
service-start?); whether a data push reaches the handler given §8.

---

## §18 — RE profundo del arranque `sc::`: dónde muere el cliente VehicleParameter
*(libservice_container.so, no stripped; `.text` VMA base 0x3000412de0)*

**[V] Ruta de arranque (reconstruida por desensamblado + strings):**
- `ServiceFacade::Initialize(char const*)` @0x300041ff40 → `SCManagerInstance::Instance()` →
  arma un serial (`GetSerialString` + `_M_append`) → `SCManager::GetObject(string)` →
  **`SCManager::Initialize(BaseBuildImpl*)`** → `cmpl $0x1,0xc0(%rbx)`; si `0xc0!=1` setea
  **`0xc4=1`** y devuelve 1. `0xc4` es el gate "inicializado".
- `ServiceFacade::Start()` @0x3000420f50 → `test 0xc4`: **si no está seteado, devuelve 0 (no-op)**.
  Si está: `SCManager::GetObject(GetName())` (**aborta si null**) → `SCManager::Setup(name)`
  (**aborta si <0**) → si `0xc0==1`, arma `<name>@ServiceManager` (rodata 0x3000434d05) y lo
  re-`GetObject` en un bucle con deadline (`movabs 0x7fffffffffffffff; sub ts; cmp $0xe`).
- `BaseService::StartService(sfw::EventThread*&)` @0x3000416c80 → **`svc_bus_register_ex`**
  (el REG_EX que se ve en sbfake) → lanza **`sfw::EventThread`** (`EventThread::Run`, bucle de
  mensajes) → `svc_bus_unregister` al teardown. Strings de log: `RegisterService error`,
  `new sfw::EventThread error`, `thread_obj_->AddEventListener error`, `receiver_ == NULL`,
  `Decode/Encode error`, `fktid error or not found operation`.
- `ServiceSubscriber::Subscribe(_OverwriteKind, BaseService*, BaseOperation*)` @0x3000427ba0
  construye el literal **`SubscribeOps`** (12 B) = el mensaje §13 que el app envió a
  `ServiceManager@ServiceManager`. El subscribe de VehicleParameter (`Param_Current_Indata`) es
  otra llamada que **nunca se dispara**.

**[V] Todo el arranque está acoplado al SCManager in-process + los objetos `<svc>@ServiceManager`.**
`Start` aborta salvo que `SCManager::GetObject("<svc>@ServiceManager")` resuelva; `Initialize`
siembra el SCManager vía `SCManager::Initialize`. En el lab la history de estado de ServiceManager
está vacía (CONTROL sin implementar, §15), así que la vista de descubrimiento del app ("qué está
arriba") está vacía.

**[I] Causa raíz (refinada):** el cliente VehicleParameter nunca llega al envío al bus porque su
start/subscribe está gateado por descubrimiento/disponibilidad de servicio — el app no ve
VehicleParameter como "activo" (history vacía / SCManager), así que `subscribeParamCurrentIndata`
se queda en retry y nunca emite un SEND → exit 101. Consistente con §17 y explica por qué un push
de datos en crudo tampoco se consumiría.

**[GAP]** el gate exacto que retiene `subscribeParamCurrentIndata` (¿`0xc4` nunca seteado? ¿
`SCManager::GetObject` null? ¿una espera de descubrimiento?). **Ruta de confirmación = opción B:**
implementar CONTROL `0x11/0x12` en sbfake4 para que ServiceManager puebla su history → el app
descubre servicios → el cliente empieza a suscribirse. El layout `_ServiceRegInfo` sigue [GAP] (§15).

## §19 — OPCIÓN B CONFIRMADA: CONTROL 0x11/0x12 poblado → el app descubre VehicleParameter (2026-12-18, noche)

### Qué se implementó
- **busd**: op nueva `6` (LIST) — devuelve `{u32 count}{name\0}...` con todos los nombres vivos registrados.
- **sbfake4**: `case 7` (CONTROL `0xC0106207`) real:
  - `0x11` GET_SERVICE_STATUS_BUFF_SIZE → escribe `4 + Σ(8+len+8)` en out_ptr.
  - `0x12` GET_SERVICE_STATUS → rellena `{u32 count, entradas[]}`; entrada = `{u64 len, nombre[len], u32 st1=1, u32 st2=0}`.
- Rebuild en **hmi-base5** (gcc 6.3 / glibc 2.24): el gcc 15.2 del host generaba refs `GLIBC_2.34` que el chroot (ADIT/Genivi6, glibc ≤2.24) rechaza al cargar (`version GLIBC_2.34 not found`). Los binarios nuevos exigen solo GLIBC_2.2.5/2.14/2.17.
- Limpieza del lab: el tmpfs `/var/volatile/tmp` estaba al **100%** (frames/ 1.9G + 12 `core.RecvBus.*` + `dlt_air33.log` 2.3G) → el `ENOSPC` del `logf` de sbfake4 ocultaba todo rastro. Limpieza → 12% usado.

### [V] Flujo verificado end-to-end (el breakthrough)
1. AIRPlayer registra `HMI@ServiceManager` + `HOME_COMMON@PRCMService`.
2. El app envía `SubscribeOps` a `ServiceManager@ServiceManager` pidiendo `DeviceServiceStatusHistoryProperty`.
3. **Eso dispara en service_manager**: `CONTROL 0x11 → BUFF_SIZE=754`, luego `CONTROL 0x12 → STATUS=18 entradas` (sbfake4 responde desde el LIST de busd).
4. service_manager arma la history (1085 B JSON) + `SET → SEND` a `HMI@ServiceManager`.
5. El app la **RECIBE** (`RECV ... DeviceServiceStatusHistoryProperty`, delivered=1084).
6. El app **reacciona al descubrimiento**: registra `HOME_COMMON@VehicleParameter` (handle 119) + `HOME_COMMON@SystemInformation` (120).
7. **El app ya no crasheа**: vivo >260 s (antes: exit-101 recurrente a los 53–167 s).

Esto confirma la causa raíz de §17/§18: el cliente VehicleParameter del app estaba gateado por un descubrimiento vacío (history/SCManager). Con la history poblada vía CONTROL, el app descubre el servicio + monta su endpoint cliente.

### [I] Estado actual / siguiente paso
- El app queda en `WAIT_RECV` — esperando datos de VehicleParameter. Aún **no** envía ningún request a `VehicleParameter@VehicleParameter` (miniprov pasivo: sin RECV nuevo).
- st1=1/st2=0 bastó para el descubrimiento (el app aceptó la history + registró endpoints). La semántica exacta de esos estados sigue [GAP].

### [GAP]
- Cómo recibe el app `grade/carType/dest_part_no`: ¿push a `HOME_COMMON@VehicleParameter` vs subscribe explícito?
- Formato wire de `Param_Current_Indata` + valores válidos de grade/carType/dest.
- Siguiente paso: proveedor activo (push `Param_Current_Indata`) → GradeDest renderiza (hito 1 de la plataforma).

## §20 — Hacia el render: formato de datos extraído + el gate exacto del subscribe (2026-12-18, tarde)

Sesión de RE profundo del lado **consumidor** (el app): qué datos necesita, en qué formato vienen
y por qué el app **no llega a suscribirse** a `Param_Current_Indata` aunque ya detecta el servicio.

Binario RE: `/mnt/g86v14c/usr/etc/hmi_contents/extdir/ServiceContainer.ane/META-INF/ANE/Linux-x86-64/libHMIsvcontainer.so`
(13 288 240 B, **not stripped, con debug_info** — la fuente principal de esta sección).

### [V] Formato wire de `Param_Current_Indata` (extraído del decode real, no de strings)

`vehicleparameter_u::Param_Current_IndataProperty::decode_STR_Param_Indata(json_t*, vehicle_parameter::_STR_Param_Indata&)`
@**0x4b8d70**. Las 13 claves JSON que espera:

```
pid, ppw, car_mode_year, mac_addr, bd_addr, serial_no, part_no,
ship_date, car_name, grade, dest_part_no, car_type, process_assy_no
```

- GradeDest (SWF `Director20FHI.swf`, clase `framework.vehicleparameter:GradeDest`) consume
  **`grade`, `car_type`, `dest_part_no`** (+ fallbacks `defaultGrade`/`defaultCarType`, layout
  `layoutList_for_BaseGrade`). Handler: `GradeDest.Param_Current_IndataHandler`.
- Envelope del mensaje (mismo patrón que la history): `{"msg":{"route":{"type":"OverWriteStatus",
  "from":"VehicleParameter@VehicleParameter","to":"HOME_COMMON@VehicleParameter","id":"0"},
  "api":{"name":"Param_Current_Indata","type":"Property","ver":1,"minor_ver":1,"valid":true,"param":{...13 claves...}}}}`.
- Decode del history confirmado: `sc::DeviceServiceStatusHistoryProperty::decode_DeviceServiceStatusHistoryInfo`
  lee `device`, `services[]`, `reg_cnt`, `unreg_cnt` (+ envelope `ver/minor_ver/valid/param`).

### [V] El app SÍ detecta el servicio — DLT lo prueba

`dlt_air33.log` (contextos `2AHM`/`2BHM`):
```
VehicleParameter Service Start on GradeDest
validateInitializeCompleteCheck() isLoadedAllwords:true gradeDest.initialzed:false
```
- El evento "service start" **dispara** (la opción B funciona a nivel de evento).
- AllWords: recursos presentes en el rootfs (`usr/etc/hmi_contents/resource/allWords/*.xml`) y
  `isLoadedAllwords:true` → **no son el bloqueo**.
- **`gradeDest.initialzed` se queda en `false`** → GradeDest nunca renderiza.

### [V] Trace de bus: el app nunca se suscribe ni pide datos

`sbfake37.log` completo (app pid 3076532): `REG_EX` PRCMService/HMI@ServiceManager/VehicleParameter/
SystemInformation + 1× SEND (SubscribeOps history) + RECV history + **nada más** (solo WAIT_RECV).
- Push de prueba manual (script Python al broker con `sudo -n`, el socket es de root):
  `Param_Current_Indata` a `HOME_COMMON@VehicleParameter` → **entregado por el bus** (delivered=273)
  pero **cero reacción** del app. [I] El router `sc::` descarta mensajes de property a la que no se
  está suscripto → sin subscribe no hay consumo de datos. El candado es el subscribe, no los datos.

### [V] Gate exacto del subscribe — `sc::ServiceFacade::Start()` (ANE del app)

`ServiceFacade::Start()` @**0x4d8a64** — cascade de 4 gates antes de `ServiceSubscriber::Subscribe`
@0x4dbe24 (el que emite el `SubscribeOps` real):
1. **`0xc4` ≠ 0** (flag initialized). Lo setea `ServiceFacade::Initialize` @0x4d853a
   (`movb $0x1,0xc4` @0x4d8701, tras `SCManager::Initialize(BaseBuildImpl*)`).
2. **`SCManager::GetObject(GetName())` ≠ null** — si es null, Start es no-op (sale).
3. **`SCManager::Setup(name)` ≥ 0** — Setup = GetObject + `BaseService::StartService`.
4. **`0xc0` == 1** — `_SERVICE_TYPE` del facade. El ctor `ServiceFacade(_SERVICE_TYPE)` @0x4d8cf8
   guarda `esi` en `0xc0` (`mov %esi,%r12d` → `mov %r12d,0xc0(%rbx)` @0x4d8d97).

Estructuras de apoyo:
- `SCManager::GetObject` @0x4d7cae = búsqueda en `std::map<string, BaseService*>` (rb_tree find).
- `SCManager::Initialize(BaseBuildImpl*)` @0x4d7ed0 **inserta** el servicio en el mapa
  (`map::operator[]`); también existe `SCManager::AddObject` @0x4d7f94.
- `sc::VehicleParameterUserBuilder::MakeService` @0xd7d6e arma el nombre
  **`VehicleParameter@VehicleParameter`** (string @0x4e7978; sufijo `@VehicleParameter` @0x4e7988)
  y crea el `BaseService` + vtable `sc::VehicleParameterUser` (@0x962a08).
- `BaseBuilder` ctor @0xd14ba guarda el tipo de servicio en `0x8(%rdi)` (`mov %esi,0x8(%rdi)`).
- `ServiceFacade::CheckServiceStatus()` @0x4d8e10 lee `DeviceServiceStatusHistoryProperty::Getstatus()`
  y dispara la señal boost `servicemanager::ServiceState` — es la que alimenta a GradeDest (el
  "service start" del DLT sale de aquí).
- Constructores del builder VehicleParameterUser (refs a su vtable 0x962a60): **0xd1796 y 0xd27da**.
  `VehicleParameterBuildImpl` (vtable 0x962a90): refs en 0xd0bc0 y 0xd6d49.

### [I] Lectura

El app detecta el servicio (history poblada → ServiceState → GradeDest sabe que arrancó), monta el
endpoint cliente, pero **el facade del cliente VehicleParameter no llega al subscribe**: algo de la
cascade (probablemente gate 2 — el servicio `VehicleParameter@VehicleParameter` no está en el mapa
del SCManager del app, o gate 4 — el `_SERVICE_TYPE` no es 1) lo frena. Hasta que eso pase,
`gradeDest.initialzed` queda false y ningún push se consume.

### [GAP] — siguiente paso concreto (ordenado)

1. **Fijar el `_SERVICE_TYPE` de VehicleParameterUserBuilder**: disasm 0xd1796 y 0xd27da (quién lo
   construye y qué `esi` pasa al ctor BaseBuilder). Si ≠ 1 → el gate 4 lo explica todo.
2. **Ver quién inserta `VehicleParameter@VehicleParameter` en el mapa del SCManager** (¿Initialize
   vía `VehicleParameterBuildImpl`? ¿AddObject?) y si eso corre en el lab.
3. Si los gates pasan: push `Param_Current_Indata` con las **13 claves** (formato [V] de arriba) a
   `HOME_COMMON@VehicleParameter` → GradeDest debería renderizar (hito 1).
4. st1/st2 del history: 1/0 bastó para descubrimiento; semántica exacta sigue [GAP] (no bloqueante).

### Estado del lab al parada (handoff)

- Chroot `/mnt/g86v14c` (solo lectura salvo overlay); rama docs `docs/hmi-lab-visualization-2026-12-18`.
- Procesos vivos: busd (nuevo, pid 2785342), miniprov python (2865523, VehicleParameter+SystemInformation
  pasivos), service_manager real con sbfake4 nuevo (2989240), AIRPlayer (3076520/3076532), weston
  nestedHA (1003369) + nest112 (981077), dlt-daemon/dlt-receive.
- Binarios opcion-B deployados: `/opt/swgl/bin/busd` + `/opt/swgl/lib/sbfake4.so` (compilados en
  docker `hmi-base5:latest`, gcc 6.3 — **nunca** gcc del host). Backups: `/tmp/busd_old.bak`,
  `/tmp/sbfake4_old.bak`; fuentes `~/fw-intake/hmi-build/{busd,sbfake4}.c` (+ `.preB.bak`).
- tmpfs `/var/volatile/tmp` al 12% (limpieza §19). **`/tmp/frames` fue borrado** → recrear el dir
  para que framedump vuelva a escribir.
- El socket del broker es de root: clientes Python necesitan `sudo -n python3`.
- Parches binarios de lab pendientes de restaurar al cerrar: AIRPlayer PT_INTERP (backup
  `~/fw-intake/AIRPlayer.orig.bak`), MySubaruService NOP 0xf375d, libprcm.so jmp 0x2a1f0
  (backup `~/fw-intake/libprcm.so.orig.bak`).

## §21 — Dispatch gap verificado con gdb: solo PRCMServiceUser escucha el bus (2026-12-18, tarde-2)

Sesión de observación en vivo (gdb attach, **solo breakpoints de observación**, sin parches) sobre
AIRPlayer relanzado 3 veces (pids 3076532 → 553337 → 1171251; el flujo opción B es **determinista**).

### [V] El lab murió dos veces por tmpfs lleno — watchdog instalado

- `dlt_air33.log` crece ~**2 GB cada 17 min** (tormenta DLT) → tmpfs al 100% → ENOSPC → AIRPlayer
  muerto en silencio (última línea WAIT_RECV, sin crash trace).
- Fix: `truncate -s 0` + **watchdog** (sesión background) que trunca el log cuando pasa de 1.5 GB
  cada 20 s. Con el watchdog el tmpfs se mantiene ~37%.

### [V] service_manager NO re-notifica cambios de bus en el lab

- Test: matar miniprov (PID) y re-registrarlo → handles nuevos 125/126, conn fd cambia 8→11.
- Resultado: **cero** CONTROL 0x11/0x12 nuevos, cero SET/SEND → el service_manager no se entera.
- Causa: su arranque llama CONTROL `0xd`/`0xf` (`BUS_CONTROL_SUBSCRIBE_SERVICE_STATUS` /
  `BUS_CONTROL_SUBSCRIBE_BUS_STATUS`, strings verificados en el binario + `sm::ServiceMonitorImpl::
  IsDiff/_RegUnreg`) y **sbfake4 los devuelve "no manejado" (return 0)** → la suscripción a cambios
  del bus no existe en el lab → nunca re-arma ni re-empuja la history tras el arranque.

### [V] El despacho runtime está ROTO: solo PRCMServiceUser escucha (hipótesis §16 CONFIRMADA)

Experimento: pushes al app con gdb attachado (breakpoints que loguean sin parar, `stop()->False`).

1. Push `DeviceServiceStatusHistoryProperty` (397 B, formato §20) a `HMI@ServiceManager` ×2 →
   sbfake4 lo entrega (`RECV content=..., delivered=397` en el log del app) pero **cero hits** en
   `DeviceServiceStatusHistoryProperty::OnReceiveMessage` / `Setstatus` / `ServiceFacade::OnMessage`.
2. Ráfaga de 24× `Param_Current_Indata` (13 claves §20) a `HOME_COMMON@VehicleParameter` →
   **24/24 hits de `BaseService::OnMessage` con `this` = PRCMServiceUser** (vtable +0x961c70 leída
   de `$rdi` en vivo) y **nada más**.
3. Dentro de `BaseService::OnMessage` @0x4d45cc: `GetOpsOp(key)` → `GetOperationObj(key)` →
   **null → printf error + drop** (ramas verificadas por disasm). El PRCM user no tiene la
   operation `Param_Current_Indata` → descarte. `OP_NOT_FOUND_printf` @0x4d4637 hit ×1 (verificado).

**Conclusión [V]:** el pump (`BusAdapter::OnMsgReceiveHandler` @0x4d6daa → lista de listeners)
despacha a **un único listener: `sc::PRCMServiceUser`**. Ningún push runtime puede llegar a
`Param_Current_IndataProperty` ni a la history property en este estado. `gradeDest.initialzed:false`
es consecuencia directa: aunque el AS3 recibe el evento "service start" (vía CheckServiceStatus de
la history inicial), los DATOS nunca le llegan.

### [V] Arquitectura del registro de listeners (por qué solo PRCM)

- `BusAdapter::AddEventListener(IEventListener<_ServiceReceiveMsgEventType>*)` se llama desde
  **`BaseBuilder::Setup`** @0x4d2f5a (tail: `BaseService::AddOperationObj` +
  `BaseOperation::AddEventListener(_ServiceSendMsgEventType)`).
- `BaseBuilder::Setup` se llama desde **`sc::Director::Create(BaseBuilder*)`** @0x4d794a
  (secuencia: virtual `MakeService` → `MakeNotifyModule` → virtual → `Setup`).
- `Director::Create` se dispara al crear cada servicio desde su BuildImpl (SCManager::Initialize).
- **Un servicio solo es listener del bus si su builder pasó por Director::Create→Setup.** En el lab,
  solo PRCMServiceUser lo hizo / mantiene su BusAdapter vivo.

### [V] La history inicial del arranque NO pasa por el pump — vía síncrona aparte

- gdb attachado **antes** de la secuencia de bus del app (3ª corrida): **cero hits** durante todo el
  arranque en `Initialize`/`Start`/`Subscribe`/`DSH_OnRecv`/`SF_OnMessage`/`BS_OnMessage` — y sin
  embargo el app consumió la history y reaccionó (REG 129/130 + evento DLT
  `VehicleParameter Service Start on GradeDest`).
- **[I]** El intercambio `SubscribeOps`→history del arranque es **síncrono** (SendAndWait dentro del
  framework sc), separado del pump de eventos. Los pushes no solicitados solo tocarían el pump → drop.
- **[V]** `ServiceFacade::Start` **no se llama ni una vez** en la ventana observada (incluido el
  arranque): el subscribe nativo del cliente VehicleParameter ni siquiera se intenta por esta vía.

### [V] Refinamientos del gate §20

- `0xd1796` era el **destructor** del builder; la construcción real está en
  `VehicleParameterBuildImpl::Create` @0xd27b2: `GetUserName()` → `mov $0x1,%esi` →
  `BaseBuilder::BaseBuilder(_SERVICE_TYPE=1)` → **el gate `0xc0==1` de Start es consistente (pasa)**.
- `ServiceFacade::Initialize` @0x4d853a: `0xc4=1` se setea en **ambas** ramas (type==1 y !=1); la
  rama type==1 hace `GetObject(name)` y, si es null, `SCManager::Initialize(ServiceManagerUserBuildImpl)`
  (vtable 0x9a8520) — registra el cliente hacia `<name>@ServiceManager` (§18).
- `SCManager::Initialize(BaseBuildImpl*)` @0x4d7ed0: virtual `Create` del impl → por cada servicio
  creado inserta `map[svc->GetName()] = svc` en el SCManager (nombre = virtual del BaseService).

### [I] Síntesis del estado real

El app del lab funciona así: (1) arranque síncrono consume la history → AS3 sabe que VehicleParameter
"arrancó" → (2) el AS3 **debería** suscribirse (`subscribeParamCurrentIndata`) pero el retry nunca
dispara (cero líneas DLT de retry en 3 corridas) y el native `Start`/`Subscribe` nunca se ejecutan,
y (3) aunque llegaran datos por push, el pump los descarta (solo PRCM escucha). Tres capas
encadenadas; la (3) está verificada con gdb, la (2) sigue siendo el gate primario.

### [GAP] — siguiente paso (reordenado tras §21)

1. **Capa (2), gate primario:** por qué el retry AS3 `subscribeParamCurrentIndata` nunca dispara.
   Pistas: el ANE expone APIs al AS3; mirar el binding (llamadas ANE registradas en
   `libHMIsvcontainer.so`) y qué condición AS3 falta (`gradeDest.initialzed` se setea... ¿con qué?).
   El DLT no loguea el retry → añadir breakpoints en el entry-point ANE del subscribe (buscar la
   tabla de funciones exportadas del ANE que el AS3 invoca).
2. **Capa (3):** hacer que VehicleParameterUser sea listener → averiguar qué invoca
   `Director::Create` con su builder en runtime (¿la inicialización del cliente AS3→ANE?). Alternativa:
   stub externo que inyecte por la vía síncrona del arranque (repetir el intercambio SubscribeOps
   hacia VehicleParameter y contestar como lo haría el servicio real).
3. Implementar CONTROL `0xd`/`0xf` en sbfake4 (notificación de cambios) — necesario para la mecánica
   real, pero **no desbloquea solo**: los pushes seguirán cayendo en PRCM hasta resolver (2)/(3-listener).
4. st1/st2 del history y valores válidos grade/car_type/dest: sigue [GAP], no bloqueante.

### Estado del lab tras §21 (handoff)

- App vivo: pid 1171251 (3ª corrida), handles bus 127-130; miniprov re-registrado (125/126, fd=11);
  busd/service_manager/weston/DLT sin cambios.
- **Watchdog DLT activo** (sesión background, trunca `dlt_air33.log` >1.5 GB cada 20 s) — no matar.
- Scripts de observación reutilizables en el directorio scratch local: `gdb_obs.py` (breakpoints
  log-only, editar labels según necesidad), `histpush.py` (push history), `pcipush.py` (push
  Param_Current_Indata 13 claves a HOME_COMMON@VehicleParameter), payloads en `/tmp/hist_push.txt`
  y `/tmp/pci_push.txt`. Attach: `sudo -n timeout -s INT <s> gdb -p <pid> -batch -x gdb_obs.py
  -ex continue -ex detach -ex quit`. Cerrar con SIGINT al PID de gdb (cadena ps: timeout→sudo→
  timeout→gdb) = detach limpio.


## §22 — El HMI tiene modo dev integrado: Win/Mac → defaults sin bus (2026-12-18, noche)

Contexto: el owner muestra screenshot de un colaborador con **el HMI renderizando en QEMU** (home con
Radio/Media/Phone/Apps/Settings/Maintenance/Add Shortcut, en inglés). Pregunta: ¿lo hizo diferente
al RE del dispatch?

### [V] El SWF tiene fallback de desarrollo — decompilado con FFDec

- SWFs decompilados: `Director20FHI.swf` (app) + los dos `library.swf` del `ServiceContainer.ane`
  (default + `META-INF/ANE/Linux-x86-64/` — el real de plataforma, 3.5 MB; ahí vive el
  `ServiceConnect` con `ExtensionContext`).
- `utils::DevelopmentEnvironmentSupport.isDevelopmentEnvironment` = **`Capabilities.os` empieza
  por "Win" o "Mac"** (el SO del host donde corre el runtime AIR). En Linux → false.
- Con dev-mode **true**, estas clases saltan el bus por completo:
  - `GradeDest.initialize()`: no espera subscribe ni datos → `Param_Current_Indata.isValid()`
    (false) → **defaults `grade=3, dest=1, carType=4`** → `initialized=true`.
  - `SystemLanguage.as:87` y `ThemeSelector.as:83` → idioma/tema por defecto (inglés — el
    screenshot del colaborador está en inglés).
  - `HomeMenuPresenter.as:200` — el grid del home del screenshot tiene rama dev propia.
- Bridge AS3→nativo (library.swf Linux): `ServiceConnect` crea
  `ExtensionContext("model.service.basic.ServiceConnect")` y llama
  `SCCreateService/SCBind/SCManagerSetup/SCSendOpsUpdate/SCGetParameter/SCReceiveDataUpdate/...`
  (tabla de 9 funcs @0x9a8c20, nombres literales confirmados por relocations). Pump: el nativo
  dispara `StatusEvent` con cookie → AS3 `statusEventHandler` → `SCReceiveDataUpdate(cookie,
  OpsDictionary)` → despacha al operation → callback AS3 `update` → property. **En host Win/Mac
  las ANEs nativas Linux no cargan** → el AS3 cae al stub "default platform" (todo trace+return 0)
  → `create()/setup()` "funcionan" (0) → con dev-mode true el render sale solo.
- Lógica AS3 completa de GradeDest (decompilada): `start()` ret 0 → si `ServiceStatus` llega con
  **`serviceStatus == 2` (SERVICESTATUS_ACTIVE)** → `Param_Current_Indata.subscribe(0)` → cuando
  la property es válida → `initialized=true`. El evento ACTIVE sale de `checkTargetServiceStatus()`
  (BaseServiceSingle): busca en la history cacheada el device con `services[]` conteniendo
  "VehicleParameter" y **`reg_cnt > unreg_cnt`**. La history AS3 es **por device**:
  `{device, services[], reg_cnt[], unreg_cnt[]}` — NO entradas posicionales [name,device,st1,st2].

### [I] Qué hizo probablemente el colaborador

1. **HMI como app AIR de escritorio sobre Windows/Mac** (o VM Windows en QEMU — el título de la
   ventana): `Capabilities.os`=Win → dev-mode → todo con defaults → render inmediato sin bus.
2. **VM completa** donde el `service_bus.ko` — driver **software**, no necesita hardware — funciona
   de verdad: todos los servicios arrancan, se registran como listeners, history real del driver,
   dispatch completo. Nuestro chroot no puede replicarlo tal cual: sbfake4 sustituye el driver y
   solo lanzamos un subconjunto de servicios → dispatch queda en PRCM (§21).
- El inglés + defaults del screenshot apuntan a la variante 1 (dev-mode). [GAP]: confirmar setup.

### [V] Atajo potencial para NUESTRO lab (pendiente de decisión del owner)

El check es `Capabilities.os.substring(0,3)=="Win"||"Mac"`. Si el string de SO que devuelve el
runtime AIR del HU (binario `AIRPlayer`/libs del chroot, hoy "Linux") se parchea **con backup**
(misma disciplina que la cirugía PT_INTERP de §15) → `isDevelopmentEnvironment` true →
GradeDest/SystemLanguage/Theme/HomeMenu se auto-inicializan con defaults → **el HMI real
renderizaría en el chroot sin resolver el dispatch §21**. Suficiente para el hito de estética/
apps UI; NO ejercita el stack de datos real (para eso: §21 o la VM completa).

### [GAP] → actualizado con info del owner (mismo día)

- El colaborador estaba probando **CarPlay wireless con un iPhone real** → consistente con la
  variante 2 (VM con el guest Linux completo): el home del screenshot ES el HMI Linux
  (Director20FHI — texturas `Home_SwIcon_Maintenance` y handlers verificados en el AS3
  decompilado). Para iPhone real por Wi-Fi en QEMU hace falta un AP real: lo habitual es
  USB-passthrough de un dongle al guest (hostapd) o CarPlay por USB. [GAP]: método exacto del
  colega (¿dongle pasado a la VM? ¿imagen/QEMU flags?).
- Observación v9 (attach pre-boot con launcher retrasado `launch_air_slow.sh` en
  `/var/volatile/tmp/`) cerró con 0 hits — el pid STOPPED volvió a ser el equivocado (el launcher
  padre); repetir apuntando al pid hijo si se retoma esa vía.
- NOTA repo: la rama fue reseteada a origin/main (merges squash #73-#75) y los commits locales del
  lab quedaron huérfanos; recuperados en commit de restauración + este §22. Sigue SIN push.

## §23 — VM FULL-SYSTEM: el guest Linux completo arranca con systemd + service_bus real (2026-12-18, noche-2)

Cierre de la sesión: la emulación completa (guest v14 real, todo systemd) está **arrancada y con
el bus real funcionando**; la ruta de display (puente wayland guest→host) está conectada
end-to-end y le falta solo el paso de file descriptors. El owner pidió documentar y parar aquí.

### [V] La imagen VM es el rootfs REAL completo (no recortada)

- `vmtest_rfs.img` = **3.67 GB ext4, copia del rootfs v14 real** (no la "trimada" que creíamos):
  231 unidades systemd, `/usr/etc/hmi_contents/` (Director20FHI + VIEW_MODEs), AIRPlayer,
  `/usr/bin/weston`, `/lib/modules/denso/service_bus.ko`, `/usr/lib64/mesadri` (solo
  `i915_dri.so`+`i965_dri.so` — **sin swrast**).
- Boot REAL en QEMU (q35, `-accel kvm`, kernel `NAVIHVOS_09_bzImage`, root=/dev/vda): systemd →
  `multi-user.target` → **`service_bus_load` carga el `.ko` → `/dev/service_bus` (chr 247:0)
  existe**, `service_manager` **active**, `stc` **active** (ver abajo), `bus_proxy` falla (exit
  55, no fatal). Sin `init=/bin/sh`.
- Cmdline usado: `systemd.mask=mount-data.service mount-pdm.service adobeair.service
  weston.service` (sin particiones de datos ni GPU en la VM; AIRPlayer se lanza a mano).

### [V] Ediciones offline a la imagen (reproducibles)

1. `serial-shell.service` (shell en ttyS0, Restart=always) habilitada en
   `multi-user.target.wants` — systemd NO da shell en consola serie por defecto (con
   `init=/bin/sh` la teníamos; con systemd real el serial quedaba mudo).
2. `/opt/swgl/lib` (108 MB: libEGL/GLESv2/libLLVM-3.9/libdrm + `dri/{swrast,kms_swrast}_dri.so`
   de 62 MB) y `/opt/swgl/hb/ld.so` copiados del host al MISMO path del rootfs.
3. `/opt/hmi_vm/bridge.py` (puente unix↔TCP) y `/opt/hmi_vm/hmi_launch.sh` (env del chroot:
   `LD_LIBRARY_PATH=/opt/swgl/lib:/usr/lib64:/usr/etc/adobeair/lib`,
   `LIBGL_DRIVERS_PATH=/opt/swgl/lib/dri`, `GALLIUM_DRIVER=softpipe`,
   `LIBGL_ALWAYS_SOFTWARE=1`, `WAYLAND_DISPLAY=/tmp/wbridge.sock`).

### [V] CORRECCIONES de info anterior

- **AIRPlayer NO lleva parche PT_INTERP**: interp del binario del chroot idéntico al backup
  (`/lib64/ld-linux-x86-64.so.2`). Corre tal cual con el ld del rootfs (glibc 2.24); las libs GL
  de `/opt/swgl/lib` cargan bajo ese glibc (probado: chroot y ahora VM).
- **virtio-net-pci PANIQUEA este kernel** (ya estaba en la guía §1 — lo violé al añadirlo): red
  correcta = **`usb-net` por hotplug** desde el monitor (`device_add usb-net,id=net0,netdev=n0`)
  → guest ve `usb0` (driver `cdc_ether`) → `udhcpc -i usb0` → 10.0.2.15/24 gw 10.0.2.2.
  Confirmado funcionando.
- La config del kernel NO es extraíble del bzImage: `IKCFG_ST` existe pero el stream gzip lleva
  flags reservados + "FNAME" binario (mangle Denso) → abandonado (no es un rabbit hole rentable).

### [V] stc exige la IP del HU en el loopback del guest

`stc` no arranca (o el app queda en `SYN_SENT` a `172.16.21.2:54534/65004`) si el guest no tiene
la IP. Fix: `ifconfig lo:0 172.16.21.2 netmask 255.255.255.255 up` + `systemctl restart stc` →
active. (En el lab chroot esa IP vivía en el `lo` del host — mismo patrón.)

### [V] Ruta de display: puente wayland guest→host conectado end-to-end

Guest sin GPU ni KMS (kernel i915-gvt no bindea a QEMU; rootfs sin swrast; weston del rootfs solo
tiene backends drm+wayland). Solución: el AIRPlayer del guest es cliente wayland del **weston del
host** a través de un puente TCP:

```
AIRPlayer(guest) → unix /tmp/wbridge.sock → bridge.py(guest, threads)
  → TCP 10.0.2.2:14444 (slirp) → socat host TCP-LISTEN:14444,fork
  → unix /mnt/g86v14c/var/volatile/tmp/wldir/nest112 (weston del host, DISPLAY :0)
```

- Estado verificado: cadena completa **ESTABLISHED** (guest `10.0.2.15:41130 → 10.0.2.2:14444`
  + host `127.0.0.1:36512 → 127.0.0.1:14444`); AIRPlayer vivo y consumiendo CPU (softpipe).
- Env igual al del chroot (mismo par app↔weston ya probado allí: libwayland guest 0.3.0 contra
  weston Debian — negociación de versión OK por wire).
- Comando QEMU final: ver §23 guía actualizada (pendiente volcar a
  `tools/vm-emulation/`+`vm-setup-guide.md` cuando se retome).

### [GAP] Bloqueador actual: file descriptors de wayland (SCM_RIGHTS)

`/tmp/air.log`: `file descriptor expected, object (10), message keymap(uhu)` — el puente pasa
**bytes** pero wayland envía eventos con **fds adjuntos** (keymap de wl_keyboard, buffers shm).
Un proxy byte-stream los pierde → el client-side se desincroniza. **Siguiente paso único**:
reescribir `bridge.py` (y el lado host, socat también pierde fds — cambiar a un proxy python con
`recvmsg`/`sendmsg` + `SCM_RIGHTS` en ambos extremos) para forward de ancillary data. Si eso
no alcanza, alternativa: `waypipe` (binario estático inyectado igual que las libs).

### [GAP] Abiertos menores

- Listener `127.0.0.1:53000` en el guest (el app abre conexiones locales ahí) — qué servicio es.
- `bus_proxy.service` exit 55 (¿espera el lado QNX/serial? no bloquea service_manager).
- Render final en el DISPLAY :0 del host sin verificar (bloqueado por el GAP de fds).
- El modo dev (§22, patch de `Capabilities.os`) sigue como atajo de render alternativo si el
  puente con fds no sale; decisión del owner pendiente.
