# Architecture & platform — living doc

Current state of the platform knowledge: how the unit is built, how it boots, and how the pieces talk to each other. Deep dives are the dated notes in this folder (evidence log at the bottom).

**Reference unit:** GR86 2023 · Denso CP1 HU · firmware `TG7CMM130-680` · region EU.

## Verified state [V]

### Dual OS + bridge
- QNX hosts cluster rendering, display routing, CAN middleware and vehicle services. Linux hosts the radio AIRPlayer, Director and view SWFs under Weston, along with projection, app audio and telematics.
- Bridge: kernel modules `hydra_core/proxy/sdio` + `service_bus` over SDIO, loaded by systemd units (`hydra_*_load`, `service_bus_load`, `heartbeat_load`).
- CAN hardware chain: PCI serial (`devc-serpci`) → `/dev/ser2` @ 921600 baud → `devc-uartmid` multiplexer → `/dev/uart1` → `CANMID_UART`.

### Boot chain
- QNX uses **SLM** (System Launch Manager) with `slm-config*.xml`: uart (CAN chain), all (~32 components incl. PRCM, diag_service, qnx_soft_vup, dlt-daemon), animation, cam, hmi. Linux side: systemd with 179 units (SoftVup, ViewManager, ShortcutService, androidauto, audioapp, …).
- Guest kernel + configs are RSA-signed (`bzImage` + `linux.config_N` + `.sign`); the QNX side verifies CRC at boot. Full detail: [qnx boot verification](../updater/2026-12-17-qnx-boot-verification.md) and the [modification guide](2026-12-12-hu-software-modification-guide-denso-cp1.md) §2.

### Service bus & control planes
- Service bus protocol (QNX ↔ Linux) reverse-engineered with a reproducible fake-bus recipe: [service-bus-protocol](2026-12-17-service-bus-protocol.md).
- [Symbol catalog](hu-functions-map.json) summarizes dynamic-symbol extraction for 200 QNX paths. The 134,020 export records include data symbols. Names and lists in the digest are truncated. The twenty historical extraction failures have unknown file type in this corpus.
- Hypervisor UDP control plane (hvCtrlServerStarter :50001 / hvCtrlServerClock :50002): request-gated, not injectable as shipped; audit in [hv-udp-control-plane](2026-12-17-hv-udp-control-plane.md).

### Filesystem mechanics
- qnx6 superblock checksum solved; raw-patch mechanics for planting debug scripts documented: [qnx6-raw-patch](2026-12-17-qnx6-raw-patch-and-superblock-checksum.md).
- FHI-sd engineering image contents + exhausted boot-trigger search: [fhi-sd](2026-12-17-fhi-sd-engineering-image.md).

