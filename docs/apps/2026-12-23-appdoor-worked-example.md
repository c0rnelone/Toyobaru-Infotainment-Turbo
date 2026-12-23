# Appdoor worked example — render fix, localization, install E2E

| | |
|---|---|
| Unit | GR86 v14 reference image, CID VM bench (no hardware) |
| Date | 2026-12-23 |
| Status | Custom-view render **verified end-to-end**; AllWords localization mechanism **verified**; appdoor install flow **verified in the VM**, OPEN not yet implemented |
| Related | [appdoor: persistent-install design v2](2026-12-18-appdoor-persistent-install-design.md) · [appdoor: installer app HMI design](2026-12-18-appdoor-installer-app-design.md) · [appdoor: bake recipe](2026-12-18-appdoor-bake-recipe.md) |
| Sources | VM session DLT capture (`2MDI` context), build/host checks, daemon log, screen captures |

Marks: **[V]** verified, **[I]** inference, **[GAP]** no evidence yet.

This note closes three items that were open or design-only in the linked notes above: it
pins down why a correctly-registered custom view still failed to render, documents the
localization mechanism a view relies on, and records the first VM run of the full appdoor
install pipeline through a view instead of a bare daemon test.

## 1. Render root cause: AS3 metadata stripped by the build

A `VIEW_MODE_APPDOOR` custom view, already registered in the Director (mode-ID + sacrificed
class + application-list entry — the Plan U pattern described in the installer HMI design
note), still bounced back to Home about two seconds after `requestMode`. [V]

DLT capture (`2MDI` context, the Director's own log) across two reproductions: [V]

```
Director.requestMode() : ModeOn VIEW_MODE_APPDOOR [] []
ApplicationLauncher.loadStartApplication() loadApp:VIEW_MODE_APPDOOR
ApplicationLauncher.loadCompleteHandler appName:VIEW_MODE_APPDOOR
VIEW_MODE_APPDOOR state change : null ---> [object StatePrepared]
AllWords load Failure
VIEW_MODE_APPDOOR state change : [object StatePrepared] ---> [object StateActive]
BaseApplicaton.startLauncher
DirectorError kind:3 app:null message:TypeError: Error #1009      [error]
DirectorErrorHandling.setError() Recovery processing RequestDefaultMode.
```

Compared against a healthy stock view (`VIEW_MODE_VEHICLE_INFO`), which logs
`start VIEW_MODE_VEHICLE_INFO` followed by `StateCompleteInitialTransition` right after
`startLauncher`. The custom view never reaches `start` — it dies inside `startLauncher`,
which the Director treats as app-side failure and routes to its default-mode recovery
(back to Home). [V]

**Root cause:** the build stripped the AS3 metadata the view's robotlegs wiring depends on.
`amxmlc` without `-compiler.keep-as3-metadata` drops `[Inject]`/`[PostConstruct]`/
`[PreDestroy]` annotations from the compiled SWF — they are not part of the AVM2
bytecode's normal semantics, so the compiler is free to discard them unless told to keep
them. [V — a byte count of the literal `Inject` string was 0 in the custom SWF against 32
in the pristine Director (`PostConstruct` ×4, `PreDestroy` ×4), while the view's own source
declares `[Inject]` twice: the mediator-map wiring in the context config and the view
injection in the presenter]

Without the metadata, robotlegs has nothing to act on at startup: the mediator map is never
populated, so the `mediatorMap.map(...)` call inside `BaseApplication.startLauncher` throws
an uncaught `TypeError: Error #1009` (call on a null reference). The Director's error
handler (`DirectorErrorHandling.setError`, kind 3) treats this as an unrecoverable app
error and requests the default mode, which is how the view lands back on Home with no
on-screen error. [V — inferred from the log sequence and the source's two `[Inject]` sites;
no AS3 stack trace is available because the release AIRPlayer discards `trace()` output and
writes no `/tmp/air.log`]

The same build script (no `-compiler.external-library-path`/metadata handling beyond the
defaults) was used for the earlier engine-data app; its source also declares `[Inject]`
twice with no keep-as3-metadata flag in its build script. The same failure is latent there
but was never exercised at runtime before now, so it carries the same mark as an inference
until tested. [I]

**Fix:**

```
amxmlc -swf-version=21 -compiler.keep-as3-metadata+=Inject,PostConstruct,PreDestroy ...
```

Verify before pushing: the fixed SWF's `Inject` byte-string count must be non-zero (it was
2× after the fix, matching the two source sites). On deploy, success is
`start VIEW_MODE_APPDOOR` followed by `StateCompleteInitialTransition` in the DLT log and a
screen capture that is not Home. [V — reproduced after the fix]

This completes the render pipeline already documented for custom views elsewhere in this
folder: build → place the SWF/descriptor pair → register the mode in the Director → anchor
it → `requestMode`. The step this note adds is that **the build itself must keep AS3
metadata**, or a correctly placed and registered view still fails — silently, with no
on-screen error — at the robotlegs injection step inside `startLauncher`.

## 2. AllWords: how a view localizes

`AllWords load Failure` appears in the log above, before the crash, for an unrelated
reason: the view's localization files had not yet been copied to the guest at that point in
the session. Once deployed, English and Spanish were verified rendering; this is the
localization mechanism, decompiled from the stock `BaseApplication`/`AllWordsManager`
classes and confirmed by a working deploy. [V]

**Access pattern:**
- A view's config class exposes `allWordsClass`, an `IAllWordsCreator`. `BaseApplication`'s
  `resourceLoadStart()` instantiates it and calls `allWordsManager.loadAllwords(cb)`. [V]
