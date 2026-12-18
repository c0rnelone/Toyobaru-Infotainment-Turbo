# Cluster drawing surfaces — complete field vocabulary and per-content paths

**Date:** 2026-12-18 · **Convention:** [V] verified · [I] inference · [GAP] no evidence yet.
Companion to [nav-guidance-to-cluster](2026-12-18-nav-guidance-to-cluster.md) (chains + exploitation routes). This note covers **everything the cluster can draw** per the owner's request: nav/map, oil & water temperature, tire pressure, now-playing song — plus the full field vocabulary, the writer chain, and the door-app surface for each content class.

**Method (RE round 3):** MIDDraw field-table dump + descriptor table (carved binary, early.ifs); `MeterCore` carve (early.ifs, 189,736 B) field + message tables; stock `ServiceContainer.ane` AS3 export (FFDec 26.6.0, 5,075 classes); `libexfmlib` carve (QNX); Linux rootfs strings (`androidauto_ps`, `carplay_ps`).

## 1. The cluster field vocabulary [V]

MIDDraw maps ~200 PPS field names to 256-byte state buffers via a 40-byte-entry table (`{name_ptr, flag, ?, ?, state_buf}` @ vaddr ≈ 0x2dfaa40; buffers in .bss with 0x100 stride). `MeterCore`'s encode table carries the same vocabulary (598 field-like strings). Categories (representative fields, exact names as in binary):

- **Nav / map (31):** `navi_condition`, `navi_guide_state`, `navi_guide_icon/type`, `navi_road_shield_icon`, `navi_road_name`, `navi_guide_point_name`, `navi_exit_num`, `navi_distance`, `navi_dist_unit`, `navi_update_flag`, `navi_imagepath`, `navi_vehicle_positon_valid` *(sic)*, `navi_vehicle_direction`, `navi_direction_icon/text`, `aa_navi_guide_status`, `cp_navi_guide_status`, `aa/cp_navi_guide_update_flag`, `aa/cp_navi_guide_next_turn_info_icon_flag`, `aa/cp_navi_guide_next_turn_distance(_unit)`, `aa/cp_navi_guide_next_turn_road_name`, `aa/cp_navi_connection_state`.
- **Temperatures / oil:** `tempseg_val` (gauge segments), `temp_icon`, `otemp_disp_sts` (outside temp), `tt_oiltemp_sts`, `tt_oillv_sts` (oil level), `tt_oilprss_sts` (oil pressure), `tt_ice_sts` (coolant/ice warning), `tt_rdifftmp_sts` (rear diff temp), `fuelseg_val` (fuel segments).
- **Tire pressure (TPMS, 11+):** `tpms_fl_va`, `tpms_fr_va`, `tpms_rl_va`, `tpms_rr_va` (per-wheel values), `tpms_state`, `tpms_unit`, `tpms_val_color`, `tpms_front_tire_color`, `tpms_rear_tire_color`, `tpms_sup`, `tpmsdisp_sup`, `rdiff_temp_sup`, `tt_tpms_sts` (warning).
- **Audio metadata (40):** per source — `tracktitleandroidauto`/`artistnameandroidauto`, `tracktitlecarplay`/`artistnamecarplay`, `tracktitlestarlink`/`artistnamestarlink`, `tracktitleipod`/`artistnameipod`, `tracktitlebta`/`artistnamebta`, `tracknamecdda`/`artistnamecdda`, `artistnamecdr`/`filenamecdr`, `tracknameusbaudio`/`filenameusbaudio`, `songnameradio`/`stationnameradio`/`am|fm*`, `songnamesxm`/`channelnamesxm`/`sxm*`, `carlife_songname`/`carlife_artistname`, `welink_songname`/`welink_artistname`; + `*valid` flags per source, `audiosource`, connect/play states (`*connectstate`, `*playstate`, `usbplaymode`, `btastreamingstate`…), `volume_icon/value/mute`.
- **Telltales (49 `tt_*`):** lights (lobeam/hba/beam/poslamp/ffog/rfog/turn_l/r), engine (chkeng/chg/ice/oiltemp/oillv/oilprss/dbelt), safety (bsdfail/bsdoff/fctb/srh/rab/ped_airbag/trac/vdc/v2v/avh/hdc/abs…), DMS (dmsact/dmsfail/dmshalt/dmsoff/dmsrcg/elkoff), doors (door/hood), tpms, washer, locator, gpf, re_alkboff, revredzone, clrsonar, spd, srf, autolv, iss, laneoff, lfw, pcr…
- **EyeSight / ADAS (95 `eye_*`):** lane lines/colors, sonar/radar (rader_fl/fr/rl/rr), target car, distances, ACC/cruise lamps, traffic sign recognition (tsr),ALK, RAEB, pre-crash, my-way, road shape, attention tollgate…
- **Speed / odo / trip / fuel:** `odo_val`, `trip_val`, `trip_disp_type_select_ab`, `odo_fail`, `odo_lock`, `dmspd_val`, `amspd_val`, `avsp_tripa/b_val`, `aven_tripa/b_val`, `ignondist_val`, `ignontm_hour/min_val`, `rng_val` (range), `instcnsp_val` (instant consumption), `iss_*` (start-time/save-fuel trip A/B), `si_mode`/`si_icon_state`, `gsi_up/down/sup` (gear shift indicator), `speed_limit`, `speed_limit_icon_type`, `inattention_distance(unit)`.
- **Config / support flags:** `dest`, `dest_vehicle`, `hdl_sup`, `epb_sup`, `adas_sup`, `tsr_sup`, `tja_sup`, `sidrive_sup`, `xmode_sup`, `eyesight_sup`, `mission_type` — these mirror the vehicle trim parameters (`STR_Param_Meter`: tpms, eyesight, iss, xmode, sidrive, dms, gsi, dab, smx, amp, camsys_info, sport_content, smt_rearview, …).
- **Screen / mode:** `screen_status`, `powermode_type`, `met_ign`, `interrupt_id`, `display_num`, `info_type`, `simple_mode`, **`map_mode`**, `midnew`, `transparency_type`, `base_type`, `vr_change_icon`, `phonestatus`, `tel*`/`carplaytel*` (phone fields), `dms_*` (driver monitoring), `sec_arm`, `sft_disp`, DRUF popup fields.
- **Units / misc:** `cstm_metunit`, `cstm_lang`, `datetime_format/hour/minute`, `eco_gauge_area`, `volume_*`.

