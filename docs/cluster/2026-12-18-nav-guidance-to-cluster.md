# Nav guidance to cluster (MID) — stock pipeline and exploitation routes

**Date:** 2026-12-18 · **Convention:** [V] verified · [I] inference · [GAP] no evidence yet.

**Owner observation [V]:** Android Auto turn arrows appeared on the EU reference unit. Full-map presentation, the map capability property, CarPlay behavior and custom-app access remain separate open questions.

Sources: strings/symbols from `androidauto_ps`, `carplay_ps`, `MeterService` (QNX; carved from the basefs corpus), `libMeterAppSvcsvcontainer.so`, `libHMIsvcontainer.so` (ANE native), the stock `ServiceContainer.ane` catalog (`usr/etc/hmi_contents/extdir/ServiceContainer.ane/catalog.xml`), `slm-config-uart.xml`; merged RE: PR #66 (MET vocabulary) and the MIDDraw texture-bank note §4 (`docs/personalization/2026-12-17-middraw-rm-texture-bank.md`).

## 1. The stock chains [V]

### 1.1 Android Auto
Phone (AA nav) → `androidauto_ps` (Linux): `NavigationStatusEndpoint` (registerCallbacks/start/stop), states `EN_ANDROIDAUTO_NAVIGATION_STATE_ACTIVE/INACTIVE`, `EN_ANDROIDAUTO_STATE_NAVISTART` / `STOPNAVIGATIONGUIDANCE` / `WAITNAVISTATENOTICE`, `NotifyNavigationNextTurnInformation`, `distanceMeters = %d`, `SetNavigationFocus NATIVE/PROJECTED`, `getPopupList_mid` → service-bus events `nativesc::androidautoservice::NavigationState` + `_NextTurnInformation_t` → **`MeterService` (QNX)**: boost signal/slot subscriptions with `optional_last_value` (latest-value cache), `Android_naviNextTurnInfo IsValid` checks → cluster-bound outputs: PPS fields `aa_navi_guide_*` (status, icon flag, distance/unit, road name, connection — MIDDraw note §4b) and MET ids 19/20 (`SEND_AA_NAVIGATION_STATUS`, `SEND_AA_NAVIGATION_INFO_UPDATA`) over `/dev/MeterCom` → **`MIDDraw`** renders the TBT/IND scenes (embedded textures selected via the icon-flag field) → cluster display.

### 1.2 CarPlay
`carplay_ps` (Linux): `RouteGuideState: %d`, `carplayservice_.NotifyNavigationNextTurnInformation infoNo=%d`, a **`g_cp_tbt_meter_disp_on`** flag logged as «TBT Meter Disp ON», `eConnectionState/eTelephonyState/eVoiceRecognitionState/eNavigationState`, iAP2 device naming, navi-position validation, and — side finding — `VehicleAccelerometerData - NMEA PAACD sentences` → `nativesc::carplayservice` events (`ConnectionState(…NavigationState…)`, `_NextTurnInformation_t`) → `MeterService` (same subscriptions; `CarPlay_naviNextTurnInfo IsValid`) → PPS `cp_navi_guide_*` + MET id 22 (`SEND_CP_NAVIGATION_INFO_UPDATA`) → `MIDDraw`.

### 1.3 Stock nav (reference path)
`naviservice` events consumed by `MeterService`: `CURRENT_ROAD_INFO_REPLY`, `CURRENT_VEHICLE_POSITION`, `NEXT_GUIDANCE_INFO_REPLY`, `NAVISERVICE_ROUTE_GUIDE_STATE`, `NAVISERVICE_DISTRIBUTOR_NAVIGATION_CONDITION`; plus the `navi_imagepath` file channel (MIDDraw note §4c): a PPS string field naming an image path → `access(F_OK)` → libimg decode → resize into the TBT/TOP-class texture slot (fixed w/h from the embedded bitmap) → `glTexSubImage2D`. Stock, unauthenticated.

### 1.4 The display-control API (metersvc) [V catalog + ANE strings]
`MeterService` exposes `nativesc::metersvc::MeterAppSvcService` with `_DispMetMapDispState(MET_MAP_DISP_STATE_INFO)`, `_DispMetMapFpsState(MET_MAP_FPS_STATE_INFO)`, `_DispMetMapDispChangeFunctionPresent(…)` and a `SetMetMapDispState` op. The same API is packaged for HMI apps in the stock **ServiceContainer ANE** (catalog + `libHMIsvcontainer.so`, registration string `MeterAppSvc@MeterAppSvc`):

