# VIEW_MODE_VEHICLE_INFO — stock app RE

Stock HMI app analysis. Firmware source: **official GR86 v14 update image (US-market, `T41CMM162-480` family)**, `/usr/etc/hmi_contents/` tree.
Source: FFDec 26.6.0 `-export script` of `/usr/etc/hmi_contents/VIEW_MODE_VEHICLE_INFO.swf` (49,989 B, 62 AS3 classes, SWF v21). Decompiled AS3 sources retained offline (not committed: near-complete derivative of proprietary SWFs).
Text IDs resolved against `resource/allWords/VehicleInfo/Base/20FHI_Allwords_Display_CarInfo_Base_*.xml` (62 of 63 IDs resolved).
Marks: [V] = verified in decompiled source; [I] = inferred; [GAP] = open.

## 1. Overview

- **User-facing name**: "Driving Statistics" (`020-09503`) [V] — the home-menu tile `menuButtonsCarSetting2[1]` ("Driving Statistics") opens this app [V, HomeMenuPresenter].
- **Purpose**: vehicle status + maintenance screens. Car image with active-system icons (X-Mode, AVH, VDC…), warning-indicator list, maintenance schedule/notification settings (engine oil, oil filter, tires, schedule), date/distance editors.
- **Document class**: `VIEW_MODE_VEHICLE_INFO extends launcher.BaseApplication`, ctor `super(VehicleInfoApplicationConfig.getInstance(), VehicleInfoContextConfig)` [V].
- **SWF metadata**: `[SWF(width="1080", height="1192", backgroundColor="#ffffff", frameRate="60")]` [V] (design layout coordinates are 800x480 — dual coordinate spaces).

## 2. Architecture (skeleton — the standard module layout)

| Piece | Class | Notes |
|---|---|---|
| Document | `VIEW_MODE_VEHICLE_INFO` | persists last screen, handles launch intents |
| Context | `context/VehicleInfoContextConfig` (IConfig) | `mediatorMap.map(CARINF00X).toMediator(CARINF00XPresenter)` ×10 [V] |
| Scene DB | `database/scene/VehicleInfoSceneDatabase` | `{"VIEW_MODE_VEHICLE_INFO":{"DEFAULT":"CARINF001Scene"}, "CARINF001Scene":[{screenClass:CARINF001,layerLevel:0}], …}` [V] |
| Transition DB | `database/transition/VehicleInfoTransitionDatabase` | array of `{currentScene, actionType, validationClasses, targetScene:"APP@SCENEScene", animationClass}` [V] |
| Layer config | `database/layer/VehicleInfoApplicationConfig` | singleton [V] |
| Views | `view/CARINF001..013`, `EditMaintenance` + `*Design(_MS2)`/`DesignOption` | [V] |
| Presenters | `presenter/CARINF001..013Presenter`, `VehicleInfoPresenter`, `LongPress_t/_time` | [V] |
| Popups | `popup/CARINF014`, `CARINF015`, `NTIINF001`, `VehicleInfoPopup` (base, 243 l) | [V] |
| Utils | `util/VehicleInfoServiceAssistant` (singleton service registry), `util/data/VehicleInfo/ServiceEvent`, `ServiceOpsEvent`, `VehicleInfoHmiUtil`, `LocalLockoutRegulationManager`, `LogOutput` | [V] |
| Resources | `resource/allWords/VehicleInfo/*` (XLIFF), `resource/design/VIEW_MODE_VEHICLE_INFO/*` (ATF) | [V] |

## 3. Screens