## 2. The writer chain [V]

```
Linux side                          QNX side (cluster)
─────────                           ─────────────────
androidauto_ps ─┐                   MIDDraw  (early usr/bin, 48.3 MB)
carplay_ps     ├─ service bus ───►  MeterService (basefs; 30 svcontainer libs;
naviservice    │                    /tmp/naviImage%d.png; SocketTask ImagePathData)
vehicle stack  │                         │  Meter control service msg
(CAN→params)  ─┘                         ▼
weston/HMI (ANE apps) ──► MeterCore (early usr/bin, 189 KB)  ◄── exfm shm bridge (libexfmlib)
                                          │  pps_encoder_* → /pps/ppsH  (field vocabulary §1)
                                          │  107 SEND_* → MeterCom (devc-metermid)
                                          │  SOCKET_SEND_NAVI_IMAGE_UPDATE
                                          ▼
                                       MIDDraw: field table (~200 names → 256 B state buffers)
                                       + RM texture scenes (TBT1/TOP/IND/…) → cluster display
```

- **`MeterCore` is the universal PPS/MeterCom encoder**: its table carries every category of §1 (navi 31, tt_* 49, eye_* 95, tpms 11, temp/oil 6, audio-meta 40, vehicle/routine 368+) and the 107 `SEND_*` message names (guidance, display control `SEND_MET_MAP_DISP_STATE`/`SEND_MET_LAYOUT_STATE`/`SEND_TBT_INTERRUPT_DISP_CHANGE`/…, audio meta per source, DRUF, telephone). `map_mode`/`simple_mode` are **not** in MeterCore — written by another agent [GAP; candidates: LayoutControl / ModeMediator services — ANE packages `mediator`, `viewmanager` exist].
- **`MeterService` is the QNX service-bus hub** (links 30 svcontainer libs: AndroidAuto, CarPlay, StarLink, NaviServices, MeterAppSvc, DrufRefre, LayoutControl, ModeMediator, VehicleCustomization, VolumeDisps, …). It logs `Android/CarPlay_naviNextTurnInfo[InfoNo(%d)]` + `IsValid`, gets `NaviRep_getNextGuideInfo[GuidIcon(%d)]`-style icon **indices**, writes `/tmp/naviImage%d.png` (QNX side) and pushes `SocketTask ImagePathData → MeterCore`.
- **Service-bus messages are JSON-encoded** [V]: the QNX svcontainer libs carry `encode_*_t(json_t*)` / `decode_*_t` symbol families (e.g. `NaviGetNextGuidanceInfoOps.encode_NaviNextTurnInformation_t`, `LayerConfigurationProperty.encode_LayerConfiguration`) — the bus payload format is inspectable at runtime.
- **Layout/mode plumbing** [V]: `layoutcontrolservice` lives in the **viewmanager** namespace (`nativesc::viewmanager::LayoutControlServiceService._LayerConfiguration`; `LayerConfigurationProperty` with `encode_LayerInformation/LayerConfiguration`, Set/Getconfiguration). `MeterService` subscribes to `_LayerConfiguration` (layoutcontrolservice) and `_ActiveModes` (modemediatorservice) and logs **«MapLayoutState cheange[%d]»** *(sic)*, «Map Layout Opration Valid Send Error», «Met Layout State Func Send Error» — it is the glue between HU layer/mode state and cluster layout messages.
- **Linux-side icon files:** `androidauto_ps` builds `/tmp/naviImage%d.png` from the AA next-turn callback (`navigationNextTurnCallback filename:%s`, unlinks stale files) — for the **HU** display; AA cluster arrows come from `InfoIconFlg` → `aa_navi_guide_next_turn_info_icon_flag` → embedded TBT textures. `carplay_ps`: TBT icons are indices (`icon=%d, ext_info=%d`); its `filePath=%s` strings belong to **cover art** (`/tmp/carplay/coverart`, `NotifyCoverArtInfo`). The CP struct `NaviNextTurnInformation_t.filePath` exists but its TBT wiring is [GAP].
- **Linux↔QNX bridge today:** `libexfmlib` (QNX) = shm/ioc bridge with HCUPF read/write locks — current payloads: reboot causes, power state, runtime (`EXFMLibShm_read_pwrstate`, `write_rptime`, `EXFM_registLinuxOnlyReboot`). **No file/image transfer observed**; `/tmp` visibility Linux↔QNX = [GAP]. The sanctioned bridge for app→cluster is the service bus (ANE → svcontainer → MeterService/MeterCore).

