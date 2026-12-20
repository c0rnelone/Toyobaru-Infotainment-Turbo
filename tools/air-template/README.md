# Offline AIR template for the GR86/BRZ HU (issues #42 and #46)

Minimal AIR view template (AIR SDK 32 compiler, `-swf-version=21` — the same
v21/LZMA format as the factory `VIEW_MODE_*.swf`) + synthetic data viewer.
**No ANE, no ServiceContainer, no hardware**: only `flash.*`.

## Files

| File | Role |
|---|---|
| `src/HelloHU.as` | minimal template (text + ENTER_FRAME): toolchain test. |
| `src/SynthViewer.as` | synthetic data viewer: simulated gear/speed/RPM at 10 Hz with the same data shape as the real view (ShiftPos / VehicleSpeed / RPM CAN 0x040). |
| `build.sh` | compiles both SWFs with amxmlc. |

## Usage

```sh
AMXMLC=/path/airsdk/bin/amxmlc bash build.sh
# -> hello.swf, synthviewer.swf (SWF v21)
```

The synthetic viewer is useful for iterating on layout/presentation logic without
CAN or unit; the real view (`VIEW_MODE_ENGINEDATA`, docs/apps/2026-12-17-engine-app-
director-surgery.md) consumes the same ANE data on the unit.

To preview the SWF without the HU: Ruffle (partial Stage3D support) or the
guest's AIRPlayer with the `gr86-radio-firmware` skill environment
(hmi-emulacion-graficos) [GAP on VM: the full HMI requires Stage3D/bench].
