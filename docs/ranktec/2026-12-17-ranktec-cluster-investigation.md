# F2 Deep Investigation — OEM Cluster (原厂仪表增强 / RankTec Cluster Enhancement): how our HU feeds it, and how to replicate RankTec's features

**Unit:** GR86 2023 · HU Denso CP1 · firmware `TG7CMM130-680` · region EU
**Date:** 2026-12-17
**Sources:** QNX v11 (`fw-intake/early.ifs` + `basefs.ifs`, extracted with `fw-intake/rsa/dumpifs/dumpifs`; listings `early_ls_g86.txt`/`basefs_ls_g86.txt`), QNX OS image `fw-intake/gr86_v11_qnx_rfs.img`, Linux rootfs v14 (`/mnt/g86v14`), BRZ F41 (`/mnt/v14`), CP1.5 (`/mnt/cp15lin`, `cp15-corpus/ifs-*`), DLT corpus (`fw-intake/pi-backup/drec_12dic_noche/`, `drec_coches/`), RankTec dumps (`ranktec-re/guide.html`, `root_.html`, `page_store_development.html`, `page_dev_2.html`, `page_dev_3.html`), vendor notes (not versioned): ranktec.md, repo docs (`docs/architecture/2026-12-16-hu-architecture-map.md`, `docs/personalization/2026-12-16-hu-customization-aa-cluster-wallpapers.md`, `docs/can/2026-12-16-vehicle-data-app-feasibility.md`), Toyota MY22 eBrochure / UK press kit / 2023 QRG (web), BRZ 23MY service manual text (`fw-intake/manual/`).
**Method:** fully offline analysis; nothing flashed. Extraction scratch: `analysis-scratch/cluster-extract/` (binaries pulled from IFS), `analysis-scratch/dlt-meter/` (DLT scans).
**Convention:** **[V]** verified (symbols/strings/RE/logs) · **[I]** inference · **[GAP]** no evidence yet.

---

## 0. Executive summary

- The GR86 cluster is a **7-inch fully digital TFT** driven **by the head unit's QNX side** — not a self-rendering cluster ECU reading CAN by itself. The HU renders it with `MIDDraw` (48 MB GLES renderer, QNX display #2 by default) and moves data to the cluster through `devc-metermid` ("METER MIDDLE", a QNX resource manager that **shares a single UART port among meter applications**, `/dev/MeterCom`, plus a **GMSL serializer** link and GPIO control lines). RankTec's vendor statement about a "dedicated cable connecting the head unit to the instrument cluster" matches this architecture. [V corpus + [I] cable interpretation]
- The gauge model is **data-driven**: ~100 service messages (`SEND_*`) → `MeterCore` → PPS objects (QNX property/object serialization, `libpps_object.so` `HCUPF::PPSBaseObject`) → `devc-metermid`/`MIDDraw`. **Layout/gauge definitions are CODE (embedded in `MIDDraw`: numbered RM textures + draw routines), not data files** — but *which* layout/state is shown IS data (`MET_LAYOUT_STATE_INFO`, `ECO_GAUGE_AREA_DISP_INFO`, `CSTM_UNIT`, TBT/map states, XMode switches) settable via `MeterAppSvc` (present on both QNX and Linux sides). [V]
- RankTec's cluster features (new layouts, anime themes, web-designed gauges) **cannot be expressed through the stock control surface** (no "draw this" API — repo doc `2026-12-16-hu-customization-aa-cluster-wallpapers.md` §2). Their product therefore implies a **patched/replaced meter renderer on the QNX side fed by their own asset format** — consistent with their "factory binaries upload for adaptation" flow. The one feature that IS reachable on stock firmware with low risk: **custom boot animation** (`OpeningAnimation_Meter` reads PNG frame sets from a filesystem path; the stock `Opening/Meter/` directory does not even ship). [V + I]
- The **CarPlay-nav-on-cluster** feature rides an existing stock pipeline (`MeterService` socket "navi Image path" → `ImagePathData` → `MeterCore`; `MIDDraw` `navi_imagepath`, `map_mode`, `cp_/aa_navi_guide_next_turn_info_icon_flag`; `MeterAppSvc` `DispMetMapDispState`/TBT). Replicable without renderer mods IF the gated "map display" function renders what we need. [V pipeline + GAP on render content]

**Pipeline (verified chain, left→right):**

```
CAN (21 RX ids) ──> CANMID_UART ──> service bus (sc::)
                                      │
   VehicleInformation / VehicleParameters / DriveMode(XMode) ─┐
   AA/CarPlay nav + audio metadata (Linux _ps via hydra/SDIO) ─┤
   Radio/DAB/SDARS, phone, DRUF/DMS, Navi, LayoutCtrl, Mode ──┘
                                      │
                              MeterService (sc:: service, basefs)
                              + SocketTask: "navi Image path" from external apps
                                      │  metersvc structs (JSON-serialized, json_c)
                                      v
                              MeterCore (early)  ~100 SEND_* handlers
                              pps_encoder_* ──> PPS objects
                                      │
              ┌───────────────────────┴────────────────────────┐
              v                                                 v
   devc-metermid (early): "METER MIDDLE"            MIDDraw (early, 48 MB):
   /dev/MeterCom resmgr · PPS decode                GLES + RM numbered textures
   UART mux (1 port, N apps) · GMSL serializer     fonts C:/wtle/fontdata/
   init/reset · GPIO (VMUTE CNTL2, wake/shutdown)   renders on QNX display #2
   handshake "Meter ECUver/COMver"                  sync: /dev/shmem/platform/
   states: HANDSHAKE/EXIT/FAIL/SER_RESET/BLACK       {firstMeterDrawing,meterready,
   frames: 4-byte checksum, DigitalSpeed/               screen_initialized}, /semMeterDraw
   AnalogSpeed/OdoVal                          boot: OpeningAnimation_Meter (PNG sets,
              │                                  libscreen, VIEW_MODE_OPENING_METER)
              v
   [dedicated cable HU↔cluster — vendor]  →  7" TFT cluster (Normal/Sport/Track)
```

---

## 1. Q1 — How does the HU feed the TFT cluster?

### 1.1 What RankTec declares