## 3. Per-content paths (owner's list)

### 3.1 Nav guidance arrows (AA/CP) — works today [V]
AA: phone → `androidauto_ps` (`EvtNavigationNextTurnCallback`, `NotifyNavigationNextTurnInformation`, `NextTurnDistance_t`{distance, unit}) → bus → `MeterService` → `MeterCore` → PPS `aa_navi_guide_*` + `SEND_AA_NAVIGATION_*` → MIDDraw TBT/IND scenes (embedded textures via icon flag). CP: same with `cp_navi_guide_*` + `SEND_CP_NAVIGATION_INFO_UPDATA` + `g_cp_tbt_meter_disp_on` («TBT Meter Disp ON»). Owner-confirmed on his unit.

### 3.2 Full map on cluster (owner primary goal)
- **Controllable today via door app (sanctioned ANE):** `SetMetLayoutStateOps(LAYOUT_STATE_MAP)` (cluster has a MAP layout: TWO_EYES/MAP/ADVANCED), `SetMetMapDispStateOps(NORTH_UP|HEADING_UP2D|HEADING_UP3D)`, `DispMetMapFpsState`/`SetTBTInterruptDisplayChangeInformationOps`; read side: `navi_vehicle_direction`, `navi_direction_icon/text` fields exist.
- **Pixels:** the only image setter found is QNX-internal (`MeterService` `/tmp/naviImage%d.png` → `SocketTask ImagePathData` → `MeterCore` → `navi_imagepath` PPS + `SOCKET_SEND_NAVI_IMAGE_UPDATE` → MIDDraw resizes any decodable image into a slot; slot-candidate analysis refined by the round-6 ceiling correction below). Stock uses it for maneuver icons. Round-4 clarification [V]: the CP `filePath` strings belong to **cover art** (`NotifyCoverArtInfoProperty.Set/GetfilePath`, `/tmp/carplay/coverart`); CP TBT icons are **indices** (`icon=%d, ext_info=%d`); the AS3 `NaviNextTurnInformation_t.filePath` field has no service-side setter evidence → likely legacy/unused for TBT [GAP narrowed]. Routes: (a) piggyback the icon-file flow — blocked on Linux↔QNX file visibility (no shared mount found; exfm shm carries power-state only) [GAP]; (b) QNX-side helper (defect class; FW/pkg route); (c) MIDDraw texture-bank patch (static; not viable for live map); (d) HU-side capture (weston present, `libaauto-gstreamer` in rootfs; note `libCapturingServicesvcontainer.so` exists on Linux but has **no ANE package** — internal use) + delivery = same problem as (a).
- **Verdict:** layout/orientation/fps = door app, today. Live map pixels need the image-channel setter — see §5 RE plan.

