# Appdoor installer app — HMI design (`VIEW_MODE_APPDOOR`)

**2026-12-18. Status: design only — nothing built.** Deep dive of the HMI side of the
appdoor persistent-install channel (design v2 note, §3.7 "Director integration strategy"):
the installer UI, the sha-bound consent dialog, quarantine/safe-mode surfaces, and how the
view gets registered and reached. Grounded entirely in existing RE of the stock native apps.
Convention: **[V]** verified · **[I]** inferred · **[GAP]** no data.

Companion note: [2026-12-18-appdoor-persistent-install-design](2026-12-18-appdoor-persistent-install-design.md)
(daemon/store/transport/versioning; questions Q1–Q9 there). This note adds Q10–Q16 (§10).

## 1. Platform facts used (RE sources)

- **Stock-app RE** (FFDec script exports, internal notes): six stock `VIEW_MODE_*` apps
  (154 classes) decompiled — app skeleton, service lifecycle, text/asset conventions; plus a
  dedicated RE of the stock **apps menu** view (11 classes, hardcoded Feathers buttons).
- **Architecture + surgery notes** (this repo): the 2026-12-13 app-development note (single
  AIRPlayer process; Director loads views via Loader/ApplicationDomain; no declarative app
  registry) and the 2026-12-17 Director-surgery note (**Plan U** — proven offline).
- **Unit image verification (2026-12-18 session, GR86 v14 Linux rootfs, [V]):**
  - `/usr/etc/hmi_contents/` = **66 SWF + 66 app.xml** (strict 1:1 pairs; the 56-view count in
    the 2026-12-13 note is the CP1.5 base).
  - `Director20FHI.swf` = **14,780,989 B**.
  - Every view `app.xml` declares its ANE `extensionID`s (incl. `framework.utils.dltlog`,
    `framework.utils.CommandExecution`, `Stage3DUtilsExtension`, `framework.systemd.SystemdAdapter`).
  - `resource/allWords/<VIEW>/` catalogs are per market tier (`BASE`, `HIGH_MID`, `MS2_TMC`)
    and per language (American English/Spanish/French, Arabic, …).
  - `component_manifests/` contains **no** reference to `hmi_contents` → **views need no PRCM
    manifest entries** [V] (the factory `manifests_db_update.sh` flow stays relevant only for
    PRCM services such as the future telwifi phase).

## 2. What the app is

`VIEW_MODE_APPDOOR` is a **baked view SWF** (part of the custom package, LRFS) providing the
installer UI: package list (installed / staged / quarantine), sha-bound consent, commit
progress and safe-mode state. The user apps it installs live in `/data/apps` (data partition,
not LRFS) — clean separation between door UI and content. A UI mockup was delivered to the
owner (internal, not versioned).

## 3. Access (anchor) options

Mode registration is required **regardless of anchor**: a 3-class Director patch on the
proven Plan U pattern [V] —

1. `ModeStateFactory`: add `modeIDToClassRef["VIEW_MODE_APPDOOR"]` → sacrificed class.
2. Sacrificed class body replaced: a China-market mode never requested on EU units, referenced
   repo-wide only by `ModeStateFactory` and itself; new `MODE_ID = "VIEW_MODE_APPDOOR"`,
   base-view semantics mirroring the apps-menu mode (not a popup).
3. `ApplicationGuideFactory`: add the mode ID to `APPLICATION_LIST`.

The launcher loads each view SWF **by mode ID convention** (`URLRequest(modeID + ".swf")`) —
the class name is irrelevant at runtime [V].

**Re-verification required before baking [V]:** the Director original patched in the
engine-data surgery note measured 14,780,981 B; the v14 unit image carries **14,780,989 B**
(8 B larger — a different file). Re-export the classes from *this* Director, confirm the
sacrificed class is present, redo the patch and the structural checks (§8). → **Q15**.

Anchor options:

- **A2 (recommended) — button inside the stock apps menu.** Natural IA (CarPlay/Android Auto
  tiles are active on EU [V RE]); that menu's buttons are hardcoded in its view classes [V] →
  a 2-class patch (`appsMenu001View` + presenter) via script import — same mechanism as Plan U,
  not yet demonstrated on that SWF [I]. Our button stays always enabled (gating on daemon
  liveness via polling, **not** ServiceContainer). Requires **Q11**.
