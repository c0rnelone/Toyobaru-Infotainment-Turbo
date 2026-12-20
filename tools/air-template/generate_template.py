#!/usr/bin/env python3
"""Generates the offline AIR template files (issue #42) and the synthetic
data viewer (issue #46). This same tool recreates them
on any host — nothing proprietary inside."""
import os

BASE = os.path.dirname(os.path.abspath(__file__))

HELLO_AS = r'''// HelloHU.as — minimal AIR template for the GR86/BRZ HU (issue #42).
// No ANE, no services: toolchain test only (compiles and renders text).
// Build: bash build.sh   -> hello.swf (SWF v21, same format as the HU's VIEW_MODEs)
package {
    import flash.display.Sprite;
    import flash.text.TextField;
    import flash.events.Event;

    public class HelloHU extends Sprite {
        private var tf:TextField;
        private var frames:int = 0;
        public function HelloHU() {
            tf = new TextField();
            tf.width = 800; tf.height = 200;
            tf.x = 40; tf.y = 200;
            tf.text = "HU TEMPLATE OK";
            addChild(tf);
            addEventListener(Event.ENTER_FRAME, tick);
        }
        private function tick(e:Event):void {
            frames++;
            tf.text = "HU TEMPLATE OK  frame " + frames;
        }
    }
}
'''

SYNTH_AS = r'''// SynthViewer.as — synthetic data viewer (issue #46).
// Shows simulated gear / speed / RPM (10 Hz ticker) with the SAME
// data shape that the real view consumes from the ANE ServiceContainer
// (ShiftPos.value, VehicleSpeed.speed, RPM via CAN 0x040 bytes 2-3).
// Useful for validating layout and presentation logic without CAN or hardware.
package {
    import flash.display.Sprite;
    import flash.text.TextField;
    import flash.utils.Timer;
    import flash.events.TimerEvent;

    public class SynthViewer extends Sprite {
        private static const GEARS:Array = ["P","R","N","1","2","3","4","5","6"];
        private var gearTF:TextField;
        private var speedTF:TextField;
        private var rpmTF:TextField;
        private var t:uint = 0;

        public function SynthViewer() {
            gearTF  = mkText(40, 140, 120);
            speedTF = mkText(40, 260, 300);
            rpmTF   = mkText(40, 380, 300);
            var timer:Timer = new Timer(100);       // 10 Hz, like the CAN refresh
            timer.addEventListener(TimerEvent.TIMER, tick);
            timer.start();
        }
        private function mkText(x:int, y:int, w:int):TextField {
            var tf:TextField = new TextField();
            tf.x = x; tf.y = y; tf.width = w; tf.height = 90;
            addChild(tf);
            return tf;
        }
        private function tick(e:TimerEvent):void {
            t++;
            // Synthetic curve: acceleration up to 6th gear, ~220 km/h max, RPM 1000-7200.
            var speed:int = Math.min(220, (t / 30) * 8);              // km/h
            var gear:int  = Math.min(8, 3 + int(t / 150));            // GEARS index
            var rpm:int   = 1000 + int((t % 150) * 41);               // 1000-7100
            gearTF.text  = "GEAR:  " + GEARS[gear];
            speedTF.text = "SPEED: " + speed + " km/h";
            rpmTF.text   = "RPM:   " + (speed > 0 ? String(rpm) : "----");
        }
    }
}
'''

BUILD_SH = r'''#!/usr/bin/env bash
# Compiles the offline AIR template (AIR SDK 32 compiler + JDK >= 11).
#   bash build.sh            -> hello.swf and synthviewer.swf (SWF v21 like the HU's VIEW_MODEs)
#   AMXMLC=/path/bin/amxmlc bash build.sh
set -euo pipefail
cd "$(dirname "$0")"
AMXMLC="${AMXMLC:-}"
if [ -z "$AMXMLC" ]; then
  for c in amxmlc /opt/adobe/air_sdk/bin/amxmlc; do
    if command -v "$c" >/dev/null 2>&1 || [ -x "$c" ]; then AMXMLC="$c"; break; fi
  done
fi
[ -n "$AMXMLC" ] || { echo "ERROR: export AMXMLC=/path/bin/amxmlc (AIR SDK 32 compiler)" >&2; exit 1; }

"$AMXMLC" -swf-version=21 -o hello.swf        src/HelloHU.as
"$AMXMLC" -swf-version=21 -o synthviewer.swf  src/SynthViewer.as
echo "OK: hello.swf, synthviewer.swf"
'''

README = r'''# Offline AIR template for the GR86/BRZ HU (issues #42 and #46)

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
'''

os.makedirs(os.path.join(BASE, 'src'), exist_ok=True)
files = {
    'src/HelloHU.as': HELLO_AS,
    'src/SynthViewer.as': SYNTH_AS,
    'build.sh': BUILD_SH,
    'README.md': README,
}
for rel, content in files.items():
    with open(os.path.join(BASE, rel), 'w') as f:
        f.write(content)
os.chmod(os.path.join(BASE, 'build.sh'), 0o755)
print("generated:", ", ".join(files))