**Round-5 mechanism trace [V 2026-12-18]** (MIDDraw targeted disassembly, r2):
- The navi-image handler is a **single function @ 0x164809** `(context, texid, path_buf)`: RM scene-reference fetch → texid range check → `RMreference_get_texture_by_number(texid)` → `RMtexture_get_bitmap` → slot **w/h from the embedded bitmap** → calls the loader.
- **Loader @ 0x167b28** `(path, result, w, h)`: frees stale pixels → `access(path, F_OK)` (≠0 → -1) → `img_lib_attach` → `img_load_file` (probe) → struct {w, h, ptr 0x1001520, flags |= 2|4|8} → `img_load_resize_file` (decode + resize **to the slot dimensions**, forced format) → result `{pixels, w*h*4, w@+0xc, h@+0x10}` → `img_lib_detach`.
- **Four call sites** with texid constants **{2, 3, 1, 3}** @ 0x15750b / 0x15ef76 / 0x15f394 / 0x15f68f — three distinct caller functions (scene contexts), each with its own .bss path buffer (0x300f080, 0x300fc60 ×2, 0x300fd60); the texid-1 caller additionally reads the result w/h (+0xc/+0x10) and feeds 0x15ed6a. An adjacent renderer holds **three `glTexSubImage2D`** uploads (0x167a42/0x167aac/0x167b1a).
- Scene↔texid↔dimension identification remained open [I] after round 5 (scene-order hypothesis → 512×1024 candidate) — **superseded by the round-6 trace below**.