- **A1 (fallback) — dedicated home tile.** `HomeMenuPresenter` binds 16 main tiles + 3
  sub-menus [V]; a handler change is one line. Caution: the engine-data project already anchors
  on the Driving Statistics tile — if both ship, they need different anchors.
  [GAP: which tile is free and visible on EU — bench.]
- **A3 — reuse an EU-disabled tile** (TravelLink/SXM view SWFs exist [V]); the EU gating
  property is untraced [GAP carried over]; risk: an official TSB may re-enable or alter them.

Complement for any option: the **factory deep-link intent mechanism** — mode requests carry
`optionInfo`, which stock apps read at launch [V] → an intent could open the installer
directly on the staged/quarantine tab.

## 4. App skeleton (stock-pattern replication [V])

```
VIEW_MODE_APPDOOR.as          document class, extends launcher.BaseApplication
context/…Config               robotlegs IConfig; mediatorMap view→presenter
database/scene/…              scene DB {"VIEW_MODE_APPDOOR":{"DEFAULT":"APPDOOR001Scene",…}}
database/transition/…         transition DB
database/layer/…              layer config (layer1, beep, 800x480 design coords)
view/APPDOOR001View…004View   extends framework.screen.BaseScreen
                              lifecycle: create() → show() → hide() → destroy() (+stateUpdate)
view/…Design / DesignOption_MS2   coords + ATF assets; market variants in the Design layer
presenter/APPDOOR00xPresenter StarlingMediator; initialize/destroy with strict teardown order
resource/allWords/VIEW_MODE_APPDOOR/MS2_TMC/…   own XLIFF catalogs (en + es)
resource/design/VIEW_MODE_APPDOOR/…             ATF assets (icons; owner-proposed turbo badge)
```

- SWF metadata mirrors stock: `width=1080 height=1192 frameRate=60 backgroundColor=#ffffff` [V];
  design coordinates are 800x480 [V].
- Screen naming convention `<MODULE>###` (APPDOOR001…) with `_MS2` design-option suffixes [V].
- Presenter teardown order is strict in stock apps (listeners → stop → finalize →
  destroyInstance) [V] — replicated to avoid leaks when the view unloads.
- Text **always** via allWords catalog IDs (never inline strings) [V]; our own package, tier
  MS2_TMC, languages en + es (stock catalogs include American Spanish [V]; a European Spanish
  catalog would be our own).
- Button beeps go through the `BeepSvc` service (stock pattern [V]); driving guard via
  `lockoutManager.functionEnabled` on focus loss [V].
- Optional last-screen persistence: the `StoreHmiScreenId` service pattern [V] (no files).
- Logging: declare `framework.utils.dltlog` in our app.xml → DLT logs like stock apps [V ANE
  exists; use [I]] — key for bench/VM debuggability. `Stage3DUtilsExtension` for Starling.
- Toolchain: `amxmlc -swf-version=21` (AIR SDK 32) — ABC major 46 / minor 16 identical to the
  factory SWFs [V]; a compilable registered-view skeleton pattern exists (engine-data
  scaffolding, internal notes).

## 5. IPC with the daemon (instead of ServiceContainer)

Stock apps consume factory services through the ServiceContainer ANE (`getInstance →
initialize → status listener → subscribe → start → ACTIVE → read properties → strict
teardown` [V]). The installer has **no factory service**: it talks to the appdoor daemon over
**localhost HTTP** (design v2 §3.3):

- `GET /state` → manifest + staging[] + inbox[] + safe_mode + quota (view repaints on ~2 s
  polling — same subscribe/event shape as ServiceStatus, but local).
- `POST /consent {pkg, sha256}` → atomic commit; `POST /discard {pkg}` → quarantine/dismiss.
- `GET /log?tail` (optional on-screen debugging).

Transport risk **[GAP/Q16]**: AIR 3.8 `URLLoader` from a Loader-loaded view — localhost
sandbox policy unproven; sandbox errors surface pre-render [I] → testable headless in the VM
before any bench. Fallback: the `CommandExecution` ANE (`system()`, declared in stock app.xml
[V]) reading the store directly (less elegant). The `SystemdAdapter` ANE (exists [V]) could
expose `appdoor.service` status — optional.

