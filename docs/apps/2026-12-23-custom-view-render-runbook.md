# Custom HMI view — render runbook (center display)

**Status:** workflow consolidated 2026-12-23 from a live VM session plus the existing app docs and
tools. Marks: **[V]** verified, **[I]** inferred, **[GAP]** open.

The repeatable path to make a custom AIR view paint on the center display (CID), in the VM bench and
— with a re-flash — on the unit. This note exists because the same steps were re-derived more than
once. The pieces already live in `tools/` and the dated notes linked at the bottom, so this runbook
ties them together instead of repeating them. Read it before building another view.

## The one rule that bites

**A compiled SWF placed in `hmi_contents` is inert until it is registered in the Director *and*
something requests its mode.** [V]

Dropping `<MODE_ID>.swf` + `<MODE_ID>-app.xml` into `/usr/etc/hmi_contents/` and rebooting is **not**
enough. `requestMode` answers `requested`, but the Director has no mode entry for it, so the screen
stays on Home. [V — 2026-12-23 session: a gauge view placed with its descriptor, persisted across a
guest reboot, still showed Home.] Registration is the Plan U patch to `Director20FHI.swf` (step 3
below). This is the step that was skipped and re-learned.

## Pipeline

| # | Step | Do it with | Detail |
|---|------|-----------|--------|
| 1 | Build the view SWF | `tools/air-template/` (amxmlc, AIR SDK 32, `-swf-version=21`) | Document class `extends launcher.BaseApplication`, ctor `super(<App>ApplicationConfig.getInstance(), <App>ContextConfig)` [V from `re/VIEW_MODE_VEHICLE_INFO`]. For vehicle data, mirror the engine-app scaffolding. |
| 2 | Place the pair in the guest / image | VM: `tools/vm-emulation/xfer_to_guest.py <src> <dst>` · unit: LRFS image | `hmi_contents/<MODE_ID>.swf` + `<MODE_ID>-app.xml`, strict 1:1 [V]. The guest has no network → serial base64. Files persist across a guest reboot (root ext4) [V]. |
| 3 | **Register** the mode (Plan U) | FFDec `-importScript` on `Director20FHI.swf` | 4-class patch — **the make-or-break step** [V — `2026-12-17-engine-app-director-surgery`]. |
| 4 | Anchor it (what the user taps) | `HomeMenuPresenter` tile / apps-menu button · VM: guest `firmware-hmi.py` publishes the shortcut catalog | [V — `2026-12-21-app-placement-and-launch-anchors`, `tools/vm-emulation` README]. |
| 5 | Launch | `Director.requestMode(MODE_ID)` → loads `<MODE_ID>.swf` by convention | [V]. |

### Step 3 detail — Plan U registration [V]

FFDec's CLI `-importScript` only replaces existing script packs (it cannot add a class), so
registration overwrites a sacrificial, EU-dead class and keeps its name. The class name is irrelevant
at runtime because the Director loads each view by mode ID. Four classes in `Director20FHI.swf`:

- `director.mode.ModeStateFactory`: `modeIDToClassRef["<MODE_ID>"] = <SacrificedClass>;`
- `<SacrificedClass>`: body replaced with the mode state (`MODE_ID`, `CONTENT_KIND`, `MODE_SET`,
  `DISPLAYABLE_AREA`, …) — mirror a base view such as `ViewModeApps`.
- `launcher.ApplicationGuideFactory`: add `"<MODE_ID>"` to `APPLICATION_LIST`.
- `presenter.home.HomeMenuPresenter`: the anchor handler pushes
  `ModeRequestInfo("ModeOn", "<MODE_ID>", "VIEW_DEFAULT")`.

Verify the patched Director with the four checks in the surgery doc (§4) before treating it as good.

## In the VM bench (no hardware)

1. Boot the bench: `python tools/vm-emulation/firmware_vm.py run <bench>` (or the CID-standalone
   launcher). Home paints; the stock views open. [V]
2. **Sanity-check the path first**: open a stock view (e.g. `VIEW_MODE_VEHICLE_INFO`) via
   `requestMode` — it paints, proving Director + display + screendump are healthy before blaming the
   custom view. [V — 2026-12-23]
3. Push the view + descriptor (step 2), register the mode in the Director (step 3 — needs the patched
   `Director20FHI.swf` in the image), anchor it (step 4), then `requestMode` + screendump. [V]
4. Home tiles / shortcuts in the VM come from the guest service
   `tools/vm-emulation/guest/firmware-hmi.py` (ShortcutService `NotifyButtonList`); the demo tiles
   added by the surgery live in its `appdoor_tiles` table. [V — 2026-12-23 + vm-emulation README]

## Failure modes — do not re-derive these

- **Loose SWF + app.xml, no Plan U registration → inert (stays on Home).** The number-one repeat. [V]
- **Wrong document-class contract.** Stock views are `launcher.BaseApplication`; follow the
  air-template / engine-app scaffolding rather than a bare display object. [V from the RE notes; the
  bare-object case was not isolated from the missing registration in the 2026-12-23 session — [I]]
- **The guest has no network.** File transfer is serial base64 (`xfer_to_guest.py`), not scp/curl. [V]
- **Linking the Director framework SWC.** `amxmlc -compiler.external-library-path+=<framework.swc>` —
  the `+=` is load-bearing. Without it the compiler embeds `flash.*`/`avmplus` classes and the view
  silently fails to render (class-identity collision with the Director runtime). [V — appdoor build
  note]

## Where everything lives

- Placement models, anchors, and the "registered + requested" rule:
  [`2026-12-21-app-placement-and-launch-anchors.md`](2026-12-21-app-placement-and-launch-anchors.md)
- Plan U registration (the 4-class Director patch) and its verification:
  [`2026-12-17-engine-app-director-surgery.md`](2026-12-17-engine-app-director-surgery.md)
- Offline build template + synthetic data viewer:
  [`../../tools/air-template/`](../../tools/air-template/)
- VM bench, guest file transfer, bench HMI service:
  [`../../tools/vm-emulation/`](../../tools/vm-emulation/) (README, `xfer_to_guest.py`,
  `guest/firmware-hmi.py`)
- View RE pattern (BaseApplication contract, screens, services):
  [`re/VIEW_MODE_VEHICLE_INFO.md`](re/VIEW_MODE_VEHICLE_INFO.md)