**Round-6 trace [V 2026-12-18]** (MIDDraw targeted r2 + whole-file data-table scans):
- **texid is 0-based and per-scene**: the handler's range check is `count-1 >= texid` (`sub eax,1; cmp; jge`), count via 0x16b622, then `RMreference_get_texture_by_number` (0x16b74c) — valid texid = 0..N-1 of the caller's scene reference. Error strings confirmed: "RMreference_get_texture_by_number NULL: texid=%d" @0x241498, "RMtexture_get_bitmap NULL: texid=%d" @0x2414d0.
- **Handler arguments resolved**: `(rm_ctx, texid, path)`; the path is read from the scene state object at **ctx+0x4c0** (navi-image path string); change detection = `strcmp` against a per-call-site .bss cache buffer, `strcpy` on change. All four blocks share this pattern.
- **Three update functions + one dispatcher**:
  - **F1 @ 0x1570bc** (texid 2, cache 0x300f080): registered callback in the master table (config param **0x12 = 18**); updates record ids **25/26** — or **28/27** when `ctx+0x2c == 1` — with the string at `ctx+0x1c0`; gated by `ctx+0xbc == 1`.
  - **A @ 0x15eddf**: texid-3 block (cache 0x300fc60) + texid-1 block (cache 0x300fd60) + **aspect adaptation**: the texid-1 result w/h (+0xc/+0x10) → 0x15ed6a → global int @0x2ffa22c → float into record id 8 field +8.
  - **C @ 0x15f4f4** (texid 3, cache 0x300fc60 shared with A, variant argument 0/1).
  - **Dispatcher @ ~0x15f958**: `C(variant 0)` when `ctx+0x5c0 == 1 && ctx+0x9e0 != 6`; `C(variant 1)` when `ctx+0x5c4 == 1 && ctx+0x9e4 != 0`; else `A` (default path).
- **Master PPS field-registration table @ file 0x138440** [V]: 300+ 24-byte records `{payload, RW state block, 8}` where payload = field-name string | .bss state buffer | config blob | callback. Field→buffer pairs include `map_mode`→0x39e0d64, `simple_mode`→0x39e0d68, `navi_imagepath`→0x39e1200, `aa/cp_navi_guide_*`, `tt_oiltemp_sts`→0x39e1870, `tpms_state`→0x39e17e0, `tempseg_val`, `fuelseg_val`, `tracktitle*`… — **MIDDraw is the consumer** of the ~200 PPS fields; writers stay on the PPS side (§3.6). Block 0x2ffa240 couples `simple_mode`+`map_mode` (mode state). Table head registers three callbacks (0x157c55 param 30, 0x157dc7 param 71, F1 param 18).
- **Scene-name table @ 0x11b1fd0** [V]: 13 NUL-terminated names in engine order (AUDIO BASIC DMS EYESIGHT IND INFORM OPENING SET TBT1 TOP WARNING DIAG OPENING1); pointer array @ vaddr 0x2fddf40 (13 entries + NUL); registration table @ file 0x1132c0 (24-byte `{name, &slot, 8}` ×13).
- **Descriptor table = cumulative scene order** [strong I]: entries 25/26 = DIAG (empty) / OPENING1 (255×255, fmt 0xff, no pixels) — exactly the two scenes the RM-bank note documents as lacking bitmaps. Per-scene slots: DMS[4-6] 512×512/272×480/1024×2048 · INFORM[10-13] 256×512/31×226/44×44/2048×2048 · TBT1[16-19] 1024×2048/512×64/1024×1024/256×256 · TOP[20-21] 512×1024/512×128 · WARNING[22-24] 512×512/67×67/256×256.
- **Map ceiling corrected** [I]: the 512×1024 (TOP) candidate is **ruled out** for the texid-3 blocks — TOP holds only 2 textures and 0-based texid 3 fails the range check. texid 3 (A/C) requires ≥4 textures → scene ∈ **{TBT1, INFORM}**. Remaining candidates: TBT1 local-2 = **1024×1024** (F1's config param 18 = global descriptor [18] — self-consistent if F1's scene is TBT1), or INFORM local-3 = 2048×2048 (flagged gauge art in the RM-bank note — unlikely navi target). `RMworld_get_reference` receives only runtime ids (no constants in .text) → scene↔function binding is not statically resolvable; bench/runtime confirmation needed.

### 3.3 Oil & water temperature [V fields + ANE surface]
- Display: `tempseg_val` + `temp_icon` (gauge), telltales `tt_oiltemp_sts`/`tt_oillv_sts`/`tt_oilprss_sts`/`tt_ice_sts`, `otemp_disp_sts` (outside).
- **Door-app surface (vehicle_customization ANE):** `DspInfo_VsmFavorite_OilTempProperty` {display, connect, failure, confirm, **temp_unit**, **range**}, `DspInfo_VsmFavorite_WaterTempProperty` {display, connect, failure, confirm, **water_status**, **range**}, `EN_TempUnit` {C, F} — read/set the VSM-favorite temp display config. Live values ride CAN → vehicle stack → `MeterCore` PPS.
- Related: `maintenance` package (MaintenanceReminderProperty, MaintDate/Dist/Kind) for service reminders.

