# Apps — living doc

Current state of app development and installation on the HU: what an "app" is here, the install routes, and the toolchain. Deep dives are the dated notes in this folder (evidence log at the bottom).

## Verified state [V]

### What an "app" is on this HU (structural finding)
- There is **no declarative app registry**. A single AIR process (`AIRPlayer 3.8.0.1520`, x86-64, bespoke 2021 build) launches `Director20FHI-app.xml` as user `ivilinux` under Weston.
- **Director** (SWF v21, ~155 MB; robotlegs + Feathers + Starling) loads the **56 `VIEW_MODE_*.swf` views** in its own process via Loader/ApplicationDomain. GR86 v14 image [V 2026-12-18]: **66 views** (66 swf↔app.xml pairs), `Director20FHI.swf` = 14,780,989 B.
- The apps menu is compiled AS3 with hardcoded Feathers buttons (CarPlay/AndroidAuto active; Starlink/TravelLink disabled; MySubaru hidden), XLIFF texts and ATF icons loaded at runtime.
- **9 unsigned ANEs** give native access (one with `CommandExecution → system()`).
- Implication: adding an HMI app = putting a new SWF/XML into the **LRFS** image (+ optionally touching the compiled menu). There is no "install this loose swf" channel.

### Home menu tiles and icons
- App tiles on the home screen are `HomeMenuButton`s backed by native button entries (`func_id`, `name[32]`, `type`, `icon`, flags); the native icon field is `icon`. [V]
- Tile icons resolve from a fixed factory atlas via `iconKind` (`Home_SwIcon_<Name>_nml/_exe/_dis`): stock 1–33, shortcuts 100–146. **No custom per-app bitmaps** — the entry carries only an integer icon index. [V]
- Tile labels come from `type`: types 103/115/116/120 and default (200+) use the entry's custom `name`; 100–146 use fixed factory strings. A `type=200` tile with a custom name rendered on the home. [V]
- Tiles are published via the shortcut service `NotifyButtonList`; capacity `BUTTON_MAX_ON_MENU` (18→24), 8 tiles/page. Detail: [home menu tiles & icons](2026-12-22-home-menu-tiles-and-icons.md).

### Install routes
- **iAP2/EAP does not install anything** — strict per-build protocol whitelist + broker without write access + updater without an iAP2 hook (verdict in `docs/hardware/README.md` §iAP2; detail in the 2026-12-13 note §4).
- Granular flash today: `Mvup_regist_verup_tsk` registers 13 verup_kinds; the 9 with version report on the real unit include NAVIHVOS/NAVIQRFS/NAVILRFS (NAVI), VCPU core (kind 4, `LOADING_VCP.KWI`) and CLARION audio (kind 8, AUDIO domain → `LOADING_ADP.KWI`). Detection of a rebuilt AUDIO-domain stick reached «update detected» live (OK never pressed).
- First install almost surely rides the updater path [V experiment]; the post-install mechanism was open [GAP] → **designed 2026-12-18** (appdoor v2, see install routes + design note).
- The four US archives omit the EU-family payload directory. The static CSV and version comparisons provide no hardware installation or restore evidence for the reference EU unit.
- Commercial accessory-key precedent: composite iPod/iAP2 activation + MSC re-based, installed through the updater (see `docs/hardware/README.md`).
- **Persistent installer:** design and offline studies are in the dated notes. **The full install pipeline (stage → consent → commit → manifest) ran end-to-end through the installer view against a running daemon in the VM** — see the 2026-12-23 worked example. OPEN (launching an already-installed app) is not yet implemented; four UI/state issues (upgrade-success reported early, SAFE_MODE banner not gating installs, "connected" meaning store-present rather than daemon-live, a rejected consent leaving the dialog stuck) are documented there. [V]
- **No-reflash live install verified in the VM:** an appdoor install into the live rootfs (daemon + service + view + 30 AllWords) persists across a power cycle and the daemon autostarts — no reflash needed. [V — see the 2026-12-24 no-reflash note](2026-12-24-noreflash-live-install.md)

