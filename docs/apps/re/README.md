# Stock app RE — per-app reference

Reverse-engineering reference for the **65 stock `VIEW_MODE_*` apps** shipped in the GR86 v14 official image (US-market, `T41CMM162-480` family). One document per app, built from FFDec 26.6.0 decompilation of the SWFs (`/usr/etc/hmi_contents/`) plus the stock XLIFF text catalogs. Decompiled AS3 sources are **not committed** (near-complete derivative of proprietary SWFs); each doc quotes only the fragments that document behavior.

Purpose: the factual base for building new HMI apps on this platform — service lifecycle, scene/transition structure, launch/intent mechanics, per-screen behavior, and reusable patterns, all marked [V] (verified in decompiled source) / [I] (inferred) / [GAP].

**Status: 2 / 65 apps documented.** This is an incremental reference; per-app docs land incrementally. Remaining queue is tracked in the local workspace index (`extract_meta.py` harness over the decompiled trees).

## Index

| App | Doc | Classes | Size | Focus |
|---|---|---|---|---|
| VIEW_MODE_VEHICLE_INFO | [doc](VIEW_MODE_VEHICLE_INFO.md) | 62 | 50.0 KB | multi-screen reference app ("Driving Statistics"): vehicle status, warning indicators, maintenance editors |
| VIEW_MODE_FOTA | [doc](VIEW_MODE_FOTA.md) | 11 | 9.4 KB | **minimal complete app** (popup): confirmation + decision pushed to service |

## Documented cross-cutting patterns (from the 6-app pilot, 2026-12-18)

- **Service lifecycle (observed in the pilot)**: `getInstance(appUsername)` → `initialize()` → `ServiceStatus` listener → property `StatusUpdate` listeners → `start()` → on `serviceStatus==2 (ACTIVE)` → `property.subscribe(0)`; teardown in strict reverse (removeEventListener → `stop()` → `finalize()` → `destroyInstance()`).
- **Data reads:** check the Boolean returned by `isValid()` before consuming the documented property. The separate ValidStatus enum uses integer status codes.
- **Launch/session**: `ModeRequestInfo("ModeOn", modeID, optionInfo)`; apps read `optionInfo` in `launcherStartTransition` (deep-link intents, e.g. `VIEW_INTENT_MAINTENANCE`) and persist/restore their last screen via `VehicleCustomization.StoreHmiScreenId`.
- **UI**: views extend `framework.screen.BaseScreen` (`create/destroy/show/hide/stateUpdate`); texts only via `allWords.getString(<XLIFF resname>)`; market variants isolated in `*Design_MS2` classes; button beep via the `BeepSvc` service; driving lockout via `lockoutManager`/`DrivingRegulation`.