### 3.4 Tire pressure (TPMS) [V fields + ANE surface]
- Display: `tpms_fl/fr/rl/rr_va` (per-wheel), `tpms_state`, `tpms_unit`, `tpms_val_color`, `tpms_front/rear_tire_color`, `tt_tpms_sts`; support flags `tpms_sup`/`tpmsdisp_sup`.
- **Door-app surface (vehicle_customization ANE):** `DspInfo_TpmsProperty` {display, connect, failure}, `DspInfo_TpmsCstmProperty`, `Set_TpmsOps.call(setinfo)` + `EN_SetTpms` {PSI, KPA} (unit), `Set_TpmsCstmOps` + `EN_TpmsCstmMode` {2MODE, 3MODE}, `EN_ColorTire` {NONE, GREEN, BLUE, YELLOW, YELLOW_FLASH}, `EN_DspTpms` {PSI, KPA} — a door app can set TPMS unit/mode/tire colors and read display state. Per-wheel live values: ANE read surface not found [GAP — check diagnamespace/diagcoreservice].

### 3.5 Now-playing song [V fields + chain]
- Display: `tracktitle*`/`artistname*` per source + `*valid` flags + `audiosource` + play/connect states.
- Chain: source service (AA/CP/StarLink/iPod/BT/USB/CD/radio/SXM/CarLife/WeLink) → bus → `MeterService` → `MeterCore` → `SEND_*_AUDIO_META_INFO/STATE` + `SEND_DECK/IPOD/BTAUDIO/USB*` track messages + PPS `tracktitle*` → MIDDraw.
- **Door-app surface:** `androidautoservice/MediaPlaybackMetadataProperty` [V] (AA media metadata readable); CP media classes not found in the carplay package [GAP]; `audioapp` package = sound settings (modes/EQ/Gracenote), `volumemanager`/`voldisp` = volume display.

### 3.6 Layout & mode control (HU-side mediator) [V]
- **modemediator = HU UI mode arbitration** (not the cluster): `ActiveModes` {`modeID`, `modeKind`, `seatKind`, `areaID`}; `ModeIDType` {CAMERA, SERVICEDIAG, FACTORDIAG, NOTIFICATION, AIRCON, AUDIO_OFF/RADIO/TV/DISC, …}; `ModeKindType` {VIEW, SOUND}; `AreaIDType` {CAMERA, DIAG_CAM, DIAG_BASE, POPUP, ENSHUTSU, SCREEN_OFF, NOTIFICATION, HOME_LANDSCAPE, HOME_GLOBAL_LAUNCHER, …}. **Door-app surface:** `NotifyModeProperty`, `ConfirmModeOps`, `RequestModeOps`, `RequestLastModeOps`, `NotifyInterruptStateProperty`, `ConfirmInterruptStateOps` — read/confirm HU modes.
- `MeterCore` forwards `SEND_MODEMEDIATOR_MODE` + processes `ActiveModesList InterruptMode ModeID[0x%x]` / `currentSoundMode` / «AudioSource Mode change %d -> %d» — cross-domain interrupt coordination.
- **Cluster `map_mode`/`simple_mode` writer: still unattributed** [GAP narrowed] — not in `MeterCore` (only `powermode_type`), not modemediator (HU-side); candidates: `MeterService` («MapLayoutState cheange[%d]» + `_LayerConfiguration` subscription) or viewmanager's LayoutControl; the literal PPS names appear in no carved QNX binary → runtime-constructed or an un-carved agent. Round-6 [V]: the MIDDraw side is settled — both fields are registered in MIDDraw's master PPS table (name→.bss buffers 0x39e0d64/0x39e0d68; mode block 0x2ffa240 couples them), i.e. MIDDraw consumes them as PPS inputs; the writer remains PPS-side. Dynamic analysis (bench) would settle it.