- **Read properties:** `DispMetMapDispStateProperty`, `DispMetMapFpsStateProperty`, `DispMetMapDispChangeFunctionPresentProperty` (the gate), `DispMetLayoutStateProperty`, `DispMetLayoutChangeFunctionPresentProperty`, `TBTInterruptDisplayChangeFunctionPresentProperty`, `StatusAreaDisplayInformationProperty`, `ECOgaugeAreaDisplayInformationProperty`, `MeterEcuVersionProperty`, `DispMetBoostPeakResetFunctionPresentProperty`.
- **Write ops:** `SetMetMapDispStateOps`, `SetTBTInterruptDisplayChangeInformationOps`, `SetMetLayoutStateOps`, `SetStatusAreaDisplayInformationOps`, `SetECOgaugeAreaDisplayInformationOps`, `SetCstmUnitInfoOps`, `SetIssSWInfoOps`, `SetVdcSWInfoOps`, `SetXModeSWInfoOps`, `SetBoostPeakResetInformationOps`, `ClearVolumeDisplayInformationOps`.
- **Struct types:** `MET_MAP_DISP_STATE_INFO(_FUNC)`, `MET_MAP_FPS_STATE_INFO`, `TBT_INTERRUPT_DISP_INFO_FUNC`, `MET_LAYOUT_STATE_INFO(_FUNC)`, `STATUS_AREA_DISP_INFO(_FUNC)`, `ECO_GAUGE_AREA_DISP_INFO(_FUNC)`, `CSTM_UNIT`, `ISS_OFF_SW`, `VDC_SW`, `XMODE_SW`, `MET_BOOST_DISP_STATE_INFO_FUNC`.
- **AA/CP nav also catalogued:** `androidautoservice/{NavigationState, NavigationStatusProperty, NavigationNextTurnInformationProperty, StopNavigationGuidanceOps, StopNavigationResult, AndroidAutoScreenStatusProperty, DispState, …}`, `carplayservice/{NavigationState, NavigationNextTurnInformationProperty, NaviNextTurnInformation_t, NaviGetNextGuidanceInfoOps, …}`.

## 2. Evidence for guidance, maps and custom apps

The EU owner observed stock Android Auto turn guidance. The US firmware catalog contains CarPlay navigation and meter-service types. CarPlay turn guidance on the EU unit remains unverified. The catalog also names map-layout states. Displaying a full map needs separate runtime evidence.

## 3. Custom-app access

The inspected interfaces describe what stock components can request. No installed custom app in this study demonstrated navigation subscriptions, cluster display control or the permissions available at runtime.

## 4. GAP / next RE + bench (updated after RE round 2)