- Vendor (Reddit r/GR86 t3_1ydazjf, u/Careless-Leg7311), quoted in skill ref `ranktec.md`: **«dedicated cable connecting the head unit to the instrument cluster, originally included for other Subaru models»** — i.e. the cluster TFT receives its feed over a dedicated HU↔cluster cable, and the harness/cable concept existed on other Subaru models first. [V quote]
- Their apps "run natively on your factory head unit"; vendor: **«install custom applications onto the Linux-based head unit»** (`ranktec.md`). The cluster features (原厂仪表增强 0.9.0) nevertheless touch the QNX-side meter stack — see §3. [V quote, [I] implication]
- `guide.html` (manual): the Key is needed «to sync custom gauges, themes, and boot animations» — cluster content is synced through their Key/cloud channel, not by the stock HU. [V quote]

### 1.2 What our firmware corpus shows — the meter stack (all GR86 v11 QNX) [V]

Binaries (paths in `early.ifs` / `basefs.ifs`; sizes from IFS listings):

| Component | Location | Size | Role (evidence) |
|---|---|---|---|
| `usr/bin/MIDDraw` | early | 48,297,720 B | Cluster renderer: GLES (`libGLESv2.so.1`, `eglGetDisplay`, `glDrawElements`, `glCompressedTexImage2D`), QNX screen (`screen_create_window`, `screen_blit`, `/dev/screen/0/blt-%d`), numbered-texture API (`RMreference_get_texture_by_number`, `RMtexture_get_bitmap`), fonts `C:/wtle/fontdata/`, data in via `/dev/MeterCom` (`middle_open success. fd=%d`), sync objects `/dev/shmem/platform/{firstMeterDrawing,meterready,screen_initialized}` + `/semMeterDraw`. CLI: `-d QNX display number (default:2)`, `-i QNX pipeline number (default:2)`, `-p PPS file path custom`, `-r screen rotate mode`, `-x/-y screen offset`, `-z QNX display z-order (default:100)`, `-t STS send mode`, `-s swap interval`, `-w FPS calc width` |
| `usr/bin/MeterCore` | early | 189,736 B | HU→MID render hub: ~100 `SEND_*` message handlers (AA/CP nav+audio, FM/DAB/SDARS, phone, DRUF/DMS, ECO gauge, `SEND_MET_LAYOUT_STATE`, `SEND_MET_MAP_DISP_STATE`, `SEND_TBT_INTERRUPT_DISP_CHANGE`, `SEND_SPEED_LIMIT`, `SEND_VOLUME_DISPLAY`, …); fields `tachorev_val`, `tt_revredzone_sts`, `odo_val`/`odo_fail`/`odo_lock`, `speed_limit`, `xmode_sup`, `cstm_shift`; PPS encoder (`pps_encoder_*`, `PPS_TBL_SIZE = %d`); POSIX mq; power integration (`PRCM_responsePowerEvent`, `EXFM_registLinuxOnlyReboot`); `MeterEcuSoftwareVersion`; diag (`DU_SetDiagCode`) |
| `usr/bin/devc-metermid` | early | 50,999 B | QNX resource manager (resmgr_attach) providing `/dev/MeterCom`; **self-description string: `DESCRIPTION=METER MIDDLE share a single UART port among different application`**; serial config (`tcsetattr`/`cfsetispeed`), **GMSL serializer control (`GMSLSERLIB_SerializerInit`/`GMSLSERLIB_SerializerReset` via `libgmslSerializerLib.so.1`)**, GPIO (`gpioLib`: `VMUTE(CNTL2) -> Lo`, `do_command cmdarg[..] shutdown_req[..] wakeup_req[..]`), PPS decode (`pps_decoder_parse_pps_str`, opens `/pps/%s?wait,delta`), handshake with the cluster: `Meter ECUver:%s COMver:%d`, state machine (`HANDSHAKE_SEQ`, `EXIT_SEQ1/2`, `FAIL_SEQ1`, `SER_RESET_SEQ`, `BLACK`, `DELAYED_SHUTDOWN`, `NORMAL`, `WAITING`, `LFLT_CHECK`), checksummed frames (`MET check sum is 4byte`, `recv=%lu sumok=%lu sumng=%lu …`), values `OdoVal[..] DigitalSpeed[..] AnalogSpeed[..]` in `MIDDraw Down Black screen …`, timing stats (`UART RECV-SEND laptime(us)`, `UART cycle dist`). Build stamp `DATE=2022-08-28-11:56:34-JST HOST=hcuuser-VirtualBox`. DLT appid `METM2AMMC` |
| `usr/bin/MeterService` | basefs | 5,554,528 B | sc:: service (SLM member in `etc/slm-config-all.xml`; `meterready` waits `/dev/shmem/platform/meterready`). Bridges ~20 domains (Android/CarPlay/CarLife/Starlink/WeLink/BTAudio/Sdars/SolidMV/UsRadio/TelePhone/Druf*/ClockSetting/Connection/LayoutCtrl/ModeMediator/FactoryDataReset/SysInfo/Extin) into `nativesc::metersvc` structs; **SocketTask server receives `navi Image path[%s]` from an external app → `ImagePathData` → MeterCore** (`[SocketTask]ImagePathData can't be Send to MeterCore!!`); uses json_c (`json_loads/json_pack/...`) |
| `usr/bin/OpeningAnimation_Meter` | basefs | 119,024 B | Cluster boot animation player (see §3.3) |
| `usr/lib/libMeterAppSvcsvcontainer.so` | basefs (+ **Linux rootfs**: `/mnt/g86v14/usr/lib64/`, `/mnt/v14/`, `/mnt/cp15lin/`) | 708,720 B | `metersvc` service/client library: `SetMetLayoutState`, `SetMetMapDispState`, `SetECOgaugeAreaDisplayInformation`, `SetCstmUnitInfo`, `SetIssSWInfo`, `SetVdcSWInfo`, `SetXModeSWInfo`, `MeterEcuVersion`, `StatusAreaDisplayInformation`, `SetTBTInterruptDisplayChangeInformation`, `ClearVolumeDisplayInformation`, properties `DispMetLayoutState`, `DispMetMapDispState`, `DispMetMapFpsState`, `ECOgaugeAreaDisplayInformation` (+ `*_ChangeFunctionPresent`/`*_Validity` gates). Linux user: `volumedisplay` (`/mnt/g86v14/usr/bin/volumedisplay` references MeterAppSvc) |
| `usr/lib/libpps_object.so` | early | 307,336 B | `HCUPF::PPSBaseObject` (`pps_open/pps_read/pps_write/pps_close`, `getObjectName/getObjectPath`), `HCUPF::ContextManager`/`MessageContext`/`Client` — object serialization over QNX PPS-style named objects |
| `usr/lib/libdispmet.so`, `libdispcan.so`, `libdispdiagcan.so` | early/basefs | — | `DISPLIB_Met_Init/Send/End` → MeterMiddle fd → `/dev/MeterCom`; `DISPLIB_Can_*` (CAN→display, devctl `D_CANMID_REGISTER_BITMASK`/`D_CANMID_RECV_SET_TIMEOUT`, "meter canid" strings in `fw-intake/cfg_libdispcan.so`) |
| `usr/bin/devc-i2cmid` | early | 71,191 B | companion "mid" driver (I2C) — [GAP] role |

