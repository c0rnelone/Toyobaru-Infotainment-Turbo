# VIEW_MODE_FOTA — stock app RE

Stock HMI app analysis. Firmware source: official GR86 v14 update image (US-market). FFDec 26.6.0 `-export script` of `/usr/etc/hmi_contents/VIEW_MODE_FOTA.swf` (9,362 B, 11 AS3 classes — **the smallest complete app in the image; minimal template for new apps**). Decompiled AS3 sources retained offline (not committed).
Texts from `20FHI_Allwords_Notification_*` (shared notification XLIFF). Marks: [V]/[I]/[GAP].

## 1. Overview

- **User-facing**: DCM (telematics) software-update confirmation popup. Text `220T-00084_1/3`: "A communication software update is available, the update takes **N minutes**. All Safety and Remote services …" [V]; buttons "Yes" (`220-00041`) / "Remind Me Later" (`220-00042`) [V].
- 1 scene, 1 view, 1 presenter — popup-style app launched by the system when a FOTA notice arrives [I launch].

## 2. Class inventory (complete, 11)

| Class | Role |
|---|---|
| `VIEW_MODE_FOTA` (document) | `BaseApplication` ctor: `super(DcmModeFotaApplicationConfig.getInstance(), DcmModeFotaContextConfig)` [V] |
| `context/DcmModeFotaContextConfig` | `mediatorMap.map(dcmfta001View).toMediator(dcmfta001Presenter)` [V] |
| `database/scene/DcmModeFotaSceneDatabase` | single scene [V] |
| `database/transition/DcmModeFotaTransitionDatabase` | single Start transition [V] |
| `database/layer/DcmModeFotaApplicationConfig` | layer config singleton [V] |
| `view/dcmfta001View` (+`dcmfta001ViewDesign`) | `BaseScreen`: GeneralImage background + touch-guard, Label confirmation, 2 feathers Buttons [V] |
| `presenter/dcmfta001Presenter` | service lifecycle + handlers (116 l) [V] |
| `resource/allWords`, `resource/design` | XLIFF + ATF [V] |
| `utils/MySubaruLog` | log wrapper [V] |

View lifecycle [V]: `create()` (instantiate controls, `allWords.getString`, `_design.setProperty(); _design.addDisplayList()`, `_initializeStatus = true`), empty `show()/hide()/stateUpdate()`, `destroy()` → `_design.dispose()`. `updateConfirmMsg(n:int)` rewrites the label with the install time.

## 3. Service usage — canonical minimal cycle [V]

```
_mysbrservice = MySubaru.getInstance("viewModeFota") ?? MySubaru.createInstance("viewModeFota")
initialize() != 0 → log error, abort wiring
addEventListener("ServiceStatus", …)              // service-level status
FotaNoticeInfo.addEventListener("StatusUpdate", …) // property
start() != 0 → log error
on ServiceStatus == 2 (ACTIVE): FotaNoticeInfo.subscribe(0) → refresh
on StatusUpdate: if FotaNoticeInfo.isValid(): view.updateConfirmMsg(FotaNoticeInfo.install_time)
```
- Yes button → `IsDcmSoftUpdate.call(true)`; Remind-later → `IsDcmSoftUpdate.call(false)` [V] — **decision is pushed to the MySubaru/DCM service via ops call, the app holds no state**.
- Teardown (destroy): removeEventListener ×2 → `stop()` → `finalize()` → `destroyInstance()` → remove button listeners [V].
- `viewScreen.lockoutManager.functionEnabled = false` in `initialize()` [V].

## 4. Reusable patterns documented here

- **Minimal app footprint**: 11 classes / 9.4 KB is all that is needed for a functional popup-class app (confirmation + service push). No Assistant singleton — direct service use in presenter.
- **Decision-via-service**: user choices reported with `<Property>.call(value)` (synchronous ops), keeping the app stateless.
- **Service namespacing**: `getInstance("viewModeFota")` — each app passes its own username to the service instance (multi-instance `BaseServiceMulti` pattern) [V].

## 5. [GAP]

- Who launches `VIEW_MODE_FOTA` (DCM notice → mode switch path) [untraced; likely MySubaru service notification → ModeMediator].
- `FotaNoticeInfo` property fields beyond `install_time`/`isValid()` [in ANE catalog, not extracted here].