1. ~~Struct layouts~~ — **RESOLVED 2026-12-18**: ANE AS3 export (FFDec 26.6.0, 5,075 classes) → §6.
2. ~~PPS writers~~ — **RESOLVED 2026-12-18**: `usr/bin/MeterCore` (early.ifs) encodes the PPS fields + emits the `SEND_*` MeterCom messages → §5.
3. Door-app ANE loading: verify a baked `app.xml` declaring the stock `extensionID`s loads the ServiceContainer ANE and reaches `metersvc` from a door-installed SWF [I high; VM/bench].
4. Bench semantics: `SetMetLayoutStateOps(LAYOUT_STATE_MAP)` effect on the owner's cluster (does the map pane appear? what feeds it?); `SetMetMapDispStateOps` orientation; `SetTBTInterruptDisplayChangeInformation` effect; read the gate property numerically.
5. Scene↔slot mapping: which descriptor-table slot (272×480 ×3 / 512×1024 / …) the `navi_imagepath` call sites feed (texid constants near the string xref in MIDDraw) — bounds the full-map resolution.
6. MeterService icon generation: what data becomes `/tmp/naviImage%d.png` (CP `filePath` source? rendered from icon flags?); whether the CP `filePath` points at a Linux-writable location visible to QNX (Linux↔QNX shared path/shm — exfm?).
7. `map_mode` PPS field (present in MIDDraw's field table @ carved offset ~2.35 MB): who writes it, what values, which scene it switches.
8. Cluster trim/display size on the owner's unit.

## 5. The QNX-side chain, complete — `MeterCore` [V 2026-12-18 RE round 2]

`usr/bin/MeterCore` (early.ifs, 189,736 B, QNX x86-64) is the cluster content hub between the service bus and the renderer:

- **Inputs:** «Meter control service msg» — the QNX endpoints of the ANE `metersvc` ops (method-name strings: `DispMetMapDispState`, `DispMetMapFpsState`, `DispMetLayoutState`, `TBTInterruptDispInfo`, `MeterEcuVersion`, `NaviGetCurrentVehiclePosition`, `NaviGetDistanceToGuidancePoint`, `NaviGetNextGuidanceInfo`, `NaviGetCurrentRoadInfo`, `NaviGetRouteGuideState`, `transition_disp_navi_pos`). Deps: `libexfmlib` (Linux↔QNX bridge lib; `EXFM_registLinuxOnlyReboot` string), `libpps`/`libpps_object`, `libpdm`, `libprcm`, `libWelcomeController`, `libdu_opn`, `libdlt`.
- **Outputs — 107 `SEND_*` MeterCom messages** (full table in binary): guidance (`SEND_AA_NAVIGATION_STATUS`, `SEND_AA_NAVIGATION_INFO_UPDATA`, `SEND_CP_NAVIGATION_INFO_UPDATA`, `SEND_AA/CP_DISTANCE_INFO`, `SEND_NEXT_GUIDANCE_INFO_UPDATE`, `SEND_ROAD_INFO_UPDATE`, `SEND_CURRENT_VEHICLE_POSITION`, `SEND_DISTANCE_TO_GUIDANCE_POINT`, `SEND_ROUTE_GUIDANCE_INTERRUPT_MODE`, `SEND_NAVIGATION_CONDITION`, `SEND_SPEED_LIMIT`), display control (`SEND_MET_MAP_DISP_STATE`, `SEND_MET_LAYOUT_STATE`, `SEND_STATUS_AREA_SETTING`, `SEND_TBT_INTERRUPT_DISP_CHANGE`, `SEND_ECO_GAUGE_AREA`, `SEND_VDC/ISS/XMODE_SW`, `SEND_CSTM_UNIT`), audio metadata (AndroidAuto/CarPlay/StarLink/Deck/USB/iPod/BTAudio/SDARS/DAB/DTV/WeLink/CarLife), telephone, DRUF alerts.
- **PPS encoding** via `pps_encoder_*`: the full navi field table (`navi_condition`, `navi_guide_state/icon/type`, `navi_road_name`, `navi_exit_num`, `navi_distance`, `navi_direction_icon/text`, `navi_vehicle_direction/positon_valid`, `aa/cp_navi_guide_status/update_flag/next_turn_*`, `aa/cp_navi_connection_state`, **`navi_imagepath`**…).
- **One socket message:** `SOCKET_SEND_NAVI_IMAGE_UPDATE` — the image-reload trigger toward MIDDraw.
- **`MeterService` (basefs) feeds it:** subscribes to the AA/CP/navi/StarLink svcontainer services; logs `Android_naviNextTurnInfo[InfoNo(%d)]` / `CarPlay_naviNextTurnInfo[InfoNo(%d)]` + `IsValid` checks; writes **`/tmp/naviImage%d.png`**; sends **`SocketTask ImagePathData` → MeterCore** (error string «can't be Send to MeterCore!!»). MeterService links 30 svcontainer libs (AndroidAuto, CarPlay, Starlink, NaviServices, MeterAppSvc, DrufRefre, LayoutControl, ModeMediator, VehicleCustomization, VolumeDisps, …) — it is the QNX service-bus hub.
- **Final chain:** Linux ANE app → service bus → `MeterCore` → (MeterCom via `devc-metermid` / PPS via `/pps/ppsH` / `SOCKET_SEND_NAVI_IMAGE_UPDATE`) → `MIDDraw` → texture slots → cluster.

## 6. Struct layouts — ANE AS3 export [V 2026-12-18]

FFDec 26.6.0 CLI (`-export script <outdir> <infile>`) over the stock `ServiceContainer.ane/library.swf` → **5,075 AS3 classes**. Key definitions:

- **metersvc:** `MET_LAYOUT_STATE_INFO` {`LAYOUT_STATE_TWO_EYES=0`, **`LAYOUT_STATE_MAP=1`**, `LAYOUT_STATE_ADVANCED=2`}; `MET_MAP_DISP_STATE_INFO` {`MAP_DISP_NORTH_UP=0`, `MAP_DISP_HEADING_UP2D=1`, `MAP_DISP_HEADING_UP3D=2`}; `*_FUNC` classes {`FUNC_OFF=0`, `FUNC_ON=1`}; `STATUS_AREA_DISP_INFO` {`TEMP_TIME=0`, `AVAILABLE_RANGE_COMPASS=1`, `NONE=2`}; `ECO_GAUGE_AREA_DISP_INFO` {`ECOGAUGE=0`, `TEMP_TIME=1`, `COMPASS=2`, `AVAILABLE_RANGE=3`}; `CSTM_UNIT` {`KML=0`, `LKM=1`, `USA=2`, `ENG=3`}; `ISS_OFF_SW`/`VDC_SW`/`XMODE_SW` switch enums; `MET_MAP_FPS_STATE_INFO` (fps state); `MET_BOOST_DISP_STATE_INFO_FUNC`.
- **Android Auto:** `NextTurnInformation_t` {`result:int`, `InfoNo:uint`, `InfoIconFlg:Boolean`, `roadName:String`}; `NextTurnDistance_t` {`InfoNo`, `distance:String`, `unit:int`}; `NavigationNextTurnInformationProperty` (property wrapper: `val_InfoNo_`, `valid`, getters); `RC_AA_TbT_Info` {`Success/Failure/Error`}.
- **CarPlay:** `NaviNextTurnInformation_t` {`result`, `InfoNo`, `InfoIconFlg`, `roadName`, **`filePath:String`**}; `NextTurnInformation_t` (AA-shaped); `RC_CP_TbT_Info`.
- **vehicle_customization:** `Set_TbtScrnIntrptOps.call(setinfo:int):int`; `DspInfo_TbtScrnIntrptProperty` {`display`, `connect`, `failure`}.
- **MIDDraw descriptor table** (25 real bitmaps, parsed from the carved binary @ vaddr 0x2ef7b00): **272×480 ×3**, **512×1024**, 512×512 ×3, 512×256, 1024×1024, 1024×2048 ×2 + 2048×2048 (ETC2 gauge art), 256×512 ×2, 256×256 ×2, 512×128, 512×64, 64×128, small icons (69×22, 71×65, 44×44 ×2, 67×67, 31×226), 255×255 placeholder. `navi_imagepath` resizes any decodable image into the target slot's w/h.

## 7. Full map on cluster — owner primary goal [V/I mixed]

**What the cluster already has [V]:** a MAP layout state, map orientation (north-up / heading-up 2D / 3D), an fps-state channel (`DispMetMapFpsState`, `MET_MAP_FPS_STATE_INFO`), vehicle position/direction fields (`navi_vehicle_direction`, `navi_direction_icon/text`, `navi_vehicle_positon_valid`), and the image channel (`navi_imagepath` → slot resize; `/tmp/naviImage%d.png`; `SocketTask ImagePathData`; `SOCKET_SEND_NAVI_IMAGE_UPDATE`).

**Catalog evidence [V].** The US catalog exposes types for layout selection, orientation, status-area configuration and next-turn information. Effects in an installed custom app remain unverified.

**Full-map evidence [GAP].** Later analysis associated the CarPlay image path with cover art. This study contains no observed full-map frame, identified map-pixel source or demonstrated custom-app access to the cluster.

## Evidence log
- 2026-12-18 owner observation: cluster shows AA-nav turn arrows/guidance (EU unit, stock pipeline alive).
- 2026-12-18 RE: strings/symbols quoted above from GR86 v14 binaries + catalog; cross-refs PR #66 (MET ids 13/19/20/22) and the MIDDraw note §4 (PPS fields, `navi_imagepath` channel).
- 2026-12-18 RE round 2: `MeterCore` carved from early.ifs (107-message table, PPS field table, control method names); ANE AS3 export via FFDec 26.6.0 (5,075 classes) → §6 struct layouts; MIDDraw descriptor table parsed (slot dimensions); MeterService icon-generation strings (`/tmp/naviImage%d.png`, `SocketTask ImagePathData`); `carplay_ps` tmp/coverart paths. Owner goal clarified: **full map** (not only arrows) on the cluster via AA/CP.