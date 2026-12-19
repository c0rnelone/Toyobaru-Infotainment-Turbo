# Apps — living doc

Current state of app development and installation on the HU: what an "app" is here, the install routes, and the toolchain. Deep dives are the dated notes in this folder (evidence log at the bottom).

## Verified state [V]

### What an "app" is on this HU (structural finding)
- There is **no declarative app registry**. A single AIR process (`AIRPlayer 3.8.0.1520`, x86-64, bespoke 2021 build) launches `Director20FHI-app.xml` as user `ivilinux` under Weston.
- **Director** (SWF v21, ~155 MB; robotlegs + Feathers + Starling) loads the **56 `VIEW_MODE_*.swf` views** in its own process via Loader/ApplicationDomain. GR86 v14 image [V 2026-12-18]: **66 views** (66 swf↔app.xml pairs), `Director20FHI.swf` = 14,780,989 B.
- The apps menu is compiled AS3 with hardcoded Feathers buttons (CarPlay/AndroidAuto active; Starlink/TravelLink disabled; MySubaru hidden), XLIFF texts and ATF icons loaded at runtime.
- **9 unsigned ANEs** give native access (one with `CommandExecution → system()`).
- Implication: adding an HMI app = putting a new SWF/XML into the **LRFS** image (+ optionally touching the compiled menu). There is no "install this loose swf" channel.

### Install routes
- **iAP2/EAP does not install anything** — strict per-build protocol whitelist + broker without write access + updater without an iAP2 hook (verdict in `docs/hardware/README.md` §iAP2; detail in the 2026-12-13 note §4).
- Granular flash today: `Mvup_regist_verup_tsk` registers 13 verup_kinds; the 9 with version report on the real unit include NAVIHVOS/NAVIQRFS/NAVILRFS (NAVI), VCPU core (kind 4, `LOADING_VCP.KWI`) and CLARION audio (kind 8, AUDIO domain → `LOADING_ADP.KWI`). Detection of a rebuilt AUDIO-domain stick reached «update detected» live (OK never pressed).
- First install almost surely rides the updater path [V experiment]; the post-install mechanism was open [GAP] → **designed 2026-12-18** (appdoor v2, see install routes + design note).
- Route onto the reference EU unit: **US v14 cross-flash** — the US v14 CSV covers the EU assy family (`468700481*/485*/489*/490*` → `TG7CMM`) and the version gate passes (`160-980` > `130-680`) [V — PR #55 correction]. The stock zip still can't flash as-is (it ships no `MSOC/TG7CMM/` payload folder), so the vehicle is a **one-field CSV edit** (`TG7CMM`→`TG1CMM`) in a custom package — machinery already built. Detail + post-install risk checklist: `docs/updater/README.md`.
- Commercial accessory-key precedent: composite iPod/iAP2 activation + MSC re-based, installed through the updater (see `docs/hardware/README.md`).
- **Persistent-install channel ("appdoor") — design v2 (2026-12-18)**: `/data` store + `appdoor` daemon + baked launcher view that dynamically loads app SWFs; stick MVP, WiFi later; first custom flash still via the official MSC flow. Design, versioning decision (`TG7CMM140-680`), VM plan and open questions: [2026-12-18-appdoor-persistent-install-design](2026-12-18-appdoor-persistent-install-design.md). **Daemon MVP built and VM-verified (2026-12-18)**: 26/26 host tests + VM E2E (consent/reject/upgrade/SAFE_MODE/power-cut persistence/hot-unplug/flock) on a door-baked image (internal runbook, not versioned). Installer HMI design: [installer-app-design](2026-12-18-appdoor-installer-app-design.md) (`VIEW_MODE_APPDOOR`: anchors A1–A3, stock skeleton, daemon IPC over localhost HTTP; design only). **Bake recipe (2026-12-18)**: the door-baked custom package = rootfs surgery + `rebuild-pkg --mod/--version` + `verify_pkg --crc`; validated end-to-end on a real package (PASS); procedure + source-stability pitfall: [bake-recipe](2026-12-18-appdoor-bake-recipe.md).

### Toolchain (verified end-to-end)
- `amxmlc -swf-version=21` with the free Adobe AIR SDK 32 (`AIRSDK_Compiler.zip` + JDK ≥11) produces SWFs **format-identical to the HU's in <1 s**; no certificates needed. Menu editing via FFDec reusing hidden buttons. Hello-world compiled and run in the VM emulation.
- Offline AIR template + synthetic data viewer (build a view without hardware): `tools/air-template/` (PR #64).
- Engine-data app: **Director surgery (Plan U) verified** — 4-class overwrite, ABC byte-compatible, launch anchor located; deployment phase 3 not executed, bench checklist documented ([engine-app-director-surgery](2026-12-17-engine-app-director-surgery.md), PR #58 merged).

## Open questions [GAP]
- **Base package for the reference unit** — corrected per PR #55: no public zip ships the native EU family (`MSOC/TG7CMM/`) [V], but the base is **not** missing: the **US TG1CMM v14 payload via cross-flash** (one-field CSV edit, gates verified [V]) serves as the build base for custom packages. What is genuinely open is **everything after install**: cross-market risks on EU hardware (STC vehicle-parameter confirm, MET cluster link, tuner DAB vs SXM, units/language) — they close only with the real dump diff — and the verified full dump of the unit itself (safety precondition, execution pending).
- ~~Post-install delivery mechanism for third-party content~~ → designed 2026-12-18 (appdoor v2: [design note](2026-12-18-appdoor-persistent-install-design.md)); execution pending (phase-2 VM prototype).
- APP isolation/lifecycle on this platform (issue #43).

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
- 2026-12-18 [appdoor: bake recipe — door-baked custom package (validated end-to-end)](2026-12-18-appdoor-bake-recipe.md)
