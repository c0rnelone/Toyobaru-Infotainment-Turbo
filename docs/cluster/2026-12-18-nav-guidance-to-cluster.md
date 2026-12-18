# Nav guidance to cluster (MID) — stock pipeline and exploitation routes

**Date:** 2026-12-18 · **Convention:** [V] verified · [I] inference · [GAP] no evidence yet.

**Owner observation [V 2026-12-18]:** on the EU GR86 unit the cluster **shows turn-by-turn guidance (arrows, turn directions) while Android Auto navigation runs** — the stock pipeline is alive on this unit and the map-display capability gate passes there. Owner goal: document this path well and how it can be exploited for AA, for CarPlay, and for apps we install through the appdoor.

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

## 2. Exploitation routes (owner request: AA / CarPlay / installed apps)

- **Route 1 — stock AA/CP guidance:** works today (owner observation; the CP TBT flag exists too). Zero code; behavior is phone-driven.
- **Route 2 — custom app READS nav (door-deliverable):** an app SWF compiled against the stock catalog can subscribe to `NavigationState` / `NavigationNextTurnInformationProperty` (AA and CP) through the same ServiceContainer ANE stock views use → mirror/relay guidance into HU-side UI (custom gauges, HUD, audio ducking at turns, loggers…). [I high — the ANE and catalog are stock; the app is baked by the door]
- **Route 3 — custom app WRITES the cluster (door-deliverable):** the `metersvc` **write ops** sit in the same catalog: `SetTBTInterruptDisplayChangeInformationOps`, `SetMetMapDispStateOps`, `SetMetLayoutStateOps`, `SetStatusAreaDisplayInformationOps`, … → a door-installed app can drive cluster display knobs (TBT interrupt, map-display state, layout, status area) while AA/CP/stock nav runs — or standalone. Prerequisite [GAP]: struct field layouts (`TBT_INTERRUPT_DISP_INFO_FUNC`, `MET_MAP_DISP_STATE_INFO`, `_NextTurnInformation_t`, `aa_navi_guide_*`) — RE of `libMeterAppSvcsvcontainer.so` + ANE native + `MeterService`; bench validation of semantics.
- **Route 4 — full map on cluster:** the `navi_imagepath` channel resizes any decodable image into a TBT/TOP slot (fixed w/h) → a full-map image is bound to the slot dimensions [GAP: slot w/h; whether stock uses the channel for icons only]. Needs: capture of the AA/CP map region on the HU (weston screencast? gstreamer tap?) + update rate (`MET_MAP_FPS_STATE_INFO` suggests fps is controllable) + a writer for the QNX-readable path/PPS field (or `SocketTask ImagePathData` semantics — [GAP] whether it accepts image data from a Linux-side client).

## 3. Security note

`navi_imagepath` is unauthenticated (no signature, no path whitelist — MIDDraw note §4 defect-class), and the metersvc ops are equally reachable by any app holding the ANE. On our unit that is a feature surface; as a platform property it is a defect class (documented here, not an exploit guide).

## 4. GAP / next RE + bench

1. Struct layouts: `TBT_INTERRUPT_DISP_INFO_FUNC`, `MET_MAP_DISP_STATE_INFO(_FUNC)`, `MET_MAP_FPS_STATE_INFO`, `_NextTurnInformation_t` (AA + CP), `aa_navi_guide_*`/`cp_navi_guide_*` PPS fields — r2/objdump over `libMeterAppSvcsvcontainer.so`, `libHMIsvcontainer.so`, `MeterService`; the catalog XML may carry AS3-side definitions.
2. Identify the PPS writers for `aa_navi_guide_*` / `cp_navi_guide_*` / `navi_imagepath` (MeterService itself? another agent?) — grep basefs + r2.
3. Door-app ANE loading: verify a baked `app.xml` declaring the stock `extensionID`s loads the ServiceContainer ANE and reaches `metersvc` from a door-installed SWF [I high; VM/bench].
4. Bench semantics: `SetMetMapDispState` state values and cluster effect; `SetTBTInterruptDisplayChangeInformation` effect; read the gate property on the EU unit (owner observation suggests present — confirm numerically).
5. `navi_imagepath` in practice: what stock writes (maneuver icons vs map tiles), slot dimensions, and whether AA/CP arrows come from embedded textures (icon flag) or dynamic PNGs.
6. Cluster trim/display size on the owner's unit (bounds Route 4).

## Evidence log
- 2026-12-18 owner observation: cluster shows AA-nav turn arrows/guidance (EU unit, stock pipeline alive).
- 2026-12-18 RE: strings/symbols quoted above from GR86 v14 binaries + catalog; cross-refs PR #66 (MET ids 13/19/20/22) and the MIDDraw note §4 (PPS fields, `navi_imagepath` channel).