### 3.7 Bonus surfaces found [V]
- **vehicleinformation ANE (live vehicle reads):** `VehicleSpeedProperty`, `RevProperty` (rpm), `OdometerProperty`, `ShiftPosProperty`, `SteeringAngleProperty`, `IgProperty`/`IgCanProperty`, `AccProperty`, `BrakeHoldProperty`, `LowFuelWarningProperty`, `PkbProperty`, `HandlePositionProperty`, `DrivingStatusProperty`, `NightModeProperty`/`BrightProperty`/`ForcedDayModeProperty` — a door app can read speed/rpm/odo/gear/steering.
- **vehicle_parameter ANE:** `Param_Current_MeterProperty` (STR_Param_Meter — trim/feature flags incl. tpms/eyesight/iss/xmode/sport_content…), `SetMetAddParamOps` (STR_Param_metadd_sp: ad_drv, sidrive_sw, sport_content, smt_rear_view, sidrive_re7 + statuses), `GetParamCurrentIndataOps`, `SetLineParamOps`, `StartParamInitOps`, `Param_CanProperty`/`Param_Current_CanProperty`, `Stc_StateProperty`.
- **metersvc ANE (display control):** as per companion note §1.4 + `TBTInterruptDisplayChangeFunctionPresentProperty`, `Set_TbtScrnIntrptOps`/`DspInfo_TbtScrnIntrptProperty` (vehicle_customization).

## 4. Door-app exploitation summary (what we can build today, sanctioned)

| Content | Door app can… | Surface |
|---|---|---|
| Cluster layout | switch to MAP layout, TWO_EYES, ADVANCED | `SetMetLayoutStateOps` |
| Map orientation | NORTH_UP / HEADING_UP2D / 3D | `SetMetMapDispStateOps` |
| TBT interrupt pane | trigger/read TBT screen interrupt | `SetTBTInterruptDisplayChangeInformationOps`, `Set_TbtScrnIntrptOps` |
| Status/ECO areas | set area content (temp/time, range/compass, ECO gauge) | `SetStatusAreaDisplayInformationOps`, `SetECOgaugeAreaDisplayInformationOps` |
| Units | km/h vs mph, °C vs °F, TPMS PSI/KPA | `SetCstmUnitInfoOps`, `EN_TempUnit`, `Set_TpmsOps` |
| TPMS | display mode 2/3-wheel, tire colors | `Set_TpmsCstmOps`, `EN_ColorTire`, `EN_TpmsCstmMode` |
| Temp display config | oil/water temp favorite display (unit, range, status) | `DspInfo_VsmFavorite_OilTemp/WaterTempProperty` |
| Switches | ISS/VDC/XMODE info | `SetIssSWInfoOps`, `SetVdcSWInfoOps`, `SetXModeSWInfoOps` |
| Nav reads | AA/CP next-turn info, distance, state (mirror HU-side) | `NavigationNextTurnInformationProperty`, `NextTurnInformation_t`, CP `filePath` field |
| Vehicle reads | speed, rpm, odo, gear, steering angle, IG, low fuel | vehicleinformation package |
| Audio meta reads | AA media metadata | `MediaPlaybackMetadataProperty` |
| **Map pixels** | **not yet** — image setter is QNX-internal | §3.2 routes |

## 5. GAP / next RE