### Toolchain (verified end-to-end)
- `amxmlc -swf-version=21` with the free Adobe AIR SDK 32 (`AIRSDK_Compiler.zip` + JDK ≥11) produces SWFs **format-identical to the HU's in <1 s**; no certificates needed. Menu editing via FFDec reusing hidden buttons. Hello-world compiled and run in the VM emulation.
- Offline AIR template + synthetic data viewer (build a view without hardware): `tools/air-template/` (PR #64).
- Engine-data app: **Director surgery (Plan U) verified** — 4-class overwrite, ABC byte-compatible, launch anchor located; deployment phase 3 not executed, bench checklist documented ([engine-app-director-surgery](2026-12-17-engine-app-director-surgery.md), PR #58 merged).
- **A registered custom view still needs `-compiler.keep-as3-metadata+=Inject,PostConstruct,PreDestroy` at build time**, or robotlegs injection fails at startup (uncaught `TypeError #1009` inside `BaseApplication.startLauncher`, silently recovered to Home — no on-screen error). With the flag, a custom view renders end-to-end in the VM. [V — see the 2026-12-23 worked example]
- **Localization (AllWords):** a view's config exposes `allWordsClass`; `AllWordsManager` loads one per-locale XLIFF file (`trans-unit resname="KEY" > source`, `<header/>` required) named by the app's current system locale. A language change reloads every open app, so a view needs no locale-change listener. Verified rendering in English and Spanish from a 30-file catalog. [V — see the 2026-12-23 worked example]
- End-to-end **custom-view render runbook** — build → place → register (Plan U) → anchor → launch for a `VIEW_MODE_*` view, with the VM workflow and failure modes; a loose SWF/descriptor pair stays inert until it is registered in `Director20FHI.swf` ([custom-view render runbook](2026-12-23-custom-view-render-runbook.md)).

## Open questions [GAP]
- The four inspected US archives omit the EU reference-unit payload. Cross-market operation and recovery remain unverified.
- Reproduction of the reported installer VM results from this checkout [GAP].
- APP isolation/lifecycle on this platform (issue #43).
- OPEN (loading an installed app's bytecode from the installer view) is not implemented, independent of whether the load path is reachable from a Director-loaded view at all.
- Right-to-left (Arabic, Hebrew) and CJK/Thai AllWords catalogs are shipped but unverified for shaping, glyph fallback and layout width.

## Tools
- `tools/air-template/` — offline AIR template + synthetic data viewer (PR #64).
- VM emulation for running compiled views without hardware: `tools/vm-emulation/` (see `docs/architecture/README.md`).
- **Stock app RE reference** — per-app docs of the 65 factory `VIEW_MODE_*` apps (structure, services, screens, launch mechanics): `docs/apps/re/` (in progress, draft PR).

## Evidence log
- 2026-12-13 [app development & installation — state of the art](2026-12-13-app-development-and-installation.md)
- 2026-12-18 [stock app RE — per-app reference](re/README.md) (draft, in progress)
- 2026-12-17 [engine app: Director surgery](2026-12-17-engine-app-director-surgery.md)
- 2026-12-18 [appdoor: persistent-install design v2](2026-12-18-appdoor-persistent-install-design.md)
- 2026-12-18 [appdoor: installer app — HMI design (VIEW_MODE_APPDOOR)](2026-12-18-appdoor-installer-app-design.md)
- 2026-12-18 [appdoor: bake recipe — door-baked custom package (offline package checks)](2026-12-18-appdoor-bake-recipe.md)
- 2026-12-22 [home menu tiles & icons — tile model, factory icon atlas, label resolution](2026-12-22-home-menu-tiles-and-icons.md)
- 2026-12-21 [app placement & launch anchors — Director view LRFS vs appdoor `/data`, Home-tile + apps-menu anchors](2026-12-21-app-placement-and-launch-anchors.md)
- 2026-12-23 [appdoor worked example — render root cause (AS3 metadata), AllWords localization mechanism, install-flow E2E in the VM](2026-12-23-appdoor-worked-example.md)
- 2026-12-23 [custom-view render runbook — build → place → register (Plan U) → anchor → launch](2026-12-23-custom-view-render-runbook.md)
- 2026-12-24 [appdoor — no-reflash live install (VM verification)](2026-12-24-noreflash-live-install.md)