- `SceneTransitionFacade` and `ScreenFactory` read the same `allWordsClass` singleton and set
  `screen.allWords` before `screen.create()`, so every screen and presenter reaches its
  strings through `allWords.getString("KEY")` (views directly, presenters via
  `_view.allWords.getString(...)`). [V]
- `addAllWordsFile(locale, path, ...)` registers one XLIFF file per locale; files are keyed
  by path, so more than one locale code can point at the same file. `loadAllwords` loads only
  the file for the *current* locale, not the whole catalog. [V]
- A missing file resolves the load callback with failure (handled); a malformed file would
  likely stall the shared load queue instead of failing cleanly, so any hand-edited catalog
  should be validated before deploy. [V file-missing case / I malformed case]
- `getString` returns `null` for an unknown key inside a loaded file, and `""` if the file
  itself failed to load — a view with no on-screen labels, rather than a crash, is the
  symptom of a missing or unreachable catalog. [V]

**XLIFF schema** (`fl.lang.Locale`): [V]

```xml
<?xml version="1.0" encoding="UTF-8"?>
<xliff version="1.0"><file datatype="plaintext" original="<AppName>">
<header/>
<body>
<trans-unit resname="KEY"><source>text</source></trans-unit>
</body></file></xliff>
```

`<header/>` is required even though it carries no content — the parser expects `<body>` to
be the *second* child of `<file>`. `resname` is the key; only the first text node of
`<source>` is read. No comment or DOCTYPE may precede `<xliff>`. The schema has no
direction marker, so right-to-left text is stored in logical order (the renderer, not the
file, is responsible for shaping). [V]

**Locale selection and language changes:** the current locale comes from the car's
system-language service (`SystemLanguage`/SINF on the native side), not from anything the
view controls. A language change makes the Director run
`clearActiveContents → ApplicationLauncher.deleteApplicationAll()`, reloading every open
app — so a view needs **no** language-change listener of its own; it simply reloads with the
new locale already selected, the same as every stock view. [V]

**Verified render:** the appdoor installer view ships 30 per-locale XLIFF files (the
underlying 35 locale codes collapse to 30 distinct files, several locale codes sharing one
file — e.g. the English variants). English and Spanish were deployed and rendered correctly
in the VM, including the consent dialog's CONFIRM/CANCEL buttons and the footer's daemon-
status line; a direct file swap (copying the Spanish catalog over the English one without
changing the system locale) was also used as a quick glyph/width check and rendered
correctly, independent of the real locale-selection path. [V] The remaining 28 language
files — including right-to-left (Arabic, Hebrew) and CJK/Thai scripts, which this view
renders with a classic Starling `TextField` rather than the stock FTE/bidi renderer used
elsewhere in the firmware — are unverified for shaping, glyph fallback and layout width.
[GAP]

## 3. Appdoor install flow — first run through a view, in the VM

The daemon and store half of appdoor (ingest → stage → consent → commit → manifest) had
previously only been proven through its own test suite and direct daemon invocation (see
the bake-recipe and persistent-install-design notes). This session ran the same pipeline
for the first time end-to-end through the installer view: list → consent dialog → progress
→ commit → list refresh, against a running daemon, in the VM. [V]

Two setup changes were needed before anything would install on this guest — neither is a
code defect, both reflect bench/VM environment choices that need revisiting before a real
unit:

- The daemon's default free-space reserve (256 MB) exceeded the VM guest's entire `/data`
  partition (roughly 240 MB free); lowering the reserve was required for any package to
  pass the space check. [V]
- The store directory was root-owned after daemon startup, so the HMI process (which runs
  as a low-privilege account, not root) could not write its consent-approval files; the
  daemon has to run as that same low-privilege account and the store has to be owned by it,
  matching how the shipped service unit is meant to run. [V]

With both addressed, the full pipeline (stage → list → consent → confirm → commit → active,
with footer counts updating at each step) completed successfully, including an upgrade of
an already-active package to a new version. [V]

**OPEN is not implemented.** The installer's "launch an already-installed app" action
(loading the app's bytecode into a child application domain) was not exercised — it is not
yet coded, independent of the open question (elsewhere in this folder) of whether that load
path is reachable at all from a Director-loaded view. [GAP]

**Observed UI/state issues** (mechanism-level, reproduced in the VM):

- An upgrade can report success ("installed") on screen before the daemon has actually
  committed it, if the daemon is not running at the moment the user confirms; the dialog
  then closes on its own while the previously active version is still the one actually
  installed and the approval is still pending. [V]
- The SAFE_MODE indicator is a banner only — it does not gate the install action. With the
  safe-mode flag set, install and confirm still worked and the daemon still committed the
  package. [V]
- The "daemon: connected" status reflects the presence of the store on disk, not a live
  daemon process — the footer can claim a connection with no daemon running. [V]
- Rejecting a consent (approval content not matching the staged package's hash) is reported
  correctly in the daemon's own log, but the view's progress dialog does not reflect it: it
  stays on "waiting for daemon commit" until the user backs out manually. [V]

None of the above are access-control or isolation findings — the daemon's hash-bound
consent check itself behaves correctly in all four cases (it still only commits the content
whose hash was actually approved); the issues are all in how the view surfaces daemon state
to the user.

## Evidence log addendum

This note is linked from the [apps living doc](README.md) and supersedes the "unproven"
status for custom-view rendering and for a daemon-through-view install run noted in the
design/bake notes above; it does not change the still-open questions there about whether
`requestMode`/`loadBytes` are reachable from a Loader-loaded view, which remain [GAP].