### VM emulation
- The v14 Linux rootfs boots under QEMU; PRCM activation and the update RPC path were exercised end-to-end in the VM (PRs #23, #56).
- **The update RPC path is closed end-to-end in the VM [V]** — via the legitimate bus route, no stub and no phase machine: `Mvup_regist_service_start_ntiOps` (Call, param = integer 0) starts NTI (`reply:0`, `gu1_service_start_nti_flag` → 01), then `Mvup_req_soft_ver_chkOps` with a non-media tuple (`funckind=3`, or `1/0/0`) answers **`reply:6` synchronously** (outlen 201). The USB-scan tuple `1/1/1` never answers in the VM — the media-probe mechanism does not exist there [GAP]. `reply:6` semantics still undecoded [GAP]. Detail: [vm-prcm-activation](2026-12-18-vm-prcm-activation-findings.md) §Breakthrough.
- **Full-system boot achieved** (§23 of the findings doc): `vmtest_rfs.img` is a full copy of the real rootfs — systemd boots it, `service_bus.ko` loads (`/dev/service_bus`), `service_manager`/`stc` active. Display goes through a TCP wayland bridge to the host weston; the TCP bridge cannot transfer Unix file descriptors across kernels and no guest frame was observed. NIC must be `usb-net` hotplug (virtio-net panics this kernel).
- **The factory HMI renders and is controllable in the VM [V]** — an FFDec edit of the Director SWF's OS-comparison constants activates the built-in dev mode (§22), the Director self-initializes and the CAUTION dialog paints; an injected touch drives a real CAUTION→HOME mode switch. The touch-injection interface is emulator-side lab tooling [E]. Detail: [hmi-lab visualization findings](2026-12-18-hmi-lab-visualization-findings.md) §24.
- Setup guide: [vm-setup-guide](2026-12-17-vm-setup-guide.md) · status: [vm-radio-emulation-status](2026-12-17-vm-radio-emulation-status.md) · findings: [vm-prcm-activation](2026-12-18-vm-prcm-activation-findings.md) · tools: `tools/vm-emulation/`.

### HMI lab (host-chroot bench) [V]
- Separate from the QEMU bench: the v14 stack (service_manager, exfm/srm/pdmd, prcm, stc, MySubaruService, weston, real AIRPlayer HMI) runs as a **host chroot** with `/dev/service_bus` emulated by `sbfake4.so` over a `busd` unix-socket broker. The app boots to `Director20FHI Start` + Starling/OpenGL.
- Blocked at `gradeDest.initialzed:false` (black frames): vehicle-parameter pushes reach the bus layer and decode cleanly, but a gdb observation breakpoint proved they are **not delivered** to the VehicleParameter operation handler — the service "start" never completes and GradeDest never subscribes. Only `PRCMServiceUser` is a BusAdapter listener. ServiceManager's status history is built by polling the bus with CONTROL ioctl `0xC0106207`, which the emulator does not serve (empty enumeration) — leading suspect.
- **Route A (PRCM/power) tested 2026-12-18 — negative for the HMI goal:** the SlaveController emulator (`slc_emulator.py`, UART-over-TCP `172.16.21.2:54534`) drives the real `exfm`→`prcm` phase machine, but the host-chroot lab lacks the components prcm expects → CoLa restart storm + phase machine stalls at phase 1, prcm never broadcasts, and the app (whose PRCM client is not subscribed either) stays idle. Power is not the gate; the app-side service-framework start is. See findings §12.
- **CONTROL protocol decoded (option B, in progress):** `svc_bus_control(subcmd,ptr)`→`ioctl(fd,0xC0106207,&{subcmd,pad,ptr})`; subcmd 0x11 returns a count, 0x12 fills `{count:dword, entries[]}` (NUL-terminated service names + `_ServiceRegInfo`). `DeviceServiceStatusHistory` param contract RE'd (`device`/`services`/`reg_cnt`/`unreg_cnt`; the app's real history arrives empty). Next bounded test: fake-history push. See findings §9 gap 1 + §13.
- **Fake-history push run 2026-12-18 — received, NO reaction:** pushed a populated
  `DeviceServiceStatusHistoryProperty` (object entries) to `HMI@ServiceManager`; the app RECV'd
  it cleanly (no decode error) but did not react — `gradeDest` still false. Timing confound: the
  service-start decision happens at APP STARTUP, so a post-startup push can't re-trigger it.
  The real test needs the history present at startup → option B full CONTROL impl. See findings §13.
- **Refined conclusion:** the push was *delivered* (`delivered=563`) yet produced zero native
  reaction — but that failure is a **timing** confound (the app checks the history at STARTUP; the
  push arrived post-startup). Recon found `ServiceFacade::Start`/`CheckServiceStatus` reference
  `DeviceServiceStatusHistoryProperty@ServiceManager` → **the service start gates on the history
  status**, so option B (valid history at startup) is back as a serious candidate, coupled with
  option C (pin down the exact start gate). A positional-format retry was invalid (`routed=1`,
  destination not found — lab registration instability). See findings §13 + §14.
- **Stabilization + push round 2 (2026-12-18 pm):** killed the spinning `dlt-daemon`/`dlt-receive`
  (R-state ~18% CPU, log ballooned to 3.3 GB), truncated + relaunched them → DLT capture restored;
  the app's earlier `exit 101` did not reproduce (two stable runs, steady 1600x480 frames). Traced
  the app-startup wire: `SubscribeOps`→`DeviceServiceStatusHistoryProperty` to
  `ServiceManager@ServiceManager` returns `routed=1` every time even though the name IS registered
  and a direct probe routes fine (**[GAP]** client-path discrepancy; busd's pending/flush still
  delivers the history). ServiceManager sends the app an **empty** history (246 B, `reg_cnt:0`).
  Positional push round 2 with the app alive: **delivery confirmed** (`RECV: entregados 419 bytes`)
  yet still zero reaction → runtime pushes don't reach the property vector (§8 dispatch gap).
  **Next: option B — implement CONTROL 0x11/0x12 in sbfake4, restart service_manager, relaunch app.**
  See findings §15.
