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
espera)` ("SEND without route -> PENDING for '<name>' (N waiting)") and later `flush pendiente -> <name> (qlen=M)` ("flush pending -> <name> (qlen=M)"): sends to not-yet-registered destinations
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
bytes` ("419 bytes delivered") — **delivery confirmed at the bus layer**, app alive the whole time. Result: **zero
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

Strings from `Director20FHI.swf` (Robotlegs + SwiftSuspenders AS3 app) reveal the
GradeDest flow:
- Startup: `VehicleParameter Service Start on GradeDest` → `vehicleParameterStartHandler()` →
  `VehicleParameter Service Started! on GradeDest`.
- Subscribe: **`subscribeParamCurrentIndata`** with **retry** —
  `subscribeParamCurrentIndataRetryTimerHandler`, `getGradeDestRetryTimer` ("is null"),
  `VehicleParameter start retry`, `ParamCurrentIndata subscribe retry`.
- Handler: **`GradeDest.Param_Current_IndataHandler`** processes the **`Param_Current_Indata`** api
  (`STR_Param_Indata`). Logged fields: **`grade:`**, **`carType:`** (also `car_type`,
  `defaultCarType`, `_carType`), **`dest_part_no:`** (`destPartNo`).
- Gate: **`gradeDest.initialzed:`** + `gradeDestInitializedHandler`;
  `validateInitializeCompleteCheck() isLoadedAllwords:`. State: `state.transition.hmi`,
  `gradeDest`; mediator `FilePrivateNS:GradeDest`, `GradeDestEvent`.
- App view modes: Starlink, Sxmtravellink, StatusBar, **AndroidAuto** (`VIEW_MODE_ANDROIDAUTO.swf`).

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

## §18 — Deep RE of the `sc::` startup: where the VehicleParameter client dies
*(libservice_container.so, not stripped; `.text` VMA base 0x3000412de0)*

**[V] Startup path (reconstructed from disassembly + strings):**
- `ServiceFacade::Initialize(char const*)` @0x300041ff40 → `SCManagerInstance::Instance()` →
  builds a serial (`GetSerialString` + `_M_append`) → `SCManager::GetObject(string)` →
  **`SCManager::Initialize(BaseBuildImpl*)`** → `cmpl $0x1,0xc0(%rbx)`; if `0xc0!=1` it sets
  **`0xc4=1`** and returns 1. `0xc4` is the "initialized" gate.
- `ServiceFacade::Start()` @0x3000420f50 → `test 0xc4`: **if not set, returns 0 (no-op)**.
  If set: `SCManager::GetObject(GetName())` (**aborts if null**) → `SCManager::Setup(name)`
  (**aborts if <0**) → if `0xc0==1`, builds `<name>@ServiceManager` (rodata 0x3000434d05) and
  re-`GetObject`s it in a deadline loop (`movabs 0x7fffffffffffffff; sub ts; cmp $0xe`).
- `BaseService::StartService(sfw::EventThread*&)` @0x3000416c80 → **`svc_bus_register_ex`**
  (the REG_EX seen in sbfake) → spawns **`sfw::EventThread`** (`EventThread::Run`, message
  loop) → `svc_bus_unregister` at teardown. Log strings: `RegisterService error`,
  `new sfw::EventThread error`, `thread_obj_->AddEventListener error`, `receiver_ == NULL`,
  `Decode/Encode error`, `fktid error or not found operation`.
- `ServiceSubscriber::Subscribe(_OverwriteKind, BaseService*, BaseOperation*)` @0x3000427ba0
  builds the literal **`SubscribeOps`** (12 B) = the §13 message the app sent to
  `ServiceManager@ServiceManager`. The VehicleParameter subscribe (`Param_Current_Indata`) is
  another call that **never fires**.

**[V] The whole startup is coupled to the in-process SCManager + the `<svc>@ServiceManager` objects.**
`Start` aborts unless `SCManager::GetObject("<svc>@ServiceManager")` resolves; `Initialize`
seeds the SCManager via `SCManager::Initialize`. In the lab the ServiceManager status history
is empty (CONTROL unimplemented, §15), so the app's discovery view ("what is
up") is empty.

**[I] Root cause (refined):** the VehicleParameter client never reaches the bus send because its
start/subscribe is gated by service discovery/availability — the app does not see
VehicleParameter as "active" (empty history / SCManager), so `subscribeParamCurrentIndata`
stays in retry and never emits a SEND → exit 101. Consistent with §17 and explains why a push
of raw data would not be consumed either.

**[GAP]** the exact gate holding `subscribeParamCurrentIndata` (is `0xc4` never set? is
`SCManager::GetObject` null? a discovery wait?). **Confirmation route = option B:**
implement CONTROL `0x11/0x12` in sbfake4 so ServiceManager populates its history → the app
discovers services → the client starts subscribing. The `_ServiceRegInfo` layout is still [GAP] (§15).

## §19 — OPTION B CONFIRMED: CONTROL 0x11/0x12 populated → the app discovers VehicleParameter (2026-12-18, night)

