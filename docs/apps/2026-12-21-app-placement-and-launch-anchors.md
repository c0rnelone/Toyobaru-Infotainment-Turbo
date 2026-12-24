# App placement and launch anchors

How applications are placed on this head unit and how the user reaches them. There is no
declarative app registry and no "install this loose SWF" channel: placement follows one of two
models, and a compiled SWF stays inert until it is registered **and** something requests its mode.

## The two placement models

### Director view (factory model)

- A view is `hmi_contents/<MODE_ID>.swf` + `<MODE_ID>-app.xml` (strict 1:1 pairs) inside LRFS — the
  rootfs half that the updater rewrites. The GR86 v14 image carries 66 such pairs.
- Director loads a view by mode-ID convention, `URLRequest(modeID + ".swf")`, so the class name
  inside the SWF is irrelevant at runtime.
- A view is reachable only after it is registered in `Director20FHI.swf` (the Plan U patch:
  `ModeStateFactory.modeIDToClassRef`, a sacrificed class body, and
  `ApplicationGuideFactory.APPLICATION_LIST`).
- Views are baked into the image; there is no runtime install. Changing one later means re-flash, or
  the symlink scheme below.
- Factory views, the engine-data app, and the appdoor installer itself (`VIEW_MODE_APPDOOR`) are all
  Director views.

### appdoor app (persistent-install model)

- An appdoor app lives in `/data/apps/active/<app-id>/<version-sha8>/`, on the data partition (vdd),
  which the updater does not rewrite.
- The `appdoor` daemon (static C, consent-gated commits, anti-bootloop safe mode, flock single
  instance) installs it from a USB stick (`APPDOOR/apps/<pkg>/`).
- It is launched by the installer's "Open" action via `Loader.loadBytes(entry, allowCodeImport=true)`
  in a child ApplicationDomain, under the contract `IAppdoorModule { init(ctx); dispose() }`.
- appdoor apps are not Director views: they need no Plan U registration, but they need a launcher
  that can `loadBytes` them. The `loadBytes` sandbox behaviour is unproven (open question Q2); until
  it is confirmed, such apps can be installed but not opened.

### The installer straddles both

`VIEW_MODE_APPDOOR` is a Director view (baked, registered, anchored) whose job is to manage appdoor
apps — list / consent / commit over localhost HTTP to the daemon, and open them via `loadBytes`. The
door UI lives in LRFS; door content lives in `/data`.

## Launch and usage paths

| What | Lives in | Launched by | Prerequisite |
|---|---|---|---|
| Director view (factory / engine app / installer) | `hmi_contents` (LRFS) | `Director.requestMode(modeID)` → loads `modeID.swf` | Plan U registration + an anchor |
| appdoor app | `/data/apps` (persistent) | installer "Open" → `loadBytes` child AppDomain | Q2 (loadBytes sandbox) |
| Apps-menu entry | `VIEW_MODE_APPS.swf` | button `triggered` → service call / `requestMode` | apps-menu patch |

## Anchors — what the user taps to request a mode

Mode registration is required regardless of anchor; the anchor only decides *which control requests
the mode*.

### Home tile (`HomeMenuPresenter`)

The home binds 16 main tiles (`viewScreen.buttons[0..15]`) plus three sub-menus
(`menuButtonsCarSetting1/2`, `menuButtonsVehicleControl`). Pointing a tile at a mode is a one-line
handler change: `Director.getInstance().requestMode("ModeOn", MODE_ID, "VIEW_DEFAULT")`.

- Only the main tiles are painted; the sub-menu buttons are not reachable from the home as shipped.
- Driving Statistics (`menuButtonsCarSetting2[1]`) is reserved for the engine-data app; a second app
  must not share the anchor.
- A short synthesized tap (~0.08 s) triggers a tile; a long hold (0.4–0.5 s) only focuses it.

### Apps-menu button (`VIEW_MODE_APPS.swf`)

The apps-menu view (`appsMenu001View`) hardcodes six Feathers buttons: `s1Close`, `s2Starlink`
(disabled), `s5TravelLink`, `s6AppleCarplay`, `s7AndroidAuto`, `s8MySubaru` (hidden). Slots `s3` and
`s4` do not exist, leaving two free positions in the layout. `appsMenu001Presenter` wires each
button's `triggered` to an external service (CarPlay `RequestMenu`, AndroidAuto `InvokeApplication`,
TravelLink `ChangeViewMode`, MySubaru `ShowMySbrMenu`); Starlink is vestigial (disabled, empty
handler, no service instance).

Adding an installer entry is a two-class patch (view + presenter): enable a dead slot or fill a free
one, and have its handler call `Director.requestMode(VIEW_MODE_APPDOOR)` instead of a service.
Whether `requestMode` works from a Loader-loaded view is unproven (open question Q11), although both
the home and the apps menu are Director views.

### EU-disabled tile (alternative)

TravelLink/SXM view SWFs exist but are disabled on EU units; the gating property is untraced, and an
official update may re-enable or alter them.

## Updating the installer without reflashing

The installer is a Director view, so a naive update means re-flash. The planned scheme keeps a baked
baseline in LRFS as fallback and puts the live copy in the persistent half (`/data/apps/active/...`),
with the daemon maintaining `hmi_contents/VIEW_MODE_APPDOOR.swf` as a symlink to it. A broken live
copy is recovered by removing the symlink, which falls back to the baked baseline. The first install
is headless (stick + `.approve` consent file); later updates self-consent from the installer UI. Two
behaviours must be confirmed before trusting a real unit: whether Director follows the symlink when
loading the view, and whether boot validates `hmi_contents` integrity (HASHLISTEX) and flags the
change.

## Open questions

- **Q2** — `loadBytes` + `allowCodeImport` from the installer: appdoor apps cannot be opened until
  this is proven. Fallback: bind-mount (design v2 §3.4 option B) or ship install-only.
- **Q11** — internal `requestMode` from a Loader-loaded view (home-tile and apps-menu handlers).
- Symlink-follow by Director, and the HASHLISTEX boot check (updating the installer).
- The signing keypair used for stick packages was lost; new signed packages need a fresh keypair and
  a public-key refresh in the bake image.