- **Rendering chase (2026-12-18 late):** goal reframed as a *test platform* (app-SW / wireless-AA /
  aesthetic mods); milestone = HMI renders. Found `miniprov.py` is **passive** (registers
  VehicleParameter/SystemInformation but never sends data; the app never polls them either) →
  GradeDest gets no vehicle data to draw. App **exits 101 recurrently** (53–167 s, variable; the
  injected-history run died fastest). VehicleParameter schema = `Param_Can`/`Param_Meter`/
  `Param_Indata`/`Data_CPRMKey`/… (no obvious grade/dest field). DLT lab storms (prcm CoLa/DC1,
  srm 8APM) are noise. Open: exit-101 trigger + the grade/dest wire format. See findings §16.
- **GradeDest mechanism RE'd + deep RE of the `sc::` startup (2026-12-18):** GradeDest consumes
  `Param_Current_Indata` (`grade`/`carType`/`dest_part_no`) via `GradeDest.Param_Current_IndataHandler`
  with a `subscribeParamCurrentIndata` retry timer — but the app **never sends anything to
  `VehicleParameter@VehicleParameter`** (its only SEND is `SubscribeOps`→ServiceManager). Deep RE of
  `libservice_container.so`: the startup (`ServiceFacade::Initialize`→`Start`,
  `BaseService::StartService`) is wholly coupled to the in-process SCManager + the
  `<svc>@ServiceManager` objects, and `Start` is a no-op unless the `0xc4` init flag is set. Root
  cause: the VehicleParameter client is gated by service discovery (empty history / SCManager) → it
  never subscribes → exit 101. Confirmation = option B (CONTROL `0x11/0x12`). See findings §17 + §18.
- **Option B CONFIRMED end-to-end (2026-12-18 night):** implemented busd op 6 (LIST) + sbfake4
  CONTROL `0x11/0x12`. Rebuilt in hmi-base5 (gcc 6.3) — the host gcc 15.2 emitted `GLIBC_2.34` refs
  the chroot (glibc ≤2.24) rejects; also cleared a 100%-full `/var/volatile/tmp` tmpfs whose ENOSPC
  had been silencing every sbfake4 log line. Verified flow: app `SubscribeOps`→
  `DeviceServiceStatusHistoryProperty` **triggers** service_manager `CONTROL 0x11 (BUFF_SIZE=754)` +
  `CONTROL 0x12 (STATUS=18 entries)` → service_manager builds a 1085 B history + `SET→SEND` to
  `HMI@ServiceManager` → app receives it + **registers `HOME_COMMON@VehicleParameter` /
  `HOME_COMMON@SystemInformation`** (discovery reaction) → **app no longer crashes** (>260 s vs the
  old exit-101 at 53–167 s). Remaining: app sits in `WAIT_RECV` for vehicle data and still sends
  nothing to `VehicleParameter@VehicleParameter`. Next: active provider (push `Param_Current_Indata`)
  → GradeDest renders. See findings §19.
- **Subscribe gate cracked + data format extracted (2026-12-18 afternoon):** DLT proves the app
  *does* get the event (`VehicleParameter Service Start on GradeDest`) but `gradeDest.initialzed`
  stays **false** — the app's VehicleParameter client never subscribes (bus trace: zero SENDs to it;
  a manual push is delivered by the bus yet ignored). Deep RE of the app ANE
  (`libHMIsvcontainer.so`, not stripped): `ServiceFacade::Start()` gates the real
  `ServiceSubscriber::Subscribe` behind 4 checks — `0xc4` initialized flag, `SCManager::GetObject
  ("VehicleParameter@VehicleParameter") != null`, `Setup() >= 0`, and `0xc0 (_SERVICE_TYPE) == 1`.
  Wire format of `Param_Current_Indata` extracted from the real decoder (`decode_STR_Param_Indata`
  @0x4b8d70): 13 JSON keys (`pid, ppw, car_mode_year, mac_addr, bd_addr, serial_no, part_no,
  ship_date, car_name, grade, dest_part_no, car_type, process_assy_no`); GradeDest uses
  `grade`/`car_type`/`dest_part_no`. Next: pin the `_SERVICE_TYPE` (builder ctors @0xd1796/0xd27da)
  + who inserts the service into the app's SCManager map. See findings §20.