## 6. Scenes ↔ mockup mapping

- **APPDOOR001 — list** (mockup screen 2): rows with INSTALLED/STAGED/QUARANTINE chips, size,
  truncated sha, `/data/apps` quota bar; buttons Install / Open / Discard.
  "Open" = launch an installed app via `loadBytes(entry, allowCodeImport=true)` in a child
  ApplicationDomain (**Q2 hard gate**; `launching.json` breadcrumb + failure counter →
  quarantine, design v2 §3.4). If Q2 fails on the bench: P1 ships without "Open"
  (install-only), or the bind-mount fallback (design v2 §3.4 option B).
- **APPDOOR002 — consent** (mockup screen 3): FOTA-style minimal confirmation popup mold [V];
  shows id, version, size, origin (USB slot / WiFi phase 4), signature status, full sha256 →
  `POST /consent`.
- **APPDOOR003 — progress**: polls until COMMITTED/REJECTED; completion beep via BeepSvc.
- **APPDOOR004 — quarantine / SAFE_MODE**: list + dismiss; banner when `state/SAFE_MODE`
  exists (stick sentinel `DISABLE_ALL`, design v2 §3.5).

## 7. Bake / packaging

- `hmi_contents/`: `VIEW_MODE_APPDOOR.swf` + `VIEW_MODE_APPDOOR-app.xml` (id `VIEW.MODE.APPDOOR`,
  filename `VIEW_MODE_APPDOOR`, extensions: dltlog, Stage3DUtils, CommandExecution if needed)
  + allWords MS2_TMC (en/es) + design ATF — 1:1 swf↔xml like all 66 stock pairs [V].
- Patched `Director20FHI.swf` (Plan U 3 classes + anchor if A1) + `HASHLISTEX` CRC recomputation
  for changed/added entries (rebuild pipeline proven).
- [GAP carried over] boot integrity check over `hmi_contents` beyond the updater HASHLISTEX — bench.
- Package version: `TG7CMM140-680` (owner decision, design v2 §4); LRFS `msoc_ver` untouched (Q9 decoupling).

## 8. Offline verification (Plan U discipline [V])

1. FFDec script export of the v14 Director → confirm the patch-target classes.
2. Patch N classes → script import → re-export → **global diff = exactly those N classes**.
3. Tag dump: only the DoABC2 tag length changes; ATF/XML/fonts byte-identical.
4. Header FWS v21 + u32 length == on-disk size; ABC payload prefix byte-identical to factory
   (`merged`, major 46 / minor 16).
5. Semantic round-trip of the patched classes.

## 9. VM / bench verification

- **VM** (no HMI rendering on the current lab host): compile the SWF, patch the Director,
  structural checks (§8), and the headless `URLLoader`→localhost sandbox test (Q16).
  No render/touch.
- **Bench**: mode launch through the anchor; tile/menu visibility on the EU unit (Q10);
  apps-menu surgery rendering; consent E2E with the real daemon; DLT logs via dltlog;
  battery/E2E.

## 10. New open questions (add to design v2 §6)

- **Q10** (bench): apps menu reachable/tappable on EU? (CarPlay/AA active → likely [I]).
- **Q11** (VM/bench): is `Director.getInstance().requestMode(...)` reachable from a
  Loader-loaded view? The engine-data skeleton compiles against framework/Director APIs
  [I high]; the stock apps menu navigates via service calls (external modes) [V] — internal
  `requestMode` from a view is undemonstrated.
- **Q12** (offline): free allWords ID block for the new app (scan used ranges across the 66
  catalogs; the apps menu uses 240-10001…240T-10007, FOTA 220-000xx).
- **Q15** (offline): Plan U against the v14 Director (8 B size difference vs the patched original).
- **Q16** (VM): `URLLoader` localhost sandbox from a view (fallback: CommandExecution/system()).

## 11. Open decisions (owner)

1. Anchor: **A2** (apps-menu button, recommended) vs A1 (dedicated tile; possible conflict with
   the engine-data anchor) vs A3 (EU-disabled tile).
2. Ship "Open" for installed apps in P1 (gated on bench Q2) or defer to P2 (install-only P1).
3. allWords languages: en + es (European Spanish = our own catalog).
4. Turbo-badge logo (owner proposal) as tile/button + header icon: own ATF assets.