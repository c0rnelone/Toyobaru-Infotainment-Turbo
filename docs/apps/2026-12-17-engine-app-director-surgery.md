# Engine-data app — Director surgery and launch anchor (2026-12-17)

**Status:** Phase 1a steps 3–4 (Director patch + launch anchor) **done and statically verified**. Runtime behavior is untested — that requires the bench (phase 2). Deployment into a package is phase 3.

This document covers the surgery on `Director20FHI.swf` that registers a new HMI mode (`VIEW_MODE_ENGINEDATA`) and wires a home-screen tile to launch the engine-data view, plus the evidence that the patched SWF is structurally sound.

## 1. Constraint: the decompiler CLI cannot add classes

The HMI views and the Director are compiled SWFs patched with FFDec 26.6.0. Findings [V]:

- The CLI `-importScript` command **only replaces existing script packs**. Scripts in the import folder that do not match a class already present in the SWF are ignored (the importer iterates over the SWF's own packs).
- "Add class" exists only in the GUI (since v18.0.0), and the GUI does not run headless.
- The FFDec developer recommends RABCDAsm for bulk ABC surgery — heavy (hand-written ABC assembly) for a single small class.

**Solution — "Plan U": overwrite a sacrificial existing class.** Instead of adding a new class `ViewModeEnginedata`, the body of an existing, dead-on-EU class is replaced while keeping its name. The class name is irrelevant at runtime because `ApplicationLauncher` loads each view SWF **by mode ID** (`URLRequest(modeID + ".swf")`), not by class name [V].

Sacrifice candidate: `director.mode.ViewModeCarlifeInt` — Baidu CarLife is a China-market mode; an EU unit never requests `VIEW_MODE_CARLIFE_INT`. A repo-wide grep over the 864 decompiled Director classes shows it is referenced only by `ModeStateFactory` and by itself.

**Trade-off (accepted, documented):** `ModeStateFactory` still maps `VIEW_MODE_CARLIFE_INT` to the same class, which now reports `modeID = "VIEW_MODE_ENGINEDATA"`. If anything ever requested CarLife-Int, the mode bookkeeping would be inconsistent. Harmless on EU hardware. Production-grade alternatives: inject an additional `DoABC2` tag carrying the new class, or use the GUI "Add class" flow on a machine with a display.

## 2. Patched classes (4)

All patches are full-class replacements through `-importScript` (import folder mirrors package paths):

| Class | Change |
|---|---|
| `director.mode.ModeStateFactory` | New dictionary entry: `modeIDToClassRef["VIEW_MODE_ENGINEDATA"] = ViewModeCarlifeInt;` |
| `director.mode.ViewModeCarlifeInt` | Body replaced with the engine-mode state: `MODE_ID = "VIEW_MODE_ENGINEDATA"`, `CONTENT_KIND = "BASE_CONTENTS"`, `MODE_SET = ""`, `DISPLAYABLE_AREA = ["AREA_CATEGORY_BACK"]`, `contentValue = 10`, `contentValueAtRequest = 11`, `lastTarget = true`, `standbyTarget = false` (mirrors `ViewModeApps` semantics — a base view, not a popup) |
| `launcher.ApplicationGuideFactory` | `"VIEW_MODE_ENGINEDATA"` added to `APPLICATION_LIST` (the factory instantiates one `ApplicationGuide` per listed mode ID — same treatment as every other mode) |
| `presenter.home.HomeMenuPresenter` | Launch anchor (section 3): the Driving Statistics handler now requests the engine mode |

The engine view SWF itself (`VIEW_MODE_ENGINEDATA.swf`, 135,838 B, ZWS v21 LZMA) is a separate artifact built from the registered-view scaffolding (scene/transition databases, context config, presenter reading gear/speed through the `ServiceContainer` ANE). It is loaded by convention once the mode is requested.

## 3. Launch anchor [V]

`HomeMenuPresenter` lives **inside** `Director20FHI.swf` and binds 16 main tiles (`viewScreen.buttons[0..15]`) plus three sub-menus (`menuButtonsCarSetting1[0..5]`, `menuButtonsCarSetting2[0..3]`, `menuButtonsVehicleControl[0..4]`). Every tile handler follows the same pattern: beep service call → build a `Vector.<ModeRequestInfo>` → `Director.getInstance().requestMode(...)`. Internal `VIEW_MODE_*` views are launched this way (the apps menu, by contrast, calls external services — it is not the anchor for internal views).

Anchor choice: the **Driving Statistics** tile (`menuButtonsCarSetting2[1]`, handler `drivingStatisticsButtonHandler`). Rationale:

- Its handler is a one-line change (mode ID string), keeping the diff minimal.
- It is semantically adjacent to engine data (it previously opened Vehicle Info with the default intent; Vehicle Info remains reachable through the maintenance tiles).
- It has **no `.visible` gating in the presenter** (the only explicitly gated car-setting tile is index 3), so it is expected to be visible on EU units. China-market tiles (CarLife/WeLink/StarLink) are presumed hidden on EU and therefore unusable as a tap anchor. [I — visibility on the actual EU unit must be confirmed on the bench]

The patched handler now pushes `ModeRequestInfo("ModeOn", "VIEW_MODE_ENGINEDATA", "VIEW_DEFAULT")`.

## 4. Verification evidence [V]

Patch pipeline: decompile reference export (864 classes) → edit 4 scripts → `-importScript` against the pristine Director → re-export → diff.

- **Global diff:** re-exported classes vs the pristine decompile differ in **exactly the 4 patched files** — zero collateral changes across the other 860.
- **Tag structure:** `-dumpSWF` shows only the `DoABC2` tag length changed (1,384,355 → 1,389,060 bytes, +4,705); every other tag (ATF atlases, XML, fonts) is byte-identical, offsets shifted only.
- **SWF header:** `FWS`, version 21 (0x15), the u32 length field equals the on-disk size of the patched file (14,785,686 B).
- **ABC compatibility (byte-level):** the `DoABC2` payload prefix is identical across the factory view SWFs, the pristine Director, and the freshly compiled engine view SWF: `01 00 00 00 "merged\0" 10 00 2e 00` → ABC **minor 16 / major 46**. The AIR SDK 32 compiler therefore emits the same ABC level the HU runtime already loads from factory SWFs. [V]
- Round-trip fidelity: re-decompiled patched classes match the intended sources semantically (FFDec recompiles faithfully; the only textual noise is Vector-literal re-wrapping in `ApplicationGuideFactory`).

## 5. Deployment (phase 3 — not executed)

Into the Linux rootfs (`/usr/etc/hmi_contents/`):

1. Replace `Director20FHI.swf` with the patched 4-class build.
2. Add `VIEW_MODE_ENGINEDATA.swf` (loaded by convention — no path registration needed).
3. Rebuild the `NAVILRFS` group with the standard package builder and recompute `HASHLISTEX.DAT` CRCs for both changed/added entries. `bzImage` and the `.sign` entries stay byte-identical.

[GAP] Unknown whether boot performs an integrity check over `hmi_contents` beyond the updater's HASHLISTEX — confirm on the bench before the first real-unit flash.

## 6. Bench checklist (phase 2)

- [ ] Runtime load test: the patched Director boots; the engine view SWF loads without runtime errors (DLT/HMI logs).
- [ ] Mode launch: tapping the Driving Statistics tile opens the engine view; back navigation returns home.
- [ ] Tile visibility on the EU unit (confirm the anchor is tappable; if hidden, pick an alternative anchor or force visibility).
- [ ] `VehicleSpeedProperty.speed` unit (km/h assumed [I]).
- [ ] Gear mapping on the MT car (the ANE enum covers P/R/N/D/L; AT behavior confirmed, MT unverified).
- [ ] RPM: implement the native helper reading CAN ID `0x040` (bytes 2–3 LE, mask `0x3fff`) — placeholder in the view until then.

## 7. Reproducibility notes

- Import syntax: `java -jar ffdec.jar -importScript <in.swf> <out.swf> <scriptsfolder>`; the folder mirrors package directories. A 4-class import over the 14.8 MB Director takes ~5 s, including a 1,172-line presenter with unresolved ANE references (the importer tolerates them).
- `-export script <dir>` creates its own `scripts/` subdirectory inside `<dir>` — account for the nesting when diffing.
- Always verify with the four checks in section 4 before treating a patched SWF as good.