1. **Linux↔QNX file/image visibility** — no shared mount found in boot scripts; exfm shm payloads = power-state/ignition only. Decides route 3.2(a); needs dynamic check on bench.
2. ~~CP `filePath` TBT wiring~~ — **resolved round 4**: filePath = cover art (`NotifyCoverArtInfoProperty`); CP TBT icons are indices; AS3 struct field likely legacy [GAP narrowed].
3. **Scene↔slot mapping** — mechanism [V] + round-6 narrowing: texid 0-based per scene; three update functions (F1 texid 2, registered callback param 18; A texid 3+1 with aspect adaptation; C texid 3 variants) + dispatcher conditions (`ctx+0x5c0/0x9e0`, `ctx+0x5c4/0x9e4`); descriptor table = cumulative scene order [strong I]; TOP ruled out for texid-3 → scene ∈ {TBT1, INFORM}; ceiling candidate 1024×1024 (TBT1 local-2, param-18 hint). The rm_ctx→scene binding is runtime-only (`RMworld_get_reference` gets no constant ids) → bench/runtime confirmation is the only remaining path.
4. **`map_mode`/`simple_mode` writer** — narrowed (not MeterCore, not modemediator): candidates MeterService/viewmanager LayerConfiguration; literal names in no carved binary → dynamic analysis needed. Round-6 [V]: MIDDraw consumption proven (master PPS registration table, §3.2); the writer stays PPS-side.
5. ~~Per-wheel TPMS / temp live-value ANE surface~~ — **confirmed absent** (round 4): vehicleinformation = 23 classes (speed/rpm/odo/gear/steering/IG — no TPMS/temp); climate = HVAC; diagnamespace `STR_Param_Indata` = identification/manufacturing data {pid, mac_addr, bd_addr, serial_no, part_no, ship_date, …}; `STR_Param_Disp` = {can_param, meter_param, indata_param}. Live TPMS/temp values ride PPS/MeterCom internals only.
6. **Bench:** `LAYOUT_STATE_MAP` effect on the owner's cluster trim; `Set_TpmsOps`/`EN_ColorTire` effect; gate property numeric read; JSON bus payload inspection (runtime) for `_NaviNextTurnInformation_t`/`_LayerConfiguration` field sets.

## Evidence log
- 2026-12-18 RE round 3: MIDDraw field table + descriptor table parsed (carved binary); `MeterCore` carved + 598-field/107-message tables dumped; ANE AS3 export (5,075 classes) — vehicle_customization TPMS/temp structs, vehicle_parameter STR_Param_*, vehicleinformation live-vehicle properties, androidauto MediaPlaybackMetadataProperty; `libexfmlib` carve (shm bridge payloads); `androidauto_ps` `/tmp/naviImage%d` + unlink flow; `carplay_ps` icon-index + coverart paths. Owner request: document every drawing path (map, oil/water temp, tire pressure, song).
- 2026-12-18 RE round 4: QNX svcontainer carves (CarPlay/LayoutControl/ModeMediator) — JSON bus encoding, cover-art filePath, viewmanager LayerConfiguration, modemediator ActiveModes; MeterService layout/mode subscriptions («MapLayoutState cheange[%d]»); ANE mediator enums (ModeIDType/ModeKindType/AreaIDType); STR_Param_Indata = identification data; vehicleinformation/climate/diagnamespace confirmed without TPMS/temp live values; `libCapturingServicesvcontainer` present on Linux without ANE package.
- 2026-12-18 RE round 5: MIDDraw targeted disassembly (r2, no full analysis) — navi-image handler @ 0x164809 + loader @ 0x167b28 fully traced (access→attach→probe→resize-to-slot→{pixels,w*h*4,w,h}); texid constants {1,2,3} at 4 call sites; 3 .bss path buffers; adjacent renderer with 3 glTexSubImage2D.
- 2026-12-18 RE round 6: MIDDraw targeted r2 + whole-file data scans — texid proven 0-based per scene (range check + 0x16b74c); handler args + ctx+0x4c0 path source + strcmp-cache change detection; three update functions (F1 @ 0x1570bc registered param 18, A @ 0x15eddf, C @ 0x15f4f4) + dispatcher conditions; master PPS field-registration table @ 0x138440 (300+ records, name→.bss buffers, map_mode/simple_mode/navi_imagepath/tt_oiltemp/tpms_state confirmed); scene-name table @ 0x11b1fd0 + pointer array @ 0x2fddf40; descriptor table = cumulative scene order [strong I] (DIAG/OPENING1 bitmap-less last); map ceiling corrected (TOP ruled out; scene ∈ {TBT1, INFORM}; 1024×1024 candidate via param-18 hint).