### 1.3 The physical link — evidence and open questions

**Verified:**
- The HU's QNX side renders the cluster (MIDDraw on **QNX display #2** by default — `-d` option; `display-%d is Not found error!` enumeration strings). [V]
- `devc-metermid` multiplexes **one UART port** among meter applications and controls a **GMSL serializer** + GPIO lines; it handshakes with a **"Meter ECU"** (software version + COM version). [V strings]
- Direction of data: repo `docs/can/2026-12-16-vehicle-data-app-feasibility.md` §4–5 [V, DLT trace]: `DISPLIB_Met_Send OK` ×1137, `[PII][SEQ]CCU to MET SEND` ×580, `MET to CCU RECV` ×157, `MeterEcuSoftwareVersion` ×134, `MIDDraw` ×181 — **the cluster (MET) receives display data from the HU (CCU)**; the only live vehicle data crossing was `SEND_SPEED_LIMIT` + ECO gauge in that capture.
- The QNX OS image contains **both GMSL ends**: `GMSLDESER` (deserializer — camera capture, `/dev/i2c6d`, `libcapture-videosource-GmslDeserializer.so.1` in basefs) and `GMSLSERLIB` (serializer library — **used only by `devc-metermid`** among extracted binaries; `grep -rl` over `/mnt/g86v14` found no Linux consumer). [V]
- CP1.5 (Subaru) carries the **same design**: `cp15-corpus/ifs-early/usr/bin/devc-metermid` has identical strings (`METER MIDDLE…`, `GMSLSERLIB_SerializerInit`, `Meter ECUver:%s COMver:%d`, `MIDDraw Down Black screen OdoVal[..] DigitalSpeed[..] AnalogSpeed[..]`) — platform-wide, consistent with the vendor's "originally included for other Subaru models". [V]
- Toyota hardware: GR86 ZN8 = **7.0-inch fully digital TFT gauge cluster** with Normal/Sport/Track modes (MY22 eBrochure: «7-in. Thin-Film Transistor (TFT) GR digital gauge cluster with LCD Multi-Information Display (MID)»; UK press kit: boot animations for «the eight-inch centre touchscreen and the driver's seven-inch multi-information display», binnacle «features a multi-information display … to the left of the single-dial tachometer with central speed read-out»; MotorTrend: «round, needle-less tachometer», speed as digits). [V web]
- Our DLT corpus shows the whole stack **alive on our unit** (Dec 12–13 captures): context `DN_MET_APP` carries four appids — `MCOR2AMCC` (MeterCore, 62,737 recs), `METM2AMMC` (metermid driver, 41,211), `METS2AMSC` (MeterService, 37,132), `MIDD2AMIC` (MIDDraw, 20,830) — with live `HANDSHAKE_SEQ`, `Render state: UNKNOWN to BLACK`, `metctrl: health_chk rcvOK=…`, `UART RECV-SEND laptime`, `SEND_AA_DISTANCE_INFO`, `[DistanceToGuidancePoint Property]Android_distToGuidePoint[…]` (AA nav reaching the cluster path), `MIDD4: <5 floats>` telemetry records (18,893 in one capture; col0 ≈25–30, col2 ≈31.5–38.8 — plausible temps; col1/3/4 small — [I] G-force-ish, meaning [GAP]). [V records, [I] field meaning]

**Open questions [GAP]:**
1. **Video vs data split:** does the cluster panel receive (a) rendered video from the HU (GMSL serializer → coax → cluster-side deserializer), (b) display *data* over the shared UART that the cluster-side hardware renders, or (c) both (UART for control/needles/power + GMSL for video)? The strings support a data link (`DigitalSpeed`/`AnalogSpeed`/`OdoVal` frames, checksums) AND a GMSL serializer; `MIDDraw` rendering on a QNX display supports a video path. Cannot be resolved offline.
2. Which physical UART (and baud) `devc-metermid` opens — the CAN chain already uses `devc-uartmid`→`/dev/uart1` for CAN; metermid has its own `tcsetattr` code path. [GAP]
3. QNX display topology: which display index is the cluster panel (MIDDraw default 2 [V]), panel resolution, and who launches MIDDraw with which args (no exec/fork imports in MeterService/MeterCore; likely a PSM manifest or startup script in the OS image — `bin/MIDDraw` appears in the OS-image file table region). [GAP]
4. What the "Meter ECU" inside the cluster is (display controller? gauge MCU? both) and whether `AnalogSpeed` refers to a needle variant or analog-style bar rendering (the GR86 tach is «needle-less» per MotorTrend). [GAP]
5. Service-manual cross-check: BRZ 23MY text shows combination meter i97 (40-pin) with illumination/CAN circuits; the wiring-diagram text dump does not let us confirm a dedicated HU↔meter video/link pair. [GAP]

### 1.4 Verdict on Q1

**[V]** The HU (QNX side) owns the cluster rendering and data path: `MIDDraw` renders, `MeterCore`/`MeterService` feed it, `devc-metermid` moves frames over a dedicated shared-UART link (with GMSL serializer + GPIO control) to the cluster, which handshakes as "Meter ECU". **[I]** The RankTec "dedicated cable" = this HU↔cluster link (UART + likely GMSL video/coax). **[GAP]** exact electrical split and panel geometry.

---

## 2. Q2 — What data model moves the gauges? (MIDDraw "data-driven" — verified and deepened)

### 2.1 The control pipeline [V]

1. **Domain services** (sc:: framework, `libservice_container.so`) publish properties/messages: vehicle data (`VehicleInformation`: `Acc, Rev, ShiftPos, VehicleSpeed, SteeringAngle, Odometer, Bright, …`; `VehicleParameters`: `Param_Can/Param_Indata/Param_Meter/…`), projection (`AndroidAutoScreenStatus`, `NavigationStatus`, `MediaPlaybackMetadata`), radio, phone, DRUF/DMS, `LayoutCtrl` (`LayerConfiguration`), `ModeMediator`.
2. **`MeterService`** subscribes/bridges them into `nativesc::metersvc` structures — serialized with **json_c** (`json_loads/json_dumps/json_pack` symbols in `libMeterAppSvcsvcontainer.so`): `MET_LAYOUT_STATE_INFO` (+`_FUNC`, +`_OP_VALIDITY`), `STATUS_AREA_DISP_INFO`, `MET_MAP_DISP_STATE_INFO`, `ECO_GAUGE_AREA_DISP_INFO`, `TBT_INTERRUPT_DISP_INFO_FUNC`, `CSTM_UNIT`, `VDC_SW`, `XMODE_SW`, `ISS_OFF_SW`, `MET_BOOST_DISP_STATE_INFO`. It also accepts **navi image paths over a socket** (`SocketTask`, `[SocketTask]navi Image path[%s]`).
3. **`MeterCore`** fans out ~100 `SEND_*` messages into PPS objects (`pps_encoder_start_object/add_int/add_string/end_object`, `PPS_TBL_SIZE`), via POSIX mq and/or `/dev/MeterCom`; integrates PRCM/EXFM power events; queries nav (`NaviGetCurrentRoadInfo`, `REPLY_GET_AA_NEXT_GUIDANCE_INFO`, `REPLY_GET_CP_NEXT_GUIDANCE_INFO`, …).
4. **`devc-metermid`** decodes PPS (`pps_decoder_*`, `/pps/%s?wait,delta`) and ships checksummed frames over the shared UART; **`MIDDraw`** consumes the same data path (`/dev/MeterCom`, `RECEIVE: recv=… sumok=…` logs) and renders.
5. **`MIDDraw`** draws with GLES using **numbered RM textures** (`RMreference_get_texture_by_number(texid)`, `RMtexture_get_bitmap(texid)`) + GLES (`glCompressedTexImage2D`), fonts from `C:/wtle/fontdata/`, and blits via `/dev/screen/0/blt-%d`; signal files `/dev/shmem/platform/{firstMeterDrawing,meterready,screen_initialized}`, `/semMeterDraw`.

### 2.2 Layout/gauge definitions: CODE, not data [V] (with [GAP] nuances)

- `MIDDraw` is a **self-contained 48 MB renderer**: gauge/icon identities are string constants in the binary (`volume_icon`, `temp_icon`, `speed_limit_icon`, `eco_gauge_area`, `eyesight_draw01..12`, `dms_user_icon`, `eye_alk_icon`, `navi_direction_icon`, `navi_road_shield_icon`, `navi_guide_icon`, `si_icon_state`, `telcallerdisplay`, `aa_navi_guide_next_turn_info_icon_flag`, `cp_navi_guide_next_turn_info_icon_flag`, `rab_wrn_icon_fix/_int`, `vr_change_icon`, `map_mode`, `si_mode`, `eye_acc_mode`, `simple_mode`, `NORMAL`, `IGOFF_*`, trip/odo field names `iss_savefuel_*`, `aven_tripa_val`, `odo_val`, `fuelseg_val`, `xmode_sup`, `cstm_shift`…). No external image/icon resource paths exist in the IFS for the meter (repo doc §2: «icons/gauges are graphics embedded in the binary»). [V]
- **No gauge/layout definition files** (XML/JSON/binary layouts) exist in either IFS listing for the meter stack. The only file-based inputs found: fonts (`C:/wtle/fontdata/` — [GAP] whether that tree ships in the IFS or is built-in), PPS runtime objects, and boot-animation frames (§3.3). [V listing grep]
- **What IS data:** which layout/state is active — `SetMetLayoutState`/`DispMetLayoutState` (`MET_LAYOUT_STATE_INFO`), layout-change *capability* gating (`DispMetLayoutChangeFunctionPresentProperty` / `…_ValidityProperty` — the stock firmware explicitly models "layout change function present/valid"), `SetXModeSWInfo` (drive mode Normal/Sport/Track → `xmode_sup`), ECO gauge area info, units (`CSTM_UNIT`), TBT interrupt, map display state, status area. So: **the set of possible renderings is fixed in code; the selection/state is data.** [V]
- **GAP nuances:** (a) whether the RM texture bank is embedded in the 48 MB ELF or backed by a file/PPS object — `RMreference_get_texture_by_number` RE pending (repo doc already flags this); (b) what lives in `/pps/` at runtime (QNX PPS-style named objects — `ls /pps/` on a live HU would settle it); (c) CP1.5's `MIDDraw` is **53.6 MB vs GR86's 48.3 MB** — the Subaru variant may carry extra layouts/icons (market/grade variants) — a cheap differential-strings lead. [GAP/I]

### 2.3 Telemetry observed on our HU [V]

- `MIDD2AMIC` logs `MIDD4: f1,f2,f3,f4,f5` continuously (18,893 records in the Dec-12 capture): col0 range 25.2–30.0 (mean 29.7), col2 range 31.6–38.8 (mean 33.0), col1 0.25–3.51, col3 0.15–1.19, col4 0.16–0.34. Plausible reading: temperatures + small-magnitude channels (G-force/angles) — **[I], field meanings [GAP]**.
- AA navigation already reaches the meter path in stock operation: `SEND_AA_DISTANCE_INFO` (30,231 in MCOR), `[DistanceToGuidancePoint Property]Android_distToGuidePoint` in both MCOR and MIDD records, `Android_state [ConnectState(3)]…` in METS. [V] — matches Toyota QRG footnote: MID shows «Navigation system-linked display*» when CarPlay/AA nav operates. [V web]

---

## 3. Q3 — RankTec feature-by-feature: what it would take on our HU

Notation: **Route FW** = firmware modification (patch/replace binaries or assets, delivered via our update-package rebuild `build_pkg_v2.py` (validator 57/57) or eMMC dump/flash rig). **Route RT** = runtime/app (persistent app + own runtime, RankTec-style). **Route CLEAN** = feed existing stock structures only, no mods.

### 3.1 Six+ new cluster layouts (RTI-000030 RELEASED 0.5.0; RTI-000018 RELEASED; Max = 13 sets)

**(a) RankTec declares** (kanban `page_dev_2.html`, RTI-000030): «新增环形驾驶、赛车矩阵、神力科莎、手动换挡、遥测曲线、赛车胶囊六款仪表，Max 版共十三套，并采用卡片总览方便切换» — six new layouts (ring driving, race matrix, Assetto Corsa-style, manual shift, telemetry curves, race capsule), 13 sets total for Max, card-overview switching UI. RTI-000018: «优化原厂仪表的多种显示布局» (layout optimization). Landing (`root_.html`): «12+ Motorsport Cluster Layouts», «Upgrade the left TFT display behind your steering wheel with live temperatures, G-force, 12+ motorsport layouts, brake/throttle traces, yaw rate…», «real-time CAN telemetry».

**(b) What we know about our HU:** stock `MIDDraw` renders a fixed set of layouts/gauges embedded in the binary (§2.2 [V]); layout *selection* exists (`SetMetLayoutState`, XMode Normal/Sport/Track) [V]; there is no API to add renderings [V repo doc §2]. Our CAN side can now supply rich telemetry: RPM = 0x040 bytes 2–3 LE mask 0x3fff confirmed by on-vehicle cross-check (repo commit `7e30e9b`), plus `VehicleInformation` services [V]. `MeterCore` already has `tachorev_val`/`tt_revredzone_sts`/`cstm_shift`/`xmode_sup` fields [V] — the data vocabulary for gauges exists; only the renderer lacks the graphics.

**(c) How we would do it:**
- **Route FW (realistic path):** patch/replace `MIDDraw` (add draw routines + RM textures for new layouts) and deliver via rebuilt update package or dump rig. Effort: **L** — MIDDraw interior is unRE'd (48 MB, GLES, RM API); but no need to RE it all: the work is (i) locate the layout/texture table, (ii) add assets, (iii) re-gate `DispMetLayoutChangeFunctionPresent/Validity` if needed, (iv) repackage. Cheaper variant: if the RM texture bank is file-backed (GAP §2.2a), asset swap instead of code patch.
- **Route RT (renderer replacement):** ship our own QNX GLES renderer bound to the cluster display, consuming the stock PPS/MeterCom data. Effort: **L-XL** — requires closing the display-binding + data-feed GAPs (§1.3) and a persistent QNX-side launch mechanism. This is very likely what RankTec does (see §4).
- **Route CLEAN:** cannot produce new layouts [V — no draw API]; best effort is creative feeding of existing structures (icon states, ECO gauge, units, layout switch among stock layouts).
- **Dependency note:** "live temperatures, G-force, yaw" need signal sources beyond the current 21-RX CAN set (G/yaw likely from ESC/gyro IDs not in our RX table) — RankTec's richer telemetry may come from their **OBD module** (RTI-000058, in dev) rather than the HU's own bus. [I]

**(d) Gaps:** MIDDraw RM texture bank (embedded vs file); layout table format; whether stock MIDDraw hides dormant layouts for other markets (CP1.5 diff lead); G/yaw CAN sources on GR86 bus; RankTec's actual layout mechanism (proprietary).

**(e) Next steps:** (1) differential strings/symbols CP1.5 `MIDDraw` vs GR86 `MIDDraw` (cheap, offline); (2) RE `RMreference_get_texture_by_number` backing store; (3) live `ls /pps/` + metermid frame capture on bench; (4) map G/yaw/temperature CAN IDs on the EC bus (extend the collaborator multi-bus logging, commit 7e30e9b).

### 3.2 Auto-restore of the enhanced cluster at every start (RTI-000044 RELEASED 0.6.1)

**(a) RankTec declares** (`page_dev_2.html`): «开启对应开关后，车辆每次启动会自动恢复增强仪表显示，无需手动再次打开应用» — with the switch on, the enhanced meter display auto-restores at every vehicle start, no need to reopen the app.

**(b) What we know:** stock boot chain: SLM → `MeterService` (member of `slm-config-all.xml`) → `meterready` (`/dev/shmem/platform/meterready`) → `windowrouter`/`AnimationManager` (`slm-config-animation.xml`); `devc-metermid` runs the HANDSHAKE_SEQ at boot (DLT [V]). Linux side: systemd (179 units) + hydra/service_bus bridge; `libMeterAppSvcsvcontainer.so` exists on Linux and `volumedisplay` already uses MeterAppSvc from Linux [V] — proving the Linux→meter-service-bus pattern. No stock third-party autostart hook for meter rendering exists [V absence].

**(c) How we would do it:**
- **Route FW:** moot — a patched MIDDraw is persistent by definition; nothing to "restore". [I]
- **Route RT:** a Linux systemd unit (our own, or the runtime's) that re-applies meter state at boot via `MeterAppSvc` (`SetMetLayoutState` etc.) — the `volumedisplay` pattern is the template [V]. QNX-side persistence would require SLM/PSM config edits = firmware route. [I]
- RankTec's need for "auto-restore" implies their enhancement is **not** persistent firmware — it is re-applied by their runtime 「车机环境」 at each boot (and possibly re-installed if an OTA reverts it). [I from vendor statements + feature semantics]

**(d) Gaps:** how RankTec's runtime achieves boot-time re-application on the QNX side (their channel, unknown); whether meter state set from Linux survives HU sleep/wake cycles.

**(e) Next steps:** bench test: Linux `MeterAppSvc` client setting `SetMetLayoutState`/`SetXModeSWInfo` and observing cluster + DLT (`DN_MET_APP`); check persistence across ACC cycles.

### 3.3 Custom boot animation on the cluster (RTI-000037 RELEASED 0.9.0; up to 6 groups)

**(a) RankTec declares** (`page_dev_2.html` RTI-000037): «支持在手机或网页裁剪上传个性化开机动画，最多保存 6 组，车辆启动时在原厂主仪表播放» — upload/crop a personalized boot animation from phone or web, **max 6 groups**, played on the OEM main cluster at vehicle start. Landing: «Custom Cluster Boot Animation — Personalized startup animation on the OEM digital instrument cluster» (+ separate «Custom Head-Unit Boot Animation — Replace the factory head-unit startup splash»).

**(b) What we know — this is the most stock-friendly feature [V]:**
- `OpeningAnimation_Meter` (basefs, 119 KB, QNX) plays **PNG frame sets** directly via `libscreen` + `libpng16` + `libimg` (`img_load_file`): frame template **`%s/%d-%d.png`** (directory/set-frame naming — consistent with multiple numbered groups), still image `…/AnimationImages/Opening/Meter/startup_image.png`, hardcoded base path **`/usr/local/base/usr/share/AnimationImages/Opening/Meter/`**. View mode: `VIEW_MODE_OPENING_METER`; lifecycle via app-service status (`LAUNCHING/FOREGROUND/TERMINATING` → `prepare()/start()/stop()`); DLT contexts `[OpeningAnimation]`, `[decode]`, `[png_animation]`, appids `RAuserMeter`/`RCuserMeter`.
- Stock assets: `usr/share/AnimationImages/Opening/Base/` = **60 `.pkm` frames** (magic `PKM 20\0`; header u16s 0x0320/0x01e0 = 800/480 [I] — matches the 800×480 panel resolution; frame size 192,016 B ≈ half of 800×480×4 [I] compressed/4:2:2) and `Loading/Base/` = 12 `.pkm`; CP1.5 uses grade dir `Opening/HighMiddle` instead of `Base`. **`Opening/Meter/` does not exist in GR86 v11 nor CP1.5** — the meter-animation slot is empty in stock firmware (the player either no-ops or falls back to the grade dir — selection logic [GAP]).
- CID boot animation is a different path: `OpeningAnimation_CID` → `AnimationManagerService` (`CreateAnimationWindow`/`PlayAnimation`/`StopAnimation`, `VIEW_MODE_OPENING_CENTER`) — HMI resources side (`.swf`/`.atf`, repo doc §3).
- Live confirmation on our HU: `DN_AMNG_2AMN` (AnimationManager, appid `AMNG2AMNC`) logs `[OpeningAnimationController]`, `createAnimationSetting`, `start animation` (339 hits in the Dec-12 capture) — the boot-animation machinery runs. [V]
- `/usr/local/base` is a boot-time symlink (`ln -Psf /usr/local/base` in the OS-image startup script region; version string `TG1CMM130-680` adjacent). [V]

**(c) How we would do it:**
- **Route FW (recommended, low risk):** place our frame sets under `usr/share/AnimationImages/Opening/Meter/` (create the directory — the binary already looks there [V string]) as `%d-%d.png` sets (6 groups = set numbers 1..6), delivered via **rebuilt update package** (asset-only change; no code patch) or dump rig. Effort: **S-M** (asset production + one packaging cycle; RE of the set-selection logic only needed if multiple groups must be switchable).
- **Route RT:** cannot write QNX-side filesystem assets from Linux without a persistent write channel (hydra bridge? [GAP]) — firmware route is cleaner.
- CID splash replacement = separate HMI-resource effort (`Design_Home*.atf` path, repo doc §3) [I].

**(d) Gaps:** how the player picks the set (config? PPS? grade dir? first-existing?); whether `libimg img_load_file` also decodes `.pkm` (stock frames are pkm, custom path is png — maybe png is only for the custom slot); cluster panel resolution/crop (sub-image offsets in the binary); whether `OpeningAnimation_Meter` actually runs on GR86 stock (no Meter dir shipped).

**(e) Next steps:** (1) RE `OpeningAnimation_Meter` selection logic (small binary); (2) bench: drop a `%d-%d.png` set into `Opening/Meter/` via update pkg, capture DLT `[png_animation]`/`[decode]` + photos of cluster at start; (3) check dec13 morning captures for boot-time meter logs.

### 3.4 CarPlay navigation map on the left side of the cluster (RTI-000051 RELEASED 0.9.0; RTI-000020 TESTING)

**(a) RankTec declares** (`page_store_development.html` RTI-000051): «使用无线 CarPlay 时，可在原厂主仪表左侧屏幕同步显示导航地图，并支持歌曲与导航信息提示» — with wireless CarPlay, the nav map syncs on the **left-side screen of the OEM main cluster**, plus song/nav info. RTI-000020 (overseas): wireless AA + nav synced on the OEM main cluster (testing, final vehicle tests). Landing: «Project CarPlay turn-by-turn navigation directly onto the left TFT screen of your instrument cluster», «Main Cluster CarPlay Navigation — Projects live turn-by-turn directions, distance, and route onto the left TFT of your instrument cluster».

**(b) What we know [V]:**
- The stock pipeline for map/nav on the cluster exists end-to-end: `MeterService` **SocketTask receives `navi Image path` from an external app** → `ImagePathData` → `MeterCore`; `MIDDraw` has `navi_imagepath`, `map_mode`, `cp_navi_guide_next_turn_info_icon_flag`, `aa_navi_guide_next_turn_info_icon_flag`, `navi_direction_icon`, `navi_guide_icon`, `navi_road_shield_icon`; `MeterAppSvc` exposes `SetMetMapDispState`/`DispMetMapDispState`/`DispMetMapFpsState` + `SetTBTInterruptDisplayChangeInformation`; `MeterCore` has `SEND_CP_DISTANCE_INFO`, `SEND_CP_NAVIGATION_INFO_UPDATA`, `SEND_AA_*`, `NaviGet*` queries.
- "Left side" semantics: GR86 7-inch cluster has a left info area next to the central tach dial (UK press kit: MID «to the left of the single-dial tachometer»); MIDDraw's `-x/-y screen offset` + sub-image crop support region-based placement. [V + I]
- Stock already shows *some* nav-linked info with wired CarPlay/AA (Toyota QRG footnote; DLT `SEND_AA_DISTANCE_INFO`/DistanceToGuidancePoint traffic [V]). RankTec's delta = **map image** on the left area (+ wireless dependency).
- Capability gating exists in stock: `DispMetMapDispChangeFunctionPresentProperty`/`…_Validity` — the "map display" function is explicitly modeled as present/valid flags [V] → likely gated per vehicle/grade; whether GR86 EU stock enables it = [GAP].

**(c) How we would do it:**
- **Route CLEAN (first attempt):** from a Linux app (or even our test harness), call `MeterAppSvc::SetMetMapDispState` + push navi image path via the `MeterService` socket, and observe whether `MIDDraw` renders a map region (DLT `DN_MET_APP` + photos). No mods if the gated function is enabled. Effort: **S** to test.
- **Route FW:** if the gate is off, flip `DispMetMapDispChangeFunctionPresent/Validity` behavior (config or small patch) — medium.
- **Route RT (full parity):** needs wireless CarPlay first (RTI-000017/000020 dependency; CP1.5 wireless stack port — repo `docs/2026-12-16-wireless-aa-cp15-subaru.md`) + a nav-image source on the Linux side (AA/CarPlay projection frames). Effort: **L** (chain of dependencies).

**(d) Gaps:** what `map_mode` actually draws (full map image? arrow strip? tiles?); who normally connects to the MeterService socket (port/protocol); where a map image would come from (Linux projection vs QNX `libNaviServicesvcontainer` — stock nav exists in firmware, 5.2 MB service); whether the left-area map is a stock capability RankTec merely *enables* vs a renderer mod.

**(e) Next steps:** (1) RE `MeterService` SocketTask (port, message format for ImagePathData); (2) bench: set map disp state + send a test image path, capture `DN_MET_APP` + cluster photos; (3) check `DispMetMapDisp*` present/valid values on our unit via a MeterAppSvc client; (4) CP1.5 comparison (Subaru nav integration).

### 3.5 Web gauge designer with one-click sync (RTI-000045 TESTING; related RTI-000054 RELEASED)

**(a) RankTec declares** (RTI-000045, `page_store_development.html`): «支持在手机或电脑网页自由排版仪表样式、选择丰富组件与背景素材，一键同步到原厂主仪表与中控屏» — free layout of gauge styles on phone/PC web, rich **components and background assets (背景素材)**, **one click syncs to the OEM main cluster and the CID**. Landing: «Custom Gauge Studio — Design your own head-unit (800×480) and digital cluster gauges right in the browser. Drag analog dials, RPM bars, shift lights, and numeric readouts…», «500+ Modular Gauge Widgets», «Works for Head Unit & Cluster», «synced via Wi-Fi». RTI-000054 (RELEASED): web theme studio for HU home/settings wallpapers (static + GIF), top-bar color, icons, **6 theme slots** switched from the radio.

**(b) What we know:** stock cluster = fixed renderer (§2.2 [V]); stock CID HMI = `.swf`/`.atf` resources with no set-wallpaper API (repo doc §3 [V]); no asset-injection API on either side [V]. RankTec's RTI-000045 text states the cluster **background is a replaceable asset** («背景素材» + sync to cluster) — for stock MIDDraw that means backgrounds are either fed images (like `navi_imagepath`) or part of the RM bank [I/GAP]. Their product proves a **data-driven custom renderer** exists in their stack (§4).

**(c) How we would do it (staged):**
1. **Phase 1 (stock-friendly, Route FW):** static asset swaps only — boot animation frames (§3.3), `.atf` wallpapers (repo doc §3 path). No designer.
2. **Phase 2 (Route FW + tooling):** patched `MIDDraw` (or replacement renderer, §3.1) with a **defined asset-bundle format**; our "designer" = generator tooling (layout JSON → bundle); sync = update-package delivery (we have `build_pkg_v2.py` + 57/57 validator) or a runtime push channel once the RankTec-style persistent-install vector is understood (open question in `ranktec.md` — MSC vs iAP2 agent).
3. **Phase 3 (Route RT parity):** web frontend + Wi-Fi sync + multi-slot store on HU (6 slots pattern from RTI-000054/000037/000030).
- Components needed: renderer mod (**L**), bundle format spec (we define — **M**), packer/preview tooling (**M**), delivery channel (**S** via update pkg; **L** via runtime agent), web UI (**M-L**).

**(d) Gaps:** RankTec's actual bundle/widget format (proprietary, not public); how their sync reaches the QNX filesystem from web (Key→HU channel — the sniff Plan A would capture payloads); whether their designer targets a patched MIDDraw or a full replacement renderer.

**(e) Next steps:** sniff their channel during a first install (Plan A, `ranktec.md`) — cluster/gauge payloads would reveal the asset model directly; meanwhile prototype Phase 1 assets.

### 3.6 Anime/2D character cluster theme (RTI-000036 IN DEV)

**(a) RankTec declares** (RTI-000036): «为主仪表设计二次元风格角色主题与动态视觉效果，同时保持关键行车信息清晰易读» — anime-style character theme + dynamic visual effects on the main cluster, keeping key driving info readable.

**(b) What we know:** same renderer constraints as §3.1/§3.5 [V]. Backgrounds are replaceable assets per RTI-000045 semantics [V vendor claim]; stock MIDDraw has `map_mode`/image-feed precedent (`navi_imagepath`) [V], generic background feed [GAP].

**(c) How we would do it:** theme = asset bundle (background + character art + effect sequences) for the patched renderer (§3.5 Phase 2); "dynamic effects" = GLES animation/sequence in the renderer or frame-set animation (the boot-animation PNG machinery §3.3 is the closest stock precedent for frame playback). Effort: rides on §3.1/§3.5 — no independent path.

**(d) Gaps:** MIDDraw background handling (embedded vs fed); animation support in stock renderer ([GAP]).

**(e) Next steps:** same as §3.1/§3.5; plus check whether any PPS object carries a background image at runtime.

### 3.7 Adjacent items (context)

- **RTI-000034 (RELEASED) background display:** «离开仪表设置页面后继续显示增强仪表» — their enhanced meter keeps drawing after leaving the settings page. This is app-lifecycle behavior of **their renderer app** (it must stay resident) — further evidence their cluster enhancement is an app/runtime renderer rather than a stock-service tweak. [V kanban + I]
- **RTI-000052 (RELEASED) TPMS on 中控仪表 (CID center meter):** the CID-side gauge app is on the HU's own 8-inch screen — for us that is HMI-resource/overlay territory (`.swf`/`.atf`, `AnimationManager`/`LayerManagerControl`), with TPMS data available from vehicle services (`libVehicleCustomizationsvcontainer` `DspInfo_*` family; our CAN work) — **easier than the cluster** (no QNX renderer mod). [I]
- **RTI-000049 (RELEASED):** Pro tier + temperature/G-value direction optimization — marketing/perf, no new mechanism. [V kanban]

---

## 4. Q4 — What the web designer implies about RankTec's data model

**[V declarations]** Web designer = components (widgets, 500+) + backgrounds (背景素材) → free arrangement → **one-click sync to cluster AND CID** → "Works for Head Unit & Cluster", HU canvas specified as **800×480**; 6 theme slots (RTI-000054), 6 animation groups (RTI-000037), 13 layout sets (RTI-000030).

**Implications [I]:**
1. **They run a data-driven renderer, not stock MIDDraw.** Stock MIDDraw cannot consume arbitrary widget compositions (§2.2 [V]). A designer that emits "components + backgrounds" bundles implies a renderer that loads and draws bundles — i.e. RankTec ships/patches a QNX-side renderer with an **external asset format** (their own, likely PNG/texture atlas + layout descriptor; format [GAP]).
2. **The cluster background is an asset, not code** (RTI-000045 text: backgrounds are selectable 素材 synced to the cluster). In stock terms the closest precedent is the image-feed path (`navi_imagepath`, `map_mode`) [V precedent, I extrapolation].
3. **Multi-slot content store on the HU:** 6 themes / 6 animation groups / 13 layout sets imply numbered asset slots + a selector (card UI per RTI-000030) — the stock `%d-%d.png` frame template (§3.3 [V]) is exactly a slot-frame naming pattern, suggesting stock firmware has *some* multi-set notion RankTec extends.
4. **Sync channel:** web → cloud → Key → HU (guide.html: Key needed «to sync custom gauges, themes, and boot animations»; packages download to the Key over hotspot, `ranktec.md` [V]). The payload format that lands on the HU is the thing our Plan A sniff should capture — for cluster apps it would reveal their bundle format directly.
5. **Adaptation flow:** their «factory binaries upload — system binaries/configs only» (privacy policy + guide, `ranktec.md` [V]) is consistent with per-firmware-version adaptation of the stock meter stack (MIDDraw/MeterCore/OpeningAnimation assets) — i.e. they patch what we would patch via Route FW, automated per device.

**For us, a faithful replica requires:** (a) a renderer that accepts external bundles (patch MIDDraw or replace it), (b) a bundle format we define (layout descriptor + texture atlas + animation frames), (c) asset delivery (update pkg today; runtime channel later), (d) optional web tooling. The stock firmware gives us (c) already (`build_pkg_v2.py`); (a)/(b) are the deep work; (d) is optional polish.

---

## 5. Consolidated gaps & prioritized next steps

**Gaps (offline-resolvable):**
1. MIDDraw interior: RM texture bank backing (embedded vs file), layout/texture table, background handling, `map_mode` render content. (48 MB, unRE'd — repo doc §23.5 already lists it.)
2. `OpeningAnimation_Meter` set-selection logic + pkm-vs-png decode paths + panel crop geometry.
3. `MeterService` SocketTask: port/protocol for `navi Image path` / `ImagePathData`.
4. `devc-metermid` physical layer: which UART/baud, frame format, GMSL usage for cluster vs camera.
5. CP1.5 vs GR86 `MIDDraw` differential (53.6 MB vs 48.3 MB) — dormant layouts/icons?
6. Who launches MIDDraw (PSM manifest / startup script in OS image) and with which args.
7. `devc-i2cmid` role.

**Gaps (need live/bench):**
8. `/pps/` runtime contents on the HU; metermid frame capture; MeterAppSvc client test from Linux (`volumedisplay` pattern); map-disp present/valid values on our unit; boot-time `OpeningAnimation_Meter` behavior; cluster panel resolution/photos.
9. RankTec's install/sync channel payloads (Plan A sniff — would settle their asset model + QNX-side persistence mechanism).

**Prioritized next steps (cheap → expensive):**
1. **CP1.5↔GR86 MIDDraw/MeterCore/metermid differential strings** (offline, hours) — may reveal layout tables and Subaru extras.
2. **RE `OpeningAnimation_Meter`** (119 KB, offline) — boot-animation replication is the cheapest RankTec feature to copy (asset-only, update-pkg delivery).
3. **Bench MeterAppSvc client** (Linux side, `volumedisplay` template): layout/map/XMode state writes + DLT observation — validates the CLEAN path for §3.2/§3.4.
4. **Live `/pps/` listing + metermid frame sniff** on the bench rig (dump rig PASS) — settles PPS object model + UART frames.
5. **RE `RMreference_get_texture_by_number`** backing store — decides asset-swap vs code-patch for §3.1/§3.5/§3.6.
6. **Plan A sniff** (Key + MITM + post-install DLT export) — RankTec's bundle format + persistence mechanism.

---

## 6. Source index

| Source | Used for |
|---|---|
| `fw-intake/early.ifs`, `basefs.ifs` (GR86 v11, 2022-08-28 build) | MIDDraw/MeterCore/devc-metermid/MeterService/OpeningAnimation_Meter/libMeterAppSvc/libpps_object extraction + strings/symbols |
| `fw-intake/gr86_v11_qnx_rfs.img` (QNX OS image) | GMSLDESER vs GMSLSERLIB, startup script (`ln -Psf /usr/local/base`, `TG1CMM130-680`), `bin/MIDDraw` file-table entry |
| `fw-intake/manual/` (BRZ 23MY service manual text) | Combination meter i97 context (wiring/instrumentation) |
| `cp15-corpus/ifs-early`, `ifs-basefs`, `basefs_ls.txt` | CP1.5 metermid/MIDDraw comparison, `Opening/HighMiddle` grade dir |
| `/mnt/g86v14`, `/mnt/v14`, `/mnt/cp15lin` (Linux rootfs) | `libMeterAppSvcsvcontainer.so` presence, `volumedisplay`, `spimid` (ruled out: audio SPI, not meter) |
| `fw-intake/pi-backup/drec_12dic_noche/CP1CCU_DREC/20261212215130/` | DLT: `DN_MET_APP` (4 appids), `DN_AMNG_2AMN` (OpeningAnimationController), MIDD4 records |
| `ranktec-re/page_store_development.html`, `page_dev_2.html`, `page_dev_3.html` | RTI-000030/000034/000036/000037/000044/000045/000049/000051/000052/000054 texts |
| `ranktec-re/root_.html` (landing), `guide.html` | "left TFT", 800×480, 500+ widgets, 6 groups/slots, Key sync quote |
| vendor notes (not versioned): ranktec.md | vendor statements (dedicated cable, Linux-based HU, adaptation upload, app versions) |
| repo `docs/architecture/2026-12-16-hu-architecture-map.md` §6, `docs/personalization/2026-12-16-hu-customization-aa-cluster-wallpapers.md` §2–3, `docs/can/2026-12-16-vehicle-data-app-feasibility.md` §4–5, commits `babadd6`/`3797c7e`/`7e30e9b` | prior verified meter findings (cited, not re-derived) |
| Toyota MY22 GR86 eBrochure / UK press kit / 2023 QRG / MotorTrend / CarConnection / DigitalTrends (web) | 7-inch digital TFT cluster, Normal/Sport/Track, needle-less tach, MID-left-of-dial, nav-linked MID display |

*Extraction scratch (not part of the repo): `analysis-scratch/cluster-extract/` (IFS-extracted binaries + SLM configs), `analysis-scratch/dlt-meter/` (DLT scan scripts output).*