- **Dispatch gap proven with gdb (2026-12-18 afternoon-2):** the app died twice (DLT storm fills the
  tmpfs ~2 GB/17 min → ENOSPC; watchdog now auto-truncates). `_SERVICE_TYPE` for VehicleParameterUser
  confirmed = 1 (`VehicleParameterBuildImpl::Create` @0xd27b2) so Start's type gate passes — but gdb
  observation (log-only breakpoints, live app ×3 runs) proves runtime pushes **never reach any
  property**: `BusAdapter::OnMsgReceiveHandler` dispatches every incoming message to a **single
  listener, `sc::PRCMServiceUser`** (vtable read from `$rdi` live; §16 hypothesis CONFIRMED), whose
  `BaseService::OnMessage` finds no matching operation → printf + drop. 24/24 `Param_Current_Indata`
  pushes + 2/2 history pushes landed in PRCM and died there. Listener registration happens only via
  `Director::Create(builder)` → `BaseBuilder::Setup` → `BusAdapter::AddEventListener` — a service is
  a bus listener only if its BuildImpl went through that path. Also verified: the startup
  SubscribeOps→history exchange does NOT use the pump (zero hits during boot with gdb attached
  before the bus sequence) — it's a synchronous side path; and `ServiceFacade::Start` is never
  called at all (the native subscribe is never even attempted). service_manager never re-pushes the
  history after startup because sbfake4 doesn't implement CONTROL `0xd`/`0xf`
  (BUS_CONTROL_SUBSCRIBE_*) — change notification doesn't exist in the lab. Next: (a) why the AS3
  `subscribeParamCurrentIndata` retry never fires (primary gate), (b) get VehicleParameterUser
  registered as a bus listener, (c) implement 0xd/0xf. See findings §21.
- Full detail (bus protocol, ANE gates, GradeDest AS3 flow, shm tricks, patches+backups, next steps): [hmi-lab-visualization-findings](2026-12-18-hmi-lab-visualization-findings.md).

## Open questions [GAP]
- Full RE of the QNX-side services (update RXSWIN path is UDS-gated seed-key; DataDump internals partially traced).
- Boot-chain signature details beyond CRC (BootGuard/fuses) — only revealable with an eMMC programmer.
- VM bench end-to-end package validation is blocked by two open items: the media-probe mechanism (how the real HU's verchk USB scan discovers media) and the `reply:6` semantics.
- HMI lab: CONTROL ioctl `0xC0106207` response format; what completes the service "start"; BusAdapter listener registration timing; valid grade/dest values; UI input path. Details in [hmi-lab-visualization-findings](2026-12-18-hmi-lab-visualization-findings.md) §9.

## Evidence log
- 2026-12-11 [cp15/gen6 RE + GR86 oracle](2026-12-11-cp15-gen6-firmware-re-and-gr86-oracle.md)
- 2026-12-12 [HU software modification guide](2026-12-12-hu-software-modification-guide-denso-cp1.md)
- 2026-12-16 [HU architecture map](2026-12-16-hu-architecture-map.md)
- 2026-12-17 [service bus](2026-12-17-service-bus-protocol.md) · [hv UDP control plane](2026-12-17-hv-udp-control-plane.md) · [qnx6 raw patch](2026-12-17-qnx6-raw-patch-and-superblock-checksum.md) · [fhi-sd image](2026-12-17-fhi-sd-engineering-image.md) · [VM status](2026-12-17-vm-radio-emulation-status.md) · [VM setup guide](2026-12-17-vm-setup-guide.md)
- 2026-12-18 [VM PRCM activation findings](2026-12-18-vm-prcm-activation-findings.md)
- 2026-12-18 [HMI lab visualization findings](2026-12-18-hmi-lab-visualization-findings.md) — §22 built-in dev mode, §23 full-system VM boot; §24 (2026-12-21) VM HMI control: dev-mode patch verified, CAUTION renders, injected touch CAUTION→HOME.