### What was implemented
- **busd**: new op `6` (LIST) — returns `{u32 count}{name\0}...` with all live registered names.
- **sbfake4**: real `case 7` (CONTROL `0xC0106207`):
  - `0x11` GET_SERVICE_STATUS_BUFF_SIZE → writes `4 + Σ(8+len+8)` to out_ptr.
  - `0x12` GET_SERVICE_STATUS → fills `{u32 count, entries[]}`; entry = `{u64 len, name[len], u32 st1=1, u32 st2=0}`.
- Rebuild on **hmi-base5** (gcc 6.3 / glibc 2.24): the host gcc 15.2 generated `GLIBC_2.34` refs that the chroot (ADIT/Genivi6, glibc ≤2.24) rejects at load (`version GLIBC_2.34 not found`). The new binaries require only GLIBC_2.2.5/2.14/2.17.
- Lab cleanup: the tmpfs `/var/volatile/tmp` was at **100%** (frames/ 1.9G + 12 `core.RecvBus.*` + `dlt_air33.log` 2.3G) → the `ENOSPC` from sbfake4's `logf` was hiding every trace. Cleanup → 12% used.

### [V] End-to-end verified flow (the breakthrough)
1. AIRPlayer registers `HMI@ServiceManager` + `HOME_COMMON@PRCMService`.
2. The app sends `SubscribeOps` to `ServiceManager@ServiceManager` asking for `DeviceServiceStatusHistoryProperty`.
3. **That fires inside service_manager**: `CONTROL 0x11 → BUFF_SIZE=754`, then `CONTROL 0x12 → STATUS=18 entries` (sbfake4 answers from busd's LIST).
4. service_manager builds the history (1085 B JSON) + `SET → SEND` to `HMI@ServiceManager`.
5. The app **RECEIVES it** (`RECV ... DeviceServiceStatusHistoryProperty`, delivered=1084).
6. The app **reacts to the discovery**: registers `HOME_COMMON@VehicleParameter` (handle 119) + `HOME_COMMON@SystemInformation` (120).
7. **The app no longer crashes**: alive >260 s (before: recurrent exit-101 at 53–167 s).

This confirms the root cause of §17/§18: the app's VehicleParameter client was gated by an empty discovery (history/SCManager). With the history populated via CONTROL, the app discovers the service + mounts its client endpoint.

### [I] Current state / next step
- The app stays in `WAIT_RECV` — waiting for VehicleParameter data. It still **does not** send any request to `VehicleParameter@VehicleParameter` (passive miniprov: no new RECV).
- st1=1/st2=0 was enough for the discovery (the app accepted the history + registered endpoints). The exact semantics of those states remain [GAP].

### [GAP]
- How the app receives `grade/carType/dest_part_no`: push to `HOME_COMMON@VehicleParameter` vs explicit subscribe?
- Wire format of `Param_Current_Indata` + valid grade/carType/dest values.
- Next step: active provider (push `Param_Current_Indata`) → GradeDest renders (platform milestone 1).

## §20 — Toward the render: data format extracted + the exact subscribe gate (2026-12-18, afternoon)

Deep RE session on the **consumer** side (the app): what data it needs, in what format it arrives
and why the app **never gets to subscribe** to `Param_Current_Indata` even though it already detects the service.

RE binary: `/mnt/g86v14c/usr/etc/hmi_contents/extdir/ServiceContainer.ane/META-INF/ANE/Linux-x86-64/libHMIsvcontainer.so`
(13 288 240 B, **not stripped, with debug_info** — the main source for this section).

### [V] Wire format of `Param_Current_Indata` (extracted from the real decode, not from strings)

`vehicleparameter_u::Param_Current_IndataProperty::decode_STR_Param_Indata(json_t*, vehicle_parameter::_STR_Param_Indata&)`
@**0x4b8d70**. The 13 JSON keys it expects:

```
pid, ppw, car_mode_year, mac_addr, bd_addr, serial_no, part_no,
ship_date, car_name, grade, dest_part_no, car_type, process_assy_no
```

- GradeDest (SWF `Director20FHI.swf`, clase `framework.vehicleparameter:GradeDest`) consume
  **`grade`, `car_type`, `dest_part_no`** (+ fallbacks `defaultGrade`/`defaultCarType`, layout
  `layoutList_for_BaseGrade`). Handler: `GradeDest.Param_Current_IndataHandler`.
- Message envelope (same pattern as the history): `{"msg":{"route":{"type":"OverWriteStatus",
  "from":"VehicleParameter@VehicleParameter","to":"HOME_COMMON@VehicleParameter","id":"0"},
  "api":{"name":"Param_Current_Indata","type":"Property","ver":1,"minor_ver":1,"valid":true,"param":{...13 keys...}}}}`.
- History decode confirmed: `sc::DeviceServiceStatusHistoryProperty::decode_DeviceServiceStatusHistoryInfo`
  reads `device`, `services[]`, `reg_cnt`, `unreg_cnt` (+ envelope `ver/minor_ver/valid/param`).

### [V] The app DOES detect the service — DLT proves it

`dlt_air33.log` (contexts `2AHM`/`2BHM`):
```
VehicleParameter Service Start on GradeDest
validateInitializeCompleteCheck() isLoadedAllwords:true gradeDest.initialzed:false
```
- The "service start" event **fires** (option B works at the event level).
- AllWords: resources present in the rootfs (`usr/etc/hmi_contents/resource/allWords/*.xml`) and
  `isLoadedAllwords:true` → **they are not the blocker**.
- **`gradeDest.initialzed` stays `false`** → GradeDest never renders.

### [V] Bus trace: the app never subscribes nor requests data

`sbfake37.log` full (app pid 3076532): `REG_EX` PRCMService/HMI@ServiceManager/VehicleParameter/
SystemInformation + 1× SEND (SubscribeOps history) + RECV history + **nothing else** (only WAIT_RECV).
- Manual test push (Python script to the broker with `sudo -n`, the socket is root-owned):
  `Param_Current_Indata` to `HOME_COMMON@VehicleParameter` → **delivered by the bus** (delivered=273)
  but **zero reaction** from the app. [I] The `sc::` router drops messages for a property it is not
  subscribed to → without a subscribe there is no data consumption. The lock is the subscribe, not the data.

### [V] Exact subscribe gate — `sc::ServiceFacade::Start()` (app ANE)

`ServiceFacade::Start()` @**0x4d8a64** — cascade of 4 gates before `ServiceSubscriber::Subscribe`
@0x4dbe24 (the one emitting the real `SubscribeOps`):
1. **`0xc4` ≠ 0** (initialized flag). Set by `ServiceFacade::Initialize` @0x4d853a
   (`movb $0x1,0xc4` @0x4d8701, after `SCManager::Initialize(BaseBuildImpl*)`).
2. **`SCManager::GetObject(GetName())` ≠ null** — if null, Start is a no-op (returns).
3. **`SCManager::Setup(name)` ≥ 0** — Setup = GetObject + `BaseService::StartService`.
4. **`0xc0` == 1** — the facade's `_SERVICE_TYPE`. The ctor `ServiceFacade(_SERVICE_TYPE)` @0x4d8cf8
   stores `esi` into `0xc0` (`mov %esi,%r12d` → `mov %r12d,0xc0(%rbx)` @0x4d8d97).

Support structures:
- `SCManager::GetObject` @0x4d7cae = lookup in `std::map<string, BaseService*>` (rb_tree find).
- `SCManager::Initialize(BaseBuildImpl*)` @0x4d7ed0 **inserts** the service into the map
  (`map::operator[]`); `SCManager::AddObject` @0x4d7f94 also exists.
- `sc::VehicleParameterUserBuilder::MakeService` @0xd7d6e builds the name
  **`VehicleParameter@VehicleParameter`** (string @0x4e7978; suffix `@VehicleParameter` @0x4e7988)
  and creates the `BaseService` + vtable `sc::VehicleParameterUser` (@0x962a08).
- `BaseBuilder` ctor @0xd14ba stores the service type in `0x8(%rdi)` (`mov %esi,0x8(%rdi)`).
- `ServiceFacade::CheckServiceStatus()` @0x4d8e10 reads `DeviceServiceStatusHistoryProperty::Getstatus()`
  and fires the boost signal `servicemanager::ServiceState` — the one feeding GradeDest (the
  DLT "service start" comes from here).
- VehicleParameterUser builder constructors (refs to its vtable 0x962a60): **0xd1796 and 0xd27da**.
  `VehicleParameterBuildImpl` (vtable 0x962a90): refs at 0xd0bc0 and 0xd6d49.

### [I] Reading

The app detects the service (populated history → ServiceState → GradeDest knows it started), mounts the
client endpoint, but **the VehicleParameter client facade never reaches the subscribe**: something in the
cascade (probably gate 2 — the `VehicleParameter@VehicleParameter` service is not in the SCManager map
of the app, or gate 4 — `_SERVICE_TYPE` is not 1) holds it back. Until that happens,
`gradeDest.initialzed` stays false and no push is consumed.

### [GAP] — concrete next step (ordered)

1. **Pin down the `_SERVICE_TYPE` of VehicleParameterUserBuilder**: disasm 0xd1796 and 0xd27da (who
   builds it and what `esi` is passed to the BaseBuilder ctor). If ≠ 1 → gate 4 explains everything.
2. **See who inserts `VehicleParameter@VehicleParameter` into the SCManager map** (Initialize
   via `VehicleParameterBuildImpl`? AddObject?) and whether that runs in the lab.
3. If the gates pass: push `Param_Current_Indata` with the **13 keys** ([V] format above) to
   `HOME_COMMON@VehicleParameter` → GradeDest should render (milestone 1).
4. History st1/st2: 1/0 was enough for discovery; exact semantics still [GAP] (not blocking).

### Lab state at stop (handoff)

- Chroot `/mnt/g86v14c` (read-only except overlay); docs branch `docs/hmi-lab-visualization-2026-12-18`.
- Live processes: busd (new, pid 2785342), miniprov python (2865523, VehicleParameter+SystemInformation
  passive), real service_manager with new sbfake4 (2989240), AIRPlayer (3076520/3076532), weston
  nestedHA (1003369) + nest112 (981077), dlt-daemon/dlt-receive.
- Option-B binaries deployed: `/opt/swgl/bin/busd` + `/opt/swgl/lib/sbfake4.so` (compiled in
  docker `hmi-base5:latest`, gcc 6.3 — **never** the host gcc). Backups: `/tmp/busd_old.bak`,
  `/tmp/sbfake4_old.bak`; sources `~/fw-intake/hmi-build/{busd,sbfake4}.c` (+ `.preB.bak`).
- tmpfs `/var/volatile/tmp` at 12% (cleanup §19). **`/tmp/frames` was deleted** → recreate the dir
  so framedump writes again.
- The broker socket is root-owned: Python clients need `sudo -n python3`.
- Lab binary patches pending restore at close: AIRPlayer PT_INTERP (backup
  `~/fw-intake/AIRPlayer.orig.bak`), MySubaruService NOP 0xf375d, libprcm.so jmp 0x2a1f0
  (backup `~/fw-intake/libprcm.so.orig.bak`).

## §21 — Dispatch gap verified with gdb: only PRCMServiceUser listens on the bus (2026-12-18, afternoon-2)

Live observation session (gdb attach, **observation breakpoints only**, no patches) on
AIRPlayer relaunched 3 times (pids 3076532 → 553337 → 1171251; the option-B flow is **deterministic**).

### [V] The lab died twice from a full tmpfs — watchdog installed

- `dlt_air33.log` grows ~**2 GB every 17 min** (DLT storm) → tmpfs at 100% → ENOSPC → AIRPlayer
  dies silently (last line WAIT_RECV, no crash trace).
- Fix: `truncate -s 0` + **watchdog** (background session) that truncates the log when it passes 1.5 GB
  every 20 s. With the watchdog the tmpfs stays at ~37%.

### [V] service_manager does NOT re-notify bus changes in the lab

- Test: kill miniprov (PID) and re-register it → new handles 125/126, conn fd changes 8→11.
- Result: **zero** new CONTROL 0x11/0x12, zero SET/SEND → service_manager does not notice.
- Cause: its startup calls CONTROL `0xd`/`0xf` (`BUS_CONTROL_SUBSCRIBE_SERVICE_STATUS` /
  `BUS_CONTROL_SUBSCRIBE_BUS_STATUS`, strings verified in the binary + `sm::ServiceMonitorImpl::
  IsDiff/_RegUnreg`) and **sbfake4 returns them as "not handled" (return 0)** → the subscription to
  bus changes does not exist in the lab → it never re-arms nor re-pushes the history after startup.

### [V] Runtime dispatch is BROKEN: only PRCMServiceUser listens (§16 hypothesis CONFIRMED)

Experiment: pushes to the app with gdb attached (breakpoints that log without stopping, `stop()->False`).

1. Push `DeviceServiceStatusHistoryProperty` (397 B, §20 format) to `HMI@ServiceManager` ×2 →
   sbfake4 delivers it (`RECV content=..., delivered=397` in the app log) but **zero hits** in
   `DeviceServiceStatusHistoryProperty::OnReceiveMessage` / `Setstatus` / `ServiceFacade::OnMessage`.
2. Burst of 24× `Param_Current_Indata` (13 keys §20) to `HOME_COMMON@VehicleParameter` →
   **24/24 hits of `BaseService::OnMessage` with `this` = PRCMServiceUser** (vtable +0x961c70 read
   from `$rdi` live) and **nothing else**.
3. Inside `BaseService::OnMessage` @0x4d45cc: `GetOpsOp(key)` → `GetOperationObj(key)` →
   **null → printf error + drop** (branches verified by disasm). The PRCM user does not have the
   operation `Param_Current_Indata` → discard. `OP_NOT_FOUND_printf` @0x4d4637 hit ×1 (verified).

**Conclusion [V]:** the pump (`BusAdapter::OnMsgReceiveHandler` @0x4d6daa → listener list)
dispatches to **a single listener: `sc::PRCMServiceUser`**. No runtime push can reach
`Param_Current_IndataProperty` nor the history property in this state. `gradeDest.initialzed:false`
is a direct consequence: although the AS3 receives the "service start" event (via CheckServiceStatus of
the initial history), the DATA never reaches it.

### [V] Listener registration architecture (why only PRCM)

- `BusAdapter::AddEventListener(IEventListener<_ServiceReceiveMsgEventType>*)` is called from
  **`BaseBuilder::Setup`** @0x4d2f5a (tail: `BaseService::AddOperationObj` +
  `BaseOperation::AddEventListener(_ServiceSendMsgEventType)`).
- `BaseBuilder::Setup` is called from **`sc::Director::Create(BaseBuilder*)`** @0x4d794a
  (sequence: virtual `MakeService` → `MakeNotifyModule` → virtual → `Setup`).
- `Director::Create` fires when each service is created from its BuildImpl (SCManager::Initialize).
- **A service is only a bus listener if its builder went through Director::Create→Setup.** In the lab,
  only PRCMServiceUser did it / keeps its BusAdapter alive.

### [V] The initial startup history does NOT go through the pump — separate synchronous path

- gdb attached **before** the app's bus sequence (3rd run): **zero hits** during the whole
  startup in `Initialize`/`Start`/`Subscribe`/`DSH_OnRecv`/`SF_OnMessage`/`BS_OnMessage` — yet
  the app consumed the history and reacted (REG 129/130 + DLT event
  `VehicleParameter Service Start on GradeDest`).
- **[I]** The startup `SubscribeOps`→history exchange is **synchronous** (SendAndWait inside the
  sc framework), separate from the event pump. Unsolicited pushes would only touch the pump → drop.
- **[V]** `ServiceFacade::Start` **is not called even once** in the observed window (including the
  startup): the VehicleParameter client's native subscribe is not even attempted via this path.

### [V] Refinements of the §20 gate

- `0xd1796` was the builder's **destructor**; the real construction is in
  `VehicleParameterBuildImpl::Create` @0xd27b2: `GetUserName()` → `mov $0x1,%esi` →
  `BaseBuilder::BaseBuilder(_SERVICE_TYPE=1)` → **Start's `0xc0==1` gate is consistent (passes)**.
- `ServiceFacade::Initialize` @0x4d853a: `0xc4=1` is set in **both** branches (type==1 and !=1); the
  type==1 branch does `GetObject(name)` and, if null, `SCManager::Initialize(ServiceManagerUserBuildImpl)`
  (vtable 0x9a8520) — registers the client toward `<name>@ServiceManager` (§18).
- `SCManager::Initialize(BaseBuildImpl*)` @0x4d7ed0: virtual `Create` of the impl → for each created
  service it inserts `map[svc->GetName()] = svc` into the SCManager (name = BaseService virtual).

### [I] Synthesis of the real state

The lab app works like this: (1) synchronous startup consumes the history → AS3 knows VehicleParameter
"started" → (2) the AS3 **should** subscribe (`subscribeParamCurrentIndata`) but the retry never
fires (zero retry DLT lines in 3 runs) and the native `Start`/`Subscribe` never run,
and (3) even if data arrived by push, the pump discards it (only PRCM listens). Three chained
layers; (3) is verified with gdb, (2) remains the primary gate.

### [GAP] — next step (reordered after §21)

1. **Layer (2), primary gate:** why the AS3 retry `subscribeParamCurrentIndata` never fires.
   Leads: the ANE exposes APIs to the AS3; look at the binding (ANE calls registered in
   `libHMIsvcontainer.so`) and which AS3 condition is missing (`gradeDest.initialzed` gets set... with what?).
   DLT does not log the retry → add breakpoints at the subscribe ANE entry point (find the
   table of ANE exported functions that the AS3 invokes).
2. **Layer (3):** make VehicleParameterUser a listener → find out what invokes
   `Director::Create` with its builder at runtime (the AS3→ANE client initialization?). Alternative:
   external stub injecting via the startup synchronous path (repeat the SubscribeOps exchange
   toward VehicleParameter and answer as the real service would).
3. Implement CONTROL `0xd`/`0xf` in sbfake4 (change notification) — needed for the real
   mechanics, but **does not unblock alone**: pushes will keep landing in PRCM until (2)/(3-listener) is solved.
4. History st1/st2 and valid grade/car_type/dest values: still [GAP], not blocking.

### Lab state after §21 (handoff)

- App alive: pid 1171251 (3rd run), bus handles 127-130; miniprov re-registered (125/126, fd=11);
  busd/service_manager/weston/DLT unchanged.
- **DLT watchdog active** (background session, truncates `dlt_air33.log` >1.5 GB every 20 s) — do not kill.
- Reusable observation scripts in the local scratch directory: `gdb_obs.py` (breakpoints
  log-only, edit labels as needed), `histpush.py` (history push), `pcipush.py` (push
  Param_Current_Indata 13 keys to HOME_COMMON@VehicleParameter), payloads in `/tmp/hist_push.txt`
  and `/tmp/pci_push.txt`. Attach: `sudo -n timeout -s INT <s> gdb -p <pid> -batch -x gdb_obs.py
  -ex continue -ex detach -ex quit`. Close with SIGINT to the gdb PID (ps chain: timeout→sudo→
  timeout→gdb) = clean detach.


## §22 — The HMI has a built-in dev mode: Win/Mac → defaults without bus (2026-12-18, night)

Context: the owner shows a screenshot from a collaborator with **the HMI rendering in QEMU** (home with
Radio/Media/Phone/Apps/Settings/Maintenance/Add Shortcut, in English). Question: did they do it differently
from the dispatch RE?

### [V] The SWF has a development fallback — decompiled with FFDec

- Decompiled SWFs: `Director20FHI.swf` (app) + the two `library.swf` of the `ServiceContainer.ane`
  (default + `META-INF/ANE/Linux-x86-64/` — the real platform one, 3.5 MB; that is where the
  `ServiceConnect` with `ExtensionContext` lives).
- `utils::DevelopmentEnvironmentSupport.isDevelopmentEnvironment` = **`Capabilities.os` starts
  with "Win" or "Mac"** (the OS of the host where the AIR runtime runs). On Linux → false.
- With dev-mode **true**, these classes skip the bus entirely:
  - `GradeDest.initialize()`: does not wait for subscribe nor data → `Param_Current_Indata.isValid()`
    (false) → **defaults `grade=3, dest=1, carType=4`** → `initialized=true`.
  - `SystemLanguage.as:87` and `ThemeSelector.as:83` → default language/theme (English — the
    collaborator's screenshot is in English).
  - `HomeMenuPresenter.as:200` — the screenshot's home grid has its own dev branch.
- AS3→native bridge (library.swf Linux): `ServiceConnect` creates
  `ExtensionContext("model.service.basic.ServiceConnect")` and calls
  `SCCreateService/SCBind/SCManagerSetup/SCSendOpsUpdate/SCGetParameter/SCReceiveDataUpdate/...`
  (table of 9 funcs @0x9a8c20, literal names confirmed by relocations). Pump: the native
  fires `StatusEvent` with cookie → AS3 `statusEventHandler` → `SCReceiveDataUpdate(cookie,
  OpsDictionary)` → dispatches to the operation → AS3 `update` callback → property. **On Win/Mac hosts
  the Linux native ANEs do not load** → the AS3 falls to the "default platform" stub (all trace+return 0)
  → `create()/setup()` "work" (0) → with dev-mode true the render comes up by itself.
- Full GradeDest AS3 logic (decompiled): `start()` ret 0 → if `ServiceStatus` arrives with
  **`serviceStatus == 2` (SERVICESTATUS_ACTIVE)** → `Param_Current_Indata.subscribe(0)` → when
  the property is valid → `initialized=true`. The ACTIVE event comes from `checkTargetServiceStatus()`
  (BaseServiceSingle): it looks in the cached history for the device with `services[]` containing
  "VehicleParameter" and **`reg_cnt > unreg_cnt`**. The AS3 history is **per device**:
  `{device, services[], reg_cnt[], unreg_cnt[]}` — NOT positional entries [name,device,st1,st2].

### [I] What the collaborator probably did

1. **HMI as a desktop AIR app on Windows/Mac** (or a Windows VM in QEMU — the window
   title): `Capabilities.os`=Win → dev-mode → everything with defaults → immediate render without bus.
2. **Full VM** where `service_bus.ko` — a **software** driver, needs no hardware — works
   for real: all services start, register as listeners, real driver history,
   full dispatch. Our chroot cannot replicate it as-is: sbfake4 replaces the driver and
   we only launch a subset of services → dispatch stays in PRCM (§21).
- The English + defaults in the screenshot point to variant 1 (dev-mode). [GAP]: confirm setup.

### [V] Potential shortcut for OUR lab (pending owner decision)

The check is `Capabilities.os.substring(0,3)=="Win"||"Mac"`. If the OS string returned by the
HU's AIR runtime (binary `AIRPlayer`/chroot libs, today "Linux") is patched **with backup**
(same discipline as the §15 PT_INTERP surgery) → `isDevelopmentEnvironment` true →
GradeDest/SystemLanguage/Theme/HomeMenu self-initialize with defaults → **the real HMI
would render in the chroot without resolving the §21 dispatch**. Enough for the aesthetics/
apps UI milestone; does NOT exercise the real data stack (for that: §21 or the full VM).

### [GAP] → updated with owner info (same day)

- The collaborator was testing **CarPlay wireless with a real iPhone** → consistent with
  variant 2 (VM with the full Linux guest): the screenshot's home IS the Linux HMI
  (Director20FHI — `Home_SwIcon_Maintenance` textures and handlers verified in the decompiled
  AS3). For a real iPhone over Wi-Fi in QEMU a real AP is needed: the usual way is
  USB-passthrough of a dongle to the guest (hostapd) or CarPlay over USB. [GAP]: the colleague's
  exact method (dongle passed to the VM? image/QEMU flags?).
- v9 observation (pre-boot attach with delayed launcher `launch_air_slow.sh` in
  `/var/volatile/tmp/`) ended with 0 hits — the STOPPED pid was again the wrong one (the parent
  launcher); repeat pointing at the child pid if that path is resumed.
- Repo note: the branch was reset to origin/main (squash merges #73-#75) and the lab's local commits
  were orphaned; recovered in a restoration commit + this §22. Still NOT pushed.

## §23 — FULL-SYSTEM VM: the full Linux guest boots with systemd + real service_bus (2026-12-18, night-2)

Session close: the full emulation (real v14 guest, all systemd) is **booted and with
the real bus working**; the display path (wayland guest→host bridge) is connected
at the transport level. Pending: Wayland resources across kernels and presenting a frame. The owner asked to document and stop here.

### [V] The VM image is the FULL REAL rootfs (not trimmed)

- `vmtest_rfs.img` = **3.67 GB ext4, copy of the real v14 rootfs** (not the "trimmed" one we thought):
  231 systemd units, `/usr/etc/hmi_contents/` (Director20FHI + VIEW_MODEs), AIRPlayer,
  `/usr/bin/weston`, `/lib/modules/denso/service_bus.ko`, `/usr/lib64/mesadri` (only
  `i915_dri.so`+`i965_dri.so` — **no swrast**).
- REAL boot in QEMU (q35, `-accel kvm`, kernel `NAVIHVOS_09_bzImage`, root=/dev/vda): systemd →
  `multi-user.target` → **`service_bus_load` loads the `.ko` → `/dev/service_bus` (chr 247:0)
  exists**, `service_manager` **active**, `stc` **active** (see below), `bus_proxy` fails (exit
  55, not fatal). Without `init=/bin/sh`.
- Cmdline used: `systemd.mask=mount-data.service mount-pdm.service adobeair.service
  weston.service` (no data partitions nor GPU in the VM; AIRPlayer is launched manually).

### [V] Offline edits to the image (reproducible)

1. `serial-shell.service` (shell on ttyS0, Restart=always) enabled in
   `multi-user.target.wants` — systemd does NOT give a shell on the serial console by default (with
   `init=/bin/sh` we had it; with real systemd the serial stayed mute).
2. `/opt/swgl/lib` (108 MB: libEGL/GLESv2/libLLVM-3.9/libdrm + `dri/{swrast,kms_swrast}_dri.so`
   62 MB) and `/opt/swgl/hb/ld.so` copied from the host to the SAME rootfs path.
3. `/opt/hmi_vm/bridge.py` (unix↔TCP bridge) and `/opt/hmi_vm/hmi_launch.sh` (chroot env:
   `LD_LIBRARY_PATH=/opt/swgl/lib:/usr/lib64:/usr/etc/adobeair/lib`,
   `LIBGL_DRIVERS_PATH=/opt/swgl/lib/dri`, `GALLIUM_DRIVER=softpipe`,
   `LIBGL_ALWAYS_SOFTWARE=1`, `WAYLAND_DISPLAY=/tmp/wbridge.sock`).

### [V] CORRECTIONS to earlier info

- **AIRPlayer carries NO PT_INTERP patch**: the chroot binary's interp is identical to the backup
  (`/lib64/ld-linux-x86-64.so.2`). It runs as-is with the rootfs ld (glibc 2.24); the GL libs
  from `/opt/swgl/lib` load under that glibc (tested: chroot and now VM).
- **virtio-net-pci PANICS this kernel** (it was already in guide §1 — I violated it by adding it): correct
  network = **`usb-net` via hotplug** from the monitor (`device_add usb-net,id=net0,netdev=n0`)
  → guest sees `usb0` (driver `cdc_ether`) → `udhcpc -i usb0` → 10.0.2.15/24 gw 10.0.2.2.
  Confirmed working.
- The kernel config is NOT extractable from the bzImage: `IKCFG_ST` exists but the gzip stream carries
  reserved flags + binary "FNAME" (Denso mangle) → abandoned (not a profitable rabbit hole).

### [V] stc requires the HU IP on the guest loopback

`stc` does not start (or the app stays in `SYN_SENT` to `172.16.21.2:54534/65004`) if the guest does not have
the IP. Fix: `ifconfig lo:0 172.16.21.2 netmask 255.255.255.255 up` + `systemctl restart stc` →
active. (In the chroot lab that IP lived on the host `lo` — same pattern.)

### [V] Wayland transport connection between guest and host

Guest without GPU nor KMS (i915-gvt kernel does not bind to QEMU; rootfs without swrast; the rootfs weston only
has drm+wayland backends). Solution: the guest's AIRPlayer is a wayland client of the **host
weston** through a TCP bridge:

```
AIRPlayer(guest) → unix /tmp/wbridge.sock → bridge.py(guest, threads)
  → TCP 10.0.2.2:14444 (slirp) → socat host TCP-LISTEN:14444,fork
  → unix /mnt/g86v14c/var/volatile/tmp/wldir/nest112 (host weston, DISPLAY :0)
```

- Verified state: full chain **ESTABLISHED** (guest `10.0.2.15:41130 → 10.0.2.2:14444`
  + host `127.0.0.1:36512 → 127.0.0.1:14444`); AIRPlayer alive and consuming CPU (softpipe).
- Env same as the chroot (same app↔weston pair already tested there: guest libwayland 0.3.0 against
  Debian weston — version negotiation OK over the wire).
- Final QEMU command: see §23 of the updated guide (pending dump to
  `tools/vm-emulation/`+`vm-setup-guide.md` when resumed).

### [GAP] Current blocker: wayland file descriptors (SCM_RIGHTS)

`/tmp/air.log`: `file descriptor expected, object (10), message keymap(uhu)` — the bridge passes
**bytes** but wayland sends events with **attached fds** (wl_keyboard keymap, shm buffers).
The TCP bridge carries bytes across two kernels. Unix-domain SCM_RIGHTS is local to one kernel. A remote Wayland implementation must recreate resources on the receiving side and synchronize buffer contents. Socket establishment is verified; display of a guest frame remains open.

### [GAP] Minor open items

- Listener `127.0.0.1:53000` in the guest (the app opens local connections there) — which service it is.
- `bus_proxy.service` exit 55 (waiting for the QNX/serial side? does not block service_manager).
- Final render on the host DISPLAY :0 unverified (blocked by the fds GAP).
- The dev mode (§22, `Capabilities.os` patch) remains as an alternative render shortcut if the
  fds bridge does not work out — **resolved in §24 (2026-12-21): the SWF-constant variant is verified
  and the HMI renders and is controllable in the VM.**

## §24 — VM HMI control: dev-mode patch verified, CAUTION renders, injected touch drives CAUTION→HOME (2026-12-21)

Resolves the §22/§23 open question ("dev mode remains an alternative render shortcut; owner decision
pending"): the shortcut is **verified**, the factory HMI **renders in the VM**, and an **injected touch
drives a real mode switch**. Lab bench: the QEMU full-system VM of the v14 Linux guest (§23) plus the
emulator display adapter; the stock QNX peer is absent, so bus-dependent paths stay dark.

### [V] The §22 shortcut, verified — and a cleaner variant

§22 established `isDevelopmentEnvironment = Capabilities.os.substring(0,3) ∈ {"Win","Mac"}` and proposed
patching the OS string the AIR runtime reports (today "Linux"). The verified approach instead edits the
**comparison constants inside the SWF**, leaving the `AIRPlayer` binary untouched:

- `Director20FHI.swf` → FFDec `-swf2xml` → constant pool: `<item>Win</item>` → `<item>Lin</item>`,
  `<item>Mac</item>` → `<item>lin</item>` → `-xml2swf`. The unedited round-trip is **byte-identical**
  (md5 verified), so the edit is surgical and reversible; the original is kept as a backup.
- Effect: the runtime still reports `Capabilities.os == "Linux"` (`substring(0,3) == "Lin"`), which now
  **matches the patched constant** → `isDevelopmentEnvironment` true → `GradeDest` self-initializes with
  defaults (`grade=3, dest=1, carType=4`), `SystemLanguage`/`ThemeSelector` fall back to English, exactly
  as §22 predicted. No `AIRPlayer` surgery, no service bus.

### [V] The factory HMI renders in the VM

With the patched SWF staged into the guest rootfs, the AIR app reaches a full init the stock VM never did:

- The `Director20FHI` state machine runs `InitialState → ReadyState → ActiveState`; DLT shows
  `ActiveContens[2] = VIEW_MODE_STATUS_BAR`, `ActiveContens[3] = VIEW_MODE_HOME`, the area containers
  `AreaStatus` / `AreaHomeMenu` / `AreaHvacLauncher` get created, and `VIEW_MODE_STATUS_BAR` reaches
  `StateActive`. **The CAUTION disclaimer dialog paints** (yellow triangle, safety text, green "I Agree"
  button) and holds stable across hundreds of screendump frames.
- Render path [V]: `AIRPlayer` presents one IVI surface (1600×480) → nested weston (ivi-shell) → the
  emulator compositor → Bochs VGA (BAR0) → QEMU → an 800×480 screendump. The surface only reaches the
  scanout when its layer visibility is forced (`LayerManagerControl set surface <id> visibility 1`); the
  stock `ViewManager` does not keep it visible in the VM (race below).

### [V] Injected touch controls the HMI (CAUTION → HOME demonstrated)

The emulator-side display adapter exposes a touch-injection interface (mechanism described at prose
level only; it is lab tooling, not stock HU firmware — [E], corroborated on our VM):

- A control socket on the compositor accepts a `T <x> <y>` command that synthesises a Wayland touch
  down/up on the presented surface; one-shot "agree"/"carplay" tap helpers and a USB-tablet backend
  (the guest kernel ships no `usbhid`, so the tablet HID report is read over usbfs) are also available.
- **Verified**: a touch at the "I Agree" button position drives the real Director flow — the CAUTION
  dialog closes and the app requests `VIEW_MODE_HOME`, creating `AreaHomeMenu` (DLT). This is the first
  end-to-end UI interaction demonstrated in the VM bench.
- Coordinates live in the 1600×480 surface space; the dialog/home occupy the left half (1:1 with the
  cropped 800×480 scanout), so the button sits at the same (x, y) in both spaces.

### [V] Obstacles to a stable, visible HOME (open)

- **`ViewManager` race**: the stock IVI scene manager NULL-derefs (`setTouchSurfaceOnChanged`) ~2 s after
  a mode switch, and again on every restart while the AIR surface is alive → a SEGV loop. Masking it
  keeps layer visibility but then CAUTION never enters `ActiveContens`.
- **HVAC `#2035`**: with `ViewManager` masked, `DirectorError … VIEW_MODE_HVAC_LAUNCHER Error #2035`
  triggers a recovery `ModeOff HOME_CONTENTS` that blanks the panel. HVAC needs climate data from the
  QNX bus, which is absent in the VM.
- Net: the CAUTION→HOME *logic* is proven, but a stable, fully-painted HOME frame is not yet captured.

### [GAP] Open items

- A stable visible HOME capture (needs the `ViewManager` race and/or the HVAC recovery resolved, or a
  render path that does not depend on them).
- Scene routing without `ViewManager` (why CAUTION does not become an active content when it is masked).
- Navigation beyond CAUTION→HOME (home tiles / other modes) via the injected touch.
- EU applicability: the observed chain is from the USDM unit; our unit is `TG7CMM130-680` EU [GAP].