| Scene | View / Presenter | Function [V from handlers/texts] |
|---|---|---|
| CARINF001 (DEFAULT) | `CARINF001` / `CARINF001Presenter` (1,008 l) | Car image + active-system icons. Subscribes `VehicleCustomization.DspInfo_VehicleParam_CarInfo/FfAwd/Support`, `DspInfo_VsmPreventative_{Xmode,Hdc,Avh,Vdc,SteeringAngle,PowerTrain}`, `DspInfo_VsmFavorite_Slope`, `VehicleInformationService.Ig`. Icon update per property [V]. |
| CARINF002 | `CARINF002` / `CARINF002Presenter` (1,247 l) | Warning-indicator status screen: `DspInfo_VsmAdvanced_{FrontViewMonitor,Hba,Pcr}`, `DspInfo_Eam_{Green,Red,Yellow}` (EAM = emergency/alert master?), `DspInfo_Srvd`, `DspInfo_AlkLdw`, `DmsInfo` [V]. |
| CARINF003 | `CARINF003` / (335 l) | Scrollable detail pages for indicators (btnNext/btnPrev, `enventScroll_UpdateHandler`) [V]; maintenance scroll [I]. |
| CARINF004 | `CARINF004` / (870 l) | "Maintenance" menu (texts: Engine Oil / Oil Filter / Tires / Maintenance Schedule + Last: km|miles). Buttons `btnEngineOil/btnOilFilter/btnTires/btnMaSetIc/btnResetting/btnDriSta`; `ClearMaintenanceInfo_OpsHandler` [V]. Deep-link target `CARINF004Maint` [V]. |
| CARINF005–008 | 4 near-identical presenters (423 l each) | Maintenance notification set per item: date + distance editors (`btnNDateInfo/btnNdr/btnUpdate`), `MaintenanceInfo_updateHandler`, unit distance from `SINF` [V]. |
| CARINF009 | (1,100 l) | Date editor: Year/Month/Day up-down buttons + Set [V]. |
| CARINF013 | (501 l) | Numeric keypad screen (buttons One..Nine/Eight digit click handlers + `btnSet`) [V]. |
| EditMaintenance | `EditMaintenance(+Design_MS2)` | Edit maintenance values (MS2 variant) [V]. |
| Popups | `CARINF014/015`, `NTIINF001` | Confirmation / notification popups via `VehicleInfoPopup` base [V]. |

## 4. Services & data (all via ServiceContainer ANE proxies)

Cited: `VehicleInformationService` ×22, `VehicleCustomization` ×9, `MaintenanceService` ×9, `SystemInformation` ×10, `VehicleParameter` ×5, `BeepSvc`, `ClockSetting`, `NaviService` [V import counts].

**Registration pattern — `VehicleInfoServiceAssistant` (singleton EventDispatcher)** [V]:
```
getVehicleParameter(): getInstance() → initialize()==-1? null : start()==-1? (finalize, null) : push to _vecServiceList
subscribe(listener, ow=0) → listener.subscribe(ow)
destroy() → _myself = null
```
Handlers wrapped in `ServiceEvent(service, "ServiceStatus", handler)` / `ServiceOpsEvent(property, "StatusUpdate", handler)` lists with remove-all on teardown [V].

**Data reads [V]:** VehicleSpeedProperty and ShiftPosProperty return a Boolean from `isValid()`. The separately defined ValidStatus enum uses 0 for valid and negative values for invalid states. Read the property only when its Boolean validity check succeeds.

**Maintenance ops** [V]: `MaintenanceService` properties `MaintInfo`, `MaintDist`, `DateInfo`, `MaintDate`; clear via `ClearMaintenanceInfo` ops.

## 5. Launch & session behavior

- Mode launch: `ModeRequestInfo("ModeOn","VIEW_MODE_VEHICLE_INFO", optionInfo)` from the home "Driving Statistics" tile [V].
- `launcherStartTransition(event)` [V]: reads `activeContentsMonitor.optionInfo`; if `"VIEW_INTENT_MAINTENANCE"` → `sceneTransitionFacade.action("CARINF004Maint")` (deep-link); else restores last screen via `StoreHmiScreenId.reply` ("SIDS" special value → `lastTransition()`) or `defaultTransition()`.
- **Intents observed**: `VIEW_INTENT_MAINTENANCE` [V].
- Driving lockout: `DrivingRegulation_updateHandler` + `LocalLockoutRegulationManager` on every presenter — screens disable interaction while driving [V].

## 6. Implementation notes worth copying

- Strict teardown order in presenter `destroy()`: removeEventListener → `stop()` → `finalize()` → `destroyInstance()` → remove button listeners [V].
- Long-press support util (`LongPress_t`, 181 l) with `longPress1/2_completeHandler` — factory pattern for +/- buttons [V].
- Market variants live in `*Design_MS2` / `*DesignOption` classes, never in presenters [V].
- All user-visible strings via `allWords.getString("020-095XX")`; per-app XLIFF tree `resource/allWords/VehicleInfo/{Base,High,…}/` per language (31 languages) [V].
- Button beep requested through `BeepSvc` service, not locally [V].

## 7. [GAP]

- `DmsInfo`, `Eam_*`, `Srvd` property semantics (values/enums) — need the ANE catalog lookup during doc consolidation.
- `VehicleInfoShareData` / `SxmMiniWeatherShareData` cross-app share mechanism — how Director mediates share data between modes [untraced].
- Runtime behavior of `activeContentsMonitor` beyond optionInfo [I].
