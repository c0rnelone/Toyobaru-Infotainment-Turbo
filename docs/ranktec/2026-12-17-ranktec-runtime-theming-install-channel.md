# 40 — Runtime Theming (F5), OEM Shortcuts (F6), Boot/Update Speed (F9) + the Install/Persistence Channel

**Unit:** GR86 2023 · HU Denso CP1 · firmware `TG7CMM130-680` · region EU
**Date:** 2026-12-17
**Sources:** RankTec dumps (`ranktec-re/guide.html`, `policies.html`, `root_.html`, `page_store_development.html`, `page_dev_2.html`, `page_dev_3.html`), vendor notes (not versioned): ranktec.md, dump-rig-pi.md, toolchain-air.md, repo docs (current post-restructure paths: `docs/personalization/2026-12-16-hu-customization-aa-cluster-wallpapers.md`, `docs/apps/2026-12-13-app-development-and-installation.md`, `docs/updater/2026-12-16-updater-gates-and-dump-pkg.md`, `docs/updater/2026-12-17-crossflash-us-eu-preflight.md`, `docs/hardware/2026-12-13-iap2-interface-behaviour.md`, `docs/catalog/2026-12-16-gr86-hu-a11-a14-catalog.md`, `docs/architecture/2026-12-16-hu-architecture-map.md`), Linux rootfs v14 (`/mnt/g86v14`), CP1.5 rootfs (`/mnt/cp15lin`), QNX listings (`fw-intake/basefs_ls_g86.txt`, `early_ls_g86.txt`), DLT corpus (`fw-intake/pi-backup/drec_12dic_noche/CP1CCU_DREC/20261212215130/{linux,qnx}/`, `drec_coches/`), live DMT `DN_DMESG`/`DN_REPRO` re-extracted today.
**Method:** fully offline analysis; nothing flashed. Verification runs today: `tools/firmware/atf_decode.py` against `Design_Home.atf` (valid 2048×2048 PNG out), DLT re-extraction (`DN_REPRO`, `DN_DMESG`), rootfs/udev/systemd/PRCM sweeps.
**Convention:** **[V]** verified (symbols/strings/RE/logs/runs) · **[I]** inference · **[GAP]** no evidence.

---

## 0. Executive summary

- **F5 (runtime theming):** RankTec ships wallpaper/top-bar/icon theming as a *runtime* feature (RTI-000054, RELEASED 2026.12, Max). Our stock HMI has **no wallpaper API and no animated-background mechanism** — wallpapers are static DXT5 `.atf` atlas textures inside the Linux rootfs [V]. Two routes for us: **FW** = `.atf` repack into a rebuilt `Linux_rfs.img` (decoder verified today; encoder round-trip is the open gate; requires flash per change; static only, no GIF) vs **APP** = a resident privileged runtime that swaps/overlays resources live (GIF-capable) — but the APP route must be *bootstrapped by the FW route anyway*, because the only proven persistent-write path into this HU is the updater [V/I].
- **F6 (shortcuts):** the stock HU **already contains a data-driven shortcut framework** — `ShortcutService` with `ShortcutCreate/Delete/Move/GetButtonList/Subscribe/Notify` ops, JSON `buttonInfo` (name/type/iconKind/screenID/funcID/modeID…), PDM persistence, dedicated MQs [V today]. RankTec's "add shortcuts from the OEM home page" most plausibly rides this framework or patches the compiled Director/apps menu (FFDec route documented [V repo docs]). Whether it *implies* patching the launcher: likely for deep integration, but `ShortcutCreateOps` suggests a no-SWF-patch path exists [I/GAP].
- **F9 (boot/update speed):** context only. Stock boot-speed machinery is catalogued (AIR hibernation preload, zram, PRCM startup phases/priorities, 179 systemd units) [V]; their claim implies installed apps add boot components and their runtime tunes ordering [I].
- **Install/persistence channel (the big question):** guide-declared behavior matches the official updater machinery for the *first* install (10–30 min, reboots, iPod ritual, "Let Head Unit Sleep"), then a permanent **"Install Channel: Active"** for one-tap subsequent installs [V guide.html Step 04/05]. DLT experiment (15-dic, verified in `references/ranktec.md`): all 512 `/media/usb` touches in our Dec-11–13 corpus belong to appid **`RPRO8ARPC`** (the updater `soft_vup`) — re-confirmed today that `RPRO8ARPC` dominates `DN_REPRO` records [V]. New today: **stock udev auto-mounts any USB block device to `/media/usb-*` with no menu interaction** (`20-auto-mnt-usb.rules` → `mount_chk.sh` → `/tmp/usb_path`, consumed by `soft_vup`) [V] — this materially strengthens hypothesis (a) (resident runtime reads the Key's already-mounted MSC volume). Open: what the post-install channel actually is. Plan A sniff spec in Part 4(e).
- **Synthesis:** self-sufficiency without buying their Key is achievable **today via the FW route** (dump rig bench-PASS + pkg pipeline validator 57/57 + custom CSV-row machinery proven by the cross-flash preflight). Order: dump → `.atf` round-trip on bench → FW theming pilot → (parallel intel) Plan A sniff if/when a Key is in hand → APP route bootstrapped through FW for live theming.

---

## Part 1 — F5: Runtime theming (RTI-000054)

### (a) What RankTec declares

- Kanban `page_store_development.html` RTI-000054 (其他/通用, **已发布 2026.12**): 「自定义车机系统主题 — 支持在网页上传主页与设置页壁纸（**含静态图片与动态 GIF**）、自定义顶栏配色与功能图标，最多保存 **6 套主题**并在车机随时切换。最新进展：已正式发布，Max 用户可在商店中配置自定义系统主题并**一键同步到车机**。」 [V dump]
- `guide.html` Step 05 closing line: the Key is needed «whenever you want free OTA updates, new Apps, or **to sync custom gauges, themes, and boot animations**» [V quote].
- Inventory F5 (`2026-12-17-ranktec-feature-inventory.md`): HU background changes **en runtime without flashing `.atf`**, via their updatable runtime 「车机环境」 [V inventory, from kanban+guide].

### (b) What we know (evidence)

**Stock HMI resource architecture [V repo docs + runs today]:**

- HMI = one AIR process: `adobeair.service` → `/usr/bin/adobeair.sh` runs `nice -n -20 /usr/etc/adobeair/bin/AIRPlayer /usr/etc/hmi_contents/Director20FHI-app.xml -extdir …/extdir` as user `ivilinux`, `WatchdogSec=120`, `Restart=always` [V `/mnt/g86v14/lib/systemd/system/adobeair.service`, `usr/bin/adobeair.sh`]. AIRPlayer = `3.8.0.1520`, 17,448,296 B, dated 2021-03-16 [V].
- GR86 v14 `hmi_contents`: **65 `VIEW_MODE_*.swf`** + `Director20FHI.swf` (14,780,981 B) + 66 `-app.xml` (all namespace `air/application/3.8`) [V counted today; older repo docs cite 56 views — that count matches CP1.5 `/mnt/cp15lin` = 56, re-counted today]. 9 unsigned ANEs in `extdir/` (`CommandExecution`→`system()`, `SystemdAdapter`, `ServiceConnect`, `backup`, `dltlog`, `SoftwareKeyBoard`×2, `PIIAdapter`, `ClockGetTime`), all declared in `Director20FHI-app.xml` `<extensions>` [V today].
- **Wallpapers are static atlas textures:** `resource/design/home/Design_Home.atf` = 4,194,512 B; `atf_decode.py` run today parses header `ATF\0 ver=512 ff 03 len=4194500 fmt=5 (DXT5/BC3) log2=11×11 mips=12` → 2048×2048 atlas → valid PNG (1,774,967 B) [V run today]. Atlas `Design_Home.xml` (TexturePacker) declares SubTextures **`Home_Background_Top`/`Home_Background_Bottom` = 800×480** (= screen resolution) + `Home_SwIcon_AM/Android/Apps/AUX/AVH/BSD_RCTA/Add…` with states `_nml/_dis/_exe/_dec` [V xml]. Siblings: `Design_Home_1.atf` (4,194,512 B), `Design_Home_2.atf` (1,048,768 B) [V ls today].
- Scale: **134 `.atf` + 132 `Design_*.xml`** atlases under `resource/design/`, with per-grade variants (`High/`, `Mid/`, `High_plus/`, `HIGH_MID_GRADE/`) [V counted today; repo doc §3 same]. Plus `resource/dayNightMode/`, `resource/allWords/` (XLIFF, 62 locale dirs), `resource/TextFormat/` [V today].
- **No "set wallpaper" API** [V repo doc §3]: appearance-adjacent stock settings are `SystemSetting`: `LineColor`, `IconLanguage`, `SenceLevel`, `SetKeyLayout`, `SetKeepScreen` (`SetLineColorOps`/`IconLanguage` symbols confirmed in `libSystemSettingServicesvcontainer.so` today) — none is a wallpaper/background setter. `LineColor` is a candidate for "top-bar color"-adjacent behavior but its semantics are unconfirmed [GAP].
- **No animated-background mechanism in the stock HMI resource path** [V absence]: `.atf` = static DXT5; no GIF player referenced from `hmi_contents`. The QNX side *does* have animation machinery (`AnimationManager` `CreateAnimationWindow`/`PlayAnimation`/`StopAnimation`, `libAnimationManagersvcontainer`; boot animations as `.pkm`/PNG frame sets — `OpeningAnimation_Meter` reads `%d-%d.png` from a hardcoded path, per sibling doc `2026-12-17-ranktec-cluster-investigation.md` §3.3 [V there]) — a runtime *could* use these for overlay animation [I].
- Note (ZWS/LZMA): some `VIEW_MODE_*.swf` are ZWS-with-LZMA in a Denso variant that resists standard decompression (`docs/can/2026-12-16-vehicle-data-app-feasibility.md` [GAP pending]) — but that affects **SWF editing**, not `.atf` (which `atf_decode.py` handles as raw DXT5 blocks [V run today]).

**Persistence surfaces on the HU (what a runtime agent would need) [V today unless noted]:**

- Linux rootfs (`/`, ext4 on `/dev/vdb` — kernel cmdline `root=/dev/vdb rootfstype=ext4 rootwait`, no `ro` flag; DLT `DN_DMESG`: «EXT4-fs (vdb): mounted filesystem with ordered data mode. Opts: (null)») — **mount mode at runtime is ambiguous**: `/etc/issue` says «packages are built for READ/WRITE mounted root file system», yet `manifests_db_update.sh` and `kdump.sh` do `mount -o rw,remount /` … work … `mount -o ro,remount /` [V both]. ⇒ Bench check `mount | head -1` on the real unit is a 10-second, high-value datum [GAP resolved only on bench].
- Writable eMMC partitions: `/data` (`/dev/vdd`, ext4 rw, «Application Specific Data», `chmod 757` — `blockmount_data.sh`), `/pdm` (`/dev/vde`, rw, «BackUp Data»), `/log` (`/dev/vdf`); read-only: `/ramdisk` (`/dev/vdh` ro), `/sdc` (`/dev/vdg` ro), gracenote (`/dev/vdc` ro) [V `blockmount_*.sh`]. `/data` in live use: TCF dhcp/dnsmasq, `/data/vr/natp` (257 hits in `DN_HMIFW` dec-12), `/data/tel`, `/data/exfm`, `/data/swupdate/{downloader_work,remote_data,delta_tmp,diff_tmp}` [V DLT + strings].
- Service registration: **systemd 179 unit files** (`-type f` count today; architecture map same); **PRCM component framework**: 49 `component_manifests/*.xml` (incl. `sample_component1/2/3.xml` templates!) → `Manifests.bin` (353,784 B) + `StartupFile.bin` (310,468 B) built by `prcm_manifest_db_writer` from `component_launcher_static_startup_accon.xml` (**124 `<component>` entries** across StartupPhase1st/2nd/3rd with `priority`, `requestPowerEvents`, watchdog/restart timeouts) [V today]. `manifests_db_update.sh` shows the intended workflow: rw-remount `/` → rebuild DBs → ro-remount [V].
- **No stock hook executes code from `/data` or `/pdm`**: no `init.d` (empty), no cron dirs, no `ExecStart` from `/data` (only config copies/chmods in TCF/VR/tel units) [V today]. A persistent third-party component therefore needs either rootfs modification (unit/manifest/binary) or a baked-in hook [I].
- USB auto-mount: `etc/udev/rules.d/20-auto-mnt-usb.rules` mounts any `sd[a-z]*` (vfat/ntfs/tntfs/hfsplus/thfsplus) under `/media/usb-<dev>-<bus>-<devnum>-<part>` via `mount_chk.sh`, which records `/tmp/usb_path` [V today] — see Part 4.

**What their runtime implies [I]:** a resident privileged process on the Linux guest (systemd unit or PRCM component — both registration surfaces exist and are stock [V]), with write access to HMI resources (rootfs rw-remount or an overlay/override dir), an update channel (Key/cloud), and — for GIF + cluster features — possibly QNX-side components (sibling doc `2026-12-17-ranktec-cluster-investigation.md`: cluster customization implies patched/replaced meter renderer on QNX [I there]).

### (c) How we would do it

**Route FW — `.atf` repack into a rebuilt LRFS image (ours, pipeline mostly verified):**

1. **Decode** `Design_Home*.atf` → PNG atlas (`tools/firmware/atf_decode.py`, fmt=5 DXT5/BC3 — verified today on the real file).
2. **Edit** the PNG: replace the `Home_Background_Top`/`Home_Background_Bottom` (800×480 each) and icon sub-images per the atlas `Design_Home.xml` SubTexture rects (keep atlas layout or re-pack with TexturePacker keeping `.xml` coherent — repo doc §3 path).
3. **Re-encode** to `.atf`: options — Adobe AIR SDK `png2atf`/`atfencode` (repo doc §3 names these; AIR 32 compiler archive is live/free per `toolchain-air.md`), or a hand-rolled DXT5 encoder + the empirically known header (`ATF\0 | ver u16 | ff 03 | len u32BE | fmt u8 | log2W | log2H | mips | data`) — the header is simple enough that a Python BC3-encoder is plausible [I]. **Encoder round-trip is the open gate** (roadmap §C: «Encoder round trip on the bench»).
4. **Swap into `Linux_rfs.img`** (fixed size 3,670,016,000 B [V catalog]): loop-mount rw, replace files, unmount. (Bench-first: our unit's *actual* rootfs comes from the dump rig — see Part 5; the v14 image we have is a donor base, and the cross-flash preflight shows gate machinery for a custom package regardless [V `docs/updater/2026-12-17-crossflash-us-eu-preflight.md`].)
5. **Repackage**: `NAVILRFS` group with recomputed `HASHLISTEX.DAT` CRC-32 (record pattern verified: 16 B header + 160 B records, `dump-rig-pi.md` «Falso positivo» section), **two-group pkg** `NAVIHVOS`+`NAVILRFS` (mono-group is rejected by `integ_check` — minimum HVOS+LRFS [V `docs/updater/2026-12-16-updater-gates-and-dump-pkg.md` §1.4]), build via `build_pkg_v2.py` / `validate_pkg_v2.py` (57/57 PASS state [V `dump-rig-pi.md` bench section]).
6. **Custom gates**: add a `REPRO_MNG.csv` row matching assy `TG7CMM130-680` (wildcard machinery verified in hardware [V gates doc §1.1]; the cross-flash preflight proves stock CSVs fail our assy and a custom row is the fix [V]); version bump so the last-7-chars gate passes (anti-rollback compares offsets 6..12 [V gates doc §1.3]; dump-pkg design uses `TG7CMM132-980`).
7. **Flash** via Pi dual-LUN MSC gadget or USB stick (rig bench-PASS [V `dump-rig-pi.md`]), **after a full dump** (golden rule).

**Limitations of Route FW [V/I]:** requires flashing (~10–30 min class, reboots, stable power); **not live** — each theme change is a flash cycle; **static images only** (no GIF — stock has no animated-background mechanism [V absence]); no runtime theme *selector* (6 switchable themes would need N baked variants + an HMI mechanism that doesn't exist — dayNightMode is the only stock theme switch [V repo doc]); **sign_verify caveat**: rootfs images are CRC-32-protected only and recomputable offline, «but it has never been observed that sign_verify accepts a modified rootfs on real GR86 hardware» [V `docs/catalog/2026-12-16-gr86-hu-a11-a14-catalog.md` §6 closing] ⇒ bench-verify before car; bricking risk mitigated by dump-first.

**Route APP — resident runtime (theirs, and ours if we bootstrap it):**

- What a resident runtime implies for us: (i) a privileged Linux-guest process registered via systemd/PRCM (surfaces exist, stock [V]); (ii) resource write access at runtime — either `/` rw-remount (scripts prove the pattern exists [V]) or an override/overlay mechanism the HMI honors (**no stock override path found** [GAP] — they may patch `adobeair.sh`/Director or replace files under a rw-remounted `/`); (iii) an update channel (the install-channel question, Part 4); (iv) for GIF: their own renderer/overlay (stock AIR has no GIF path [V absence]; QNX `AnimationManager`/`PlayAnimation` is a candidate substrate [I]).
- **Bootstrap problem [I]:** to get our runtime resident persistently, we must first write persistently — and the only proven persistent-write path into this HU is the updater (LRFS/QRFS images) or rootfs modification. So **Route APP is bootstrapped by Route FW**: bake the agent into a rebuilt LRFS once, then the agent enables live theming/updates afterwards. We do not need their Key to do this.

**Comparison (for us):**

| | FW `.atf` repack | APP resident runtime |
|---|---|---|
| Live switching / GIF | ✗ (flash per change; static only) | ✓ (their proof: RTI-000054) |
| New tooling needed | BC3/ATF encoder (open gate) | agent + persistence + channel design |
| Risk per change | flash cycle (~10–30 min, bricking risk → dump-first) | file writes + service restart (lower blast radius, still needs care) |
| Verified today | decoder ✓, pkg pipeline ✓ (57/57), rig ✓ (bench), CSV-row machinery ✓ (cross-flash preflight) | nothing HU-side yet (mechanism open, Part 4) |
| Dependencies | encoder round-trip + bench sign_verify acceptance | install-channel understanding (Plan A) or FW bootstrap |

### (d) Gaps

- [GAP] ATF **encoder** round-trip (AIR SDK `png2atf` staged? or hand-rolled DXT5 encoder) — roadmap §C open item.
- [GAP] Rootfs mount mode at runtime on our unit (`ro` vs `rw`) — bench `mount` check.
- [GAP] Whether the HMI integrity-checks atlases at load time (hash verification of `.atf`/`.xml` at AIR load) — untested.
- [GAP] `SystemSetting.LineColor` semantics (could it already drive a top-bar tint?).
- [GAP] RankTec's actual runtime mechanism (file swap vs overlay vs patched Director) — only Plan A forensics answers this.
- [GAP] Whether their GIF support is QNX-side (overlay windows) or Linux-side (their own renderer).

### (e) Next steps

1. Bench: stage AIR 32 SDK tools, run decode→edit→re-encode on `Design_Home.atf`, validate PNG re-decode + file-size/header sanity (encoder gate).
2. Bench: `mount` mode check on the live unit (10 s) + try a trivial rootfs file touch under rw-remount (proves the runtime-write pattern).
3. Build the FW theming pilot pkg (custom CSV row + version bump + 2-group) and bench-flash after a full dump.
4. If/when Plan A forensics lands (Part 4), compare their persistence layout with ours and decide APP-route investment.

---

## Part 2 — F6: OEM desktop shortcuts (RTI-000053)

### (a) What RankTec declares

- Kanban RTI-000053 (其他/通用, **已发布 2026.12**): 「支持从原厂桌面添加应用快捷方式 — **可直接从车机原厂主页添加已安装的 Ranktec 应用快捷入口**，日常打开更方便。最新进展：已正式发布，**更新至最新车机环境后**即可在原厂桌面添加应用快捷方式。」 [V `page_dev_2.html` + `page_store_development.html`]
- Inventory F6: requires the latest runtime 「车机环境」 [V `2026-12-17-ranktec-feature-inventory.md`].

### (b) What we know (evidence)

**The stock HU already ships a shortcut framework [V today]:**

- `lib/systemd/system/ShortcutService.service` (`/usr/bin/ShortcutService`, user `ivilinux`, `Restart=always`) + `usr/etc/component_manifests/ShortcutService.xml` (PRCM-registered, KP-Bus, watchdog) + HMI view `VIEW_MODE_SHORTCUT.swf`/`-app.xml` + design atlas `resource/design/VIEW_MODE_SHORTCUT/{Base,High}/Design_VIEW_MODE_SHORTCUT.atf` + XLIFF `resource/allWords/Shortcut/{base,high}/…` (20 locales) [V ls/strings today].
- `libShortcutServicesvcontainer.so` ops (c++filt): `GetButtonList`, `ShortcutCreateOps`, `ShortcutDeleteOps`, `ShortcutMoveOps`, `SubscribeOps`, `UnsubscribeOps`, `GetShortcutSwitchState`, `_NotifyButtonList`, `_NotifyShortcutSwitchState`, `_GetAllOfFavouritePlacesInfo`; JSON-serialized `buttonInfo`/`buttonList`/`buttonListInfo` (json_loads/json_pack/json_dumps) [V objdump -T today].
- `ShortcutService` binary strings: `buttonInfo` fields **`name`, `type`, `iconKind`, `isMovable`, `isRemovable`, `isTonedown`, `modeID`, `number`, `phoneNumber`, `screenID`, `funcID`**, `exButtonType`, `icon_position={longitude=…}`, `favouritePlacesInfo.{latitude,longitude,name,uuid}`; PDM persistence (`libpdm.so`, `pdm_finalize`); MQs `/Shortcut_service_mq_master`, `/SHORTCUT_mq_body`, `/shortcut_get_navi_info`; CarPlay/AA integration (`ShortcutServiceHandler::ShortcutServiceResetCarplayOrAndroidPostion … insert carplay/android. position:`, `androidAutoStateChangeNotification`, `carPlayStateChangeNotification`) [V strings today].
- Stock shortcut *content* (XLIFF, American English): «Add Shortcut», «Radio Shortcuts» (AM/FM/SiriusXM/Direct Tune), «Media Shortcuts» (Bluetooth Audio/USB/iPod-iPhone/CD/AUX screens), Phone (Recent Calls/Phonebook/Favorites), plus top-level Radio/Media/Phone/Map/Apps/Settings labels [V xml today]. ⇒ The OEM home already has a shortcut bar concept with data-driven button creation.
- The **apps menu** (where projection apps live) is **compiled AS3 with hardcoded Feathers buttons** (`appsMenu001View.as` in `VIEW_MODE_APPS.swf`; CarPlay/AndroidAuto active, Starlink/TravelLink disabled, MySubaru `visible=false`; other-market icons CarLife/WeLink/RoadAstc already in atlases) — no declarative registry [V `toolchain-air.md` + `docs/apps/2026-12-13-app-development-and-installation.md` §1: «adding an HMI app = putting a new SWF/XML into the LRFS image and (optionally) touching up the compiled menu»; safe route = FFDec `-importScript` surgical patching reusing hidden buttons].

### (c) Does it imply patching the HU menu/launcher? How we would do it

**Two candidate mechanisms for RankTec [I, evidence above]:**

1. **Data-driven via stock `ShortcutService`** — `ShortcutCreateOps` + JSON `buttonInfo` (name/iconKind/screenID/funcID/type…) suggest buttons can be *created at runtime* without SWF recompilation; a third-party runtime could register app-launch entries (their apps would need launchable targets — `funcID`/`screenID`/`type` vocabulary extensibility is the unknown [GAP]). PDM persistence explains "survives reboot" [V strings].
2. **Compiled-menu patch** — if shortcuts must appear *inside* the OEM home/apps layout (hardcoded Feathers buttons), the FFDec route applies (`-importScript`, reuse hidden buttons + existing atlas icons) — exactly the «touching up the compiled menu» from the app-development doc, and consistent with «update to the latest 车机环境 and you can add shortcuts» (their runtime ships the patched menu/HMI) [V doc + I].

**For us (self-sufficiency):**

- Cheap pilot: exercise `ShortcutService` ops from the service bus (KP-Bus; `bus_proxy`/`service_manager` present [V today]) with a synthetic `buttonInfo` and see whether the stock `VIEW_MODE_SHORTCUT` renders a launchable entry — answers the extensibility question without any flash (bench unit) [I].
- Heavy pilot: FFDec decompile of `VIEW_MODE_APPS.swf`/`Director20FHI.swf`, surgical patch adding one button (toolchain verified: `amxmlc -swf-version=21` compiles format-identical SWF v21 in <1 s, unsigned accepted [V `toolchain-air.md`]), repack into LRFS via the Part 1 FW pipeline.
- Note the connection the task asked about: the app-development doc's «patching the compiled menu» **is** the mechanism class F6 belongs to if route 2 is what RankTec does; route 1 would make menu patching unnecessary for shortcuts (only for new full views) [I].

### (d) Gaps

- [GAP] `funcID`/`screenID`/`type` vocabulary: can a shortcut target a *third-party* app (vs the fixed OEM screen set)?
- [GAP] What the stock shortcut UI actually renders on our unit (home bar? settings page?) — no live photo/session evidence yet.
- [GAP] Which mechanism RankTec uses (service registration vs patched menu) — Plan A forensics (their runtime files on the HU) would show it.
- [GAP] Whether `ShortcutService` state survives rootfs re-flash (PDM partition `/pdm` is separate [V] ⇒ likely yes [I]).

### (e) Next steps

1. Bench: enumerate the shortcut MQ/JSON schema (strings give field names; RE `libShortcutServicesvcontainer.so` encode/decode functions for exact wire format).
2. Bench: call `ShortcutCreate` with a synthetic button → observe `VIEW_MODE_SHORTCUT` rendering.
3. If extensible: fold "app shortcut" into our FW pilot as a zero-SWF-patch feature; else schedule the FFDec menu patch (toolchain ready).

---

## Part 3 — F9: Boot/update speed (RTI-000048) — context only

### (a) What RankTec declares

- Kanban RTI-000048 (其他/通用, **已发布 2026.11**): 「车机开机速度与更新速度提升 — **优化安装应用后的车机启动速度**，并大幅缩短**应用更新与自定义内容同步**的等待时间。最新进展：已正式发布，车机开机更快，应用更新与同步进度反馈更顺畅。」 [V `page_dev_2.html`]

### (b) What we know (evidence)

- The claim implies: (i) installed apps add boot-time components (consistent with a resident runtime — Parts 1/4), and (ii) their runtime tunes startup. "Content sync faster" is their cloud/Key pipeline, not HU firmware [I].
- **Stock boot-speed machinery we can measure/leverage [V today]:** AIR hibernation preload — `usr/etc/adobeair/etc/air_hibernation.dat.lz4` (16,311,919 B), `hibernation.cfg` = `2`, `unlzma-air.service` unzls it to `/tmp` at boot before `adobeair.service` (`Wants=…unlzma-air.service`) — i.e., stock already fast-boots the HMI via a preloaded AIR state image; `zram.service`; PRCM startup phases/priorities (124 components, StartupPhase1st/2nd/3rd, `priority` + `requestPowerEvents` fields, watchdog restart-on-timeout [V `component_launcher_static_startup_accon.xml` + sample manifests]); systemd 179 units with targets (`basic`/`multi-user`/`late-services`/`startup.target`); `nice -n -20` + `chgnice` for AIRPlayer; kernel `i915.fastboot=1` [V cmdline in `DN_DMESG`].
- Relevance to us: if we bootstrap a resident agent (Part 1c/Part 4c), boot-time budget matters — register it in a late PRCM phase with low priority, and reuse the hibernation pattern for any UI we add [I].

### (c) How we would do it

Nothing to build for F9 itself. Design constraint absorbed into the agent design (if APP route): late-phase registration, defer non-essential work, measure boot DLT timing before/after.

### (d) Gaps

- [GAP] What specifically their runtime optimizes (no visibility into 车机环境 internals).
- [GAP] Baseline boot timing on our unit (capture at next bench session for comparison).

### (e) Next steps

- None standalone; revisit when the agent design lands.

---

## Part 4 — The install/persistence channel (the big question)

### (a) What RankTec declares (all quotes verified in dumps today)

| Source | Declaration |
|---|---|
| `guide.html` Notices | «First-time activation: ~10–30 min»; ~6 MB cellular data; engine-on advised (weak battery ⇒ install fails mid-way) [V] |
| `guide.html` Step 04 | «There is no separate Activate button — **installing your first App automatically activates the head unit** and then installs the App»; «Open Media › iPod / iPhone *when prompt*… leave it there — setup continues automatically»; if restart required: «Let Head Unit Sleep» = ACC off + open/close driver door once + «Start Countdown» 3 min + «your task **resumes automatically**»; Key firmware self-updates/restarts first if needed [V] |
| `guide.html` Step 04 end | «Once the Store shows **Setup Complete (Install Channel: Active)**, activation is permanently finished and your selected App finishes installing automatically» [V] |
| `guide.html` Step 05 | «After activation, installing, updating, or uninstalling any App is **one tap in the Store — no re-activation or Media menu needed**»; «**Packages download directly to the Key over your hotspot and install to the head unit** — nothing is stored on your phone» [V] |
| `guide.html` Step 05 end | «**All Apps run natively on your factory head unit** — you do not need to leave the Key plugged in for daily driving. Plug it back in whenever you want free OTA updates, new Apps, or **to sync custom gauges, themes, and boot animations**» [V] |
| `guide.html` Q&A | «**Every App installs locally** onto your factory head unit»; «DO NOT UNPLUG» during active tasks; Resume Update / Check Vehicle & Unlock recovery [V] |
| `guide.html` Q&A (adaptation) | «The Store says my head-unit firmware is not yet adapted… click the upload prompt in the Store to submit the **required factory binaries** (used solely for adaptation; contains zero contacts, location history, or personal data)» [V] |
| `policies.html` §5 | «optional **OEM firmware adaptation uploads (head-unit system binaries/configs only** — never contacts, location history, or private keys)» [V] |
| Vendor (r/GR86 t3_1ydazjf, u/Careless-Leg7311 — via `references/ranktec.md`) | «install custom applications onto the **Linux-based head unit**. These custom applications **run directly on the system**; the USB device is required for tasks such as installing…» [V ref] |
| Kanban infra row | runtime 「车机环境」 updatable; «SAFE TO UNPLUG»; boot animations = custom content synced via Key (RTI-000037: up to 6 groups, played on the OEM cluster at start) [V inventory] |
| `guide.html` Step 02 | Key joins **any visible 2.4 GHz SSID with fixed password `1234567890`** (WPA2/WPA3, auto-reconnect, saved) [V] — the AP-capture opportunity below |

### (b) What we know (evidence)

**Verified experiment (15-dic, `references/ranktec.md`):** grep `/media/usb` over ALL Dec-11–13 DLT corpora (`drec_dec13/iap2ok/ipod/gate3/noche_ext/dec12`) → **512 touches, all from a single appid `RPRO8ARPC` (updater)**; zero other processes reading/writing the stick. Caveat: DLT visibility only (unlogged services invisible; QNX side not covered). Re-confirmed today: `RPRO8ARPC` strings dominate `DN_REPRO` records (e.g. `DN_REPRO.119.dlt`: 1,893 occurrences; hex header shows the appid field) [V today]. `soft_vup` is the updater binary: DLT registration (`dlt_register_app` import), `RPRO`/`RPRO_MI`/`RPRO_GRC` strings, MVUP build paths (`…/linux/MVUP/src/mvup_*.c`) [V today].

**Stock USB ingestion path on the Linux guest [V today]:**

- `etc/udev/rules.d/20-auto-mnt-usb.rules`: any `sd[a-z][0-9]*` block add/change → `blkid` → mount options per FS (vfat: `gid=7000,umask=000`; ntfs→`tntfs`, hfsplus→`thfsplus` modules) → `RUN+=/bin/sh /usr/bin/mount_chk.sh … /media/usb-<dev>-<bus>-<devnum>-<part>`; remove-event cleanup included. **No user interaction, no menu** — plugging the Key makes its volume appear at `/media/usb-*` by itself.
- `mount_chk.sh` (DENSO 2015): `USB_PATH_PREFIX="/media/usb"`, writes `/tmp/usb_path` (`USB_MOUNT_PATH_FILE`), fsck error logging, diag codes (`CB44`/`5855`).
- `soft_vup` consumes it: strings `usb_status.usb_path:%s`, `/media/`, `%s/SOFTPKG/%s/ALLUPD-NAVI.pkg`, `D_MVUP_MEDIA_KIND_USB`, `Device connect Device Added mediakind:%d` / `Device cutting Device Remove mediakind:%d`, `B2D_USBUPD_REPORT_TO_USB` [V today].
- `DN_REPRO` live behavior (dec-12 corpus): continuous `Mvup_req_soft_ver_chk` polling (`funckind:2, mediakind:64, slot_num:0` — 3,738 hits in one file), `rpmc_media_status_nti` media-status notifications, `mvup_control … WiFi NON CONNECTION [result:-11]`, PDM reads (`IMMEDIATE_user_01` etc.) [V today].

**Updater gates & protection model [V `docs/updater/2026-12-16-updater-gates-and-dump-pkg.md` + catalog]:** ASSY wildcard match (`468700490*` verified in hardware); no family check; version gate = 13-char format, last-7-chars compare, implicit anti-rollback; `integ_check` minimum HVOS+LRFS (mono-group rejected); sign_verify derived **per-list** from `PGVERCHK.DAT` (fed by `HASHLISTEX.DAT`, ≤101 entries, RSA PEM pub key) — no hardcoded file list; rootfs images CRC-32-only in HASHLISTEX (recomputable offline) but «never observed that sign_verify accepts a modified rootfs on real hardware» [catalog §6]; kernel/config chain RSA-2048/SHA256-signed (unmodifiable without the vendor key) [catalog].

**A remote/COMM staging path exists in stock [V today]:** `soft_vup` strings `D_MVUP_MEDIA_KIND_COMM`, `/data/swupdate/remote_data/ALLUPD-NAVI.pkg`, `download_started`, `ua_rb_result`, SCOMO download events (`B2D_SCOMO_DL_CONFIRM_UI/PROGRESS/CANCELED`); `smm.exe` (RedBend OMA-DM/SyncML client, `/data/data/com.redbend.client/files/rb_ua` bootstrap) + `ua_rb.exe` ("Redbend PL" patch loader) [V strings + roadmap §E]. **OTA injection is ruled out** (packages RSA-PSS-signed, `validateDcSecurity`; TLS CA-store-only but payload signing unreachable [V roadmap §E]) — however the *local staging directory* `/data/swupdate/remote_data/` is rw and consumed by the COMM media kind: a resident agent with root could stage a package there and let `soft_vup` process it without any USB [I — hypothesis, untested].

**Persistence surfaces (recap, Part 1b):** rootfs (rw? bench-check), `/data` (rw, no stock exec hooks), `/pdm`, systemd 179 units, PRCM manifests + `StartupFile.bin` + `prcm_manifest_db_writer` + sample component templates [V today]. QNX side: `basefs`/`early.ifs` are read-only IFS images (flashed); no writable app area in the QNX listings [V listings]. Cluster/boot-animation features imply QNX-side or deep-HMI writes (sibling doc `2026-12-17-ranktec-cluster-investigation.md`: `OpeningAnimation_Meter` hardcoded PNG path `/usr/local/base/usr/share/AnimationImages/Opening/Meter/`, stock dir absent; cluster layouts = patched renderer territory [V there + I]).

**iAP2 verdict [V `docs/hardware/2026-12-13-iap2-interface-behaviour.md` + gates doc §3]:** stock iAP2 is **not** an install channel — broker without writing (`/tmp/ipp_*.db` media libraries only), updater without iAP2 hook, strict EAP whitelist (`0x7F` → `Invalid iAP2ExternalAccesoryProtocolIdentifier`). Composite behavior verified with our Pi gadget: `05ac:12a8` emulation ⇒ full iAP2 handshake, then MSC re-enumeration ⇒ «the updater detects it: mounts `/media/usb-sda1-*`, finds `REPRO_MNG.csv`» [V there §4] — «This is the mechanism a commercial «key» product uses» [V there].

**Reconstruction of the two-phase behavior [I, from (a)+(b)]:**

- **First install ≈ official updater path** («calca»): composite device (iPod acceptance ritual for activation + MSC for data), 10–30 min, reboots, sleep-restart orchestration, gates (ASSY/CRC/version/integ) — consistent with our verified composite experiment and with the «firmware adaptation uploads» flow (they need factory binaries/configs per HU variant to build adapted system content [I from guide Q&A + policies]).
- **Why subsequent installs need no Media menu [I]:** stock udev auto-mounts the Key's MSC volume at `/media/usb-*` with zero interaction [V today] — the iPod/Media ritual belongs to the *activation* (iAP2 acceptance) leg, not to MSC data transfer. After «Install Channel: Active», the channel is permanently open [V guide].
- **Post-install channel hypothesis space:**
  - **(a) Resident runtime reads the mounted volume** — Key plugged in ⇒ udev mounts ⇒ their agent (baked into rootfs at first install) reads packages directly from `/media/usb-*`. *Pro:* auto-mount is stock and menu-free [V]; guide says subsequent installs need no menu [V]; DLT experiment shows the stick is readable without special acceptance [V ref]. *Con:* nothing observed post-install yet (no RankTec installed on our units) [GAP].
  - **(b) Resident agent over iAP2/EAP** — stock whitelist blocks unregistered EA ids [V], so this would require their runtime to patch/extend the iAP2 stack (deep write) or use raw USB bulk endpoints via their own userspace driver. *Pro:* none direct; *con:* stock evidence argues against [V].
  - **(c) COMM/remote staging reuse** — agent stages a package into `/data/swupdate/remote_data/` and triggers `soft_vup`'s COMM path (no USB data leg at all; Key↔HU could even be WiFi-adjacent). *Pro:* path exists in stock [V strings]; *con:* speculative, untested [GAP].
  - **(d) First install = deep system write (images/patches), subsequent = agent-driven file writes** — boot animations + cluster features + «system binaries/configs» adaptation flow all point to system-level content, not sandboxed apps [I from (a) quotes + 10-cluster doc].
  - These are not mutually exclusive: (d) describes *what lands*, (a)/(b)/(c) describe *how it arrives afterwards*.
- **Discriminator (from `references/ranktec.md`, unchanged):** post-install DLT export showing `rpanz_*`/`REPRO_MNG`/`RPRO8ARPC` activity timed to a subsequent install ⇒ updater path; clean DLT + live channel traffic (USB or WiFi) ⇒ resident agent. New today: also watch `/media/usb-*` mount events in `DN_DMESG`/udev logs and `/tmp/usb_path` consumers — hypothesis (a) leaves a visible fingerprint [I].

### (c) How we would do it (our own channel, self-sufficient)

1. **Bootstrap = FW route (Part 1c):** dump-first ⇒ rebuild LRFS (agent + any HMI patches) ⇒ custom CSV row + version bump + 2-group pkg ⇒ flash via Pi gadget. This is the only proven persistent-write path [V gates/rig/docs].
2. **Agent persistence:** systemd unit + PRCM component manifest (stock registration surfaces, sample templates exist [V today]); late-phase priority; state in `/data` (rw, survives re-flash of rootfs? — `/data` is a separate partition [V] ⇒ likely [I]).
3. **Update channel (choose after Plan A):** (i) MSC watch — udev already mounts the stick; agent polls `/media/usb-*` for a package marker (zero new kernel surface); (ii) COMM staging — write `/data/swupdate/remote_data/` + trigger `soft_vup` (reuses stock gates — *if* they accept our CRC-recomputed pkg, same caveat as Part 1c); (iii) WiFi pull — HU has CSR WiFi via SDIO (`unifi_sdio.ko`, wireless doc [V]) but no stock client-to-cloud app path for us [GAP].
4. **What we deliberately don't replicate:** their cloud, their binary harvesting (doctrine `references/ranktec.md`: the mechanism is the value, not the payload), their Key hardware (we have ESP32-S3 + Pi equivalents).

### (d) Gaps

- [GAP] **The mechanism itself** — what the post-install channel actually is ((a)/(b)/(c) above all untested on a RankTec-installed HU).
- [GAP] Whether the first install rides the *stock* gates (CSV/HASHLIST/RSA-per-list) or a custom writer that bypasses them (the «adaptation upload» flow hints they build per-variant system content; whether that content is delivered as a gate-passing pkg or written another way is unknown).
- [GAP] Package/bundle format that lands on the HU (AP-capture would reveal it).
- [GAP] Whether their runtime is Linux-only or also QNX-side (cluster features suggest QNX-side writes [I, 10-cluster]).
- [GAP] `/data` usage patterns post-install (forensics item).
- [GAP] `serial-getty-ttySC0.service` (agetty autologin root, 115200) exists in the v14 rootfs [V today] but no `.wants` symlink was found ⇒ enablement on our unit unconfirmed; UART pinout unknown + ~1.8 V logic (`docs/hardware/2026-12-13-iap2-interface-behaviour.md` §6 [V there]).

### (e) Plan A sniff — what to capture, with what hardware

**Acquisition:** RankTec Key $199 early-bird (`app-installer-max`, ships to ES per `references/ranktec.md`) or a community unit; overseas wireless still TESTING (RTI-000017/20) but the *channel* is testable regardless of app release state.

**Capture 1 — AP impersonation (cheapest, highest value, no USB needed):** run our own 2.4 GHz WPA2 AP, any visible SSID, password exactly `1234567890` (guide Step 02: Key auto-joins any visible SSID with that fixed password [V]) ⇒ capture Key↔RankTec-cloud: DNS/SNI, certs (pinning unknown), package URLs, download payloads ⇒ **reveals the bundle format** without touching the HU. Hardware: Pi 4 or laptop AP + tcpdump/mitmproxy [V hardware available locally].

**Capture 2 — USB timeline:** enumerate the Key on first install vs subsequent one-tap installs: composite topology (iPod+iAP2+MSC?), whether MSC re-enumerates per task, SCSI read patterns, any raw-bulk/EA sessions. Hardware at home: **ESP32-S3 iPod probe** (TinyUSB, VID `0x05AC`, bulk iAP-style — for comparison emulation of the Key's device side [V ref]) and **Pi 4 gadget** (configfs/FunctionFS, dual-LUN MSC bench-PASS [V `dump-rig-pi.md`]). True in-line MITM needs a USB protocol analyzer — **hardware gap** [GAP]; partial alternative: hub tap / D+D− logic capture on enumeration events.

**Capture 3 — HU-side forensics (the discriminator):** after installing with the Key on (ideally) a bench/donor unit:
- DLT export (`CP1CCU_DREC` path we already use): grep `rpanz_*`, `REPRO_MNG`, `RPRO8ARPC`, **new appids/contexts** correlated with install-task timestamps ⇒ updater path vs clean+channel [V ref discriminator].
- `DN_DMESG`/udev: `/media/usb-*` mount events during subsequent installs (fingerprint of hypothesis (a)) [I].
- Filesystem diff via dump rig (before/after): new systemd units, PRCM manifests/`StartupFile.bin` changes, `/data` contents, `/tmp` artifacts, modified `adobeair.sh`/`hmi_contents` ⇒ **where the runtime persists and how it starts** [I].
- UART root shell (if pinout + 1.8 V level-shifter solved): live `ps`/`mount`/`systemctl` during install — most direct observation [GAP on pinout].

**Discriminator table:**

| Observation after subsequent install | Verdict |
|---|---|
| `rpanz_*`/`REPRO`/`RPRO8ARPC` DLT activity timed to the task | updater path (stock gates or custom writer through `soft_vup`) |
| Clean DLT + `/media/usb-*` mount + new process reading it | hypothesis (a): resident MSC reader |
| Clean DLT + USB bulk/EA traffic, no mount | hypothesis (b): resident agent, custom USB protocol |
| Clean DLT + no USB data leg + `/data/swupdate/remote_data` writes | hypothesis (c): COMM staging reuse |
| New rootfs units/manifests + `/data` payload dirs | persistence layout (feeds our own agent design) |

**Next steps:** (1) decide Key acquisition (buy vs community) — the sniff is the only path to ground truth on the channel; (2) pre-stage the AP-capture rig (Pi/laptop + hostapd + fixed-password SSID) so Capture 1 runs the day the Key arrives; (3) schedule a donor/bench unit for Capture 3 forensics (our reference unit stays dump-first protected); (4) regardless of sniff outcome, the FW bootstrap (Part 4c.1) is independent and can proceed.

---

## Part 5 — Synthesis: self-sufficiency without their Key

### Routes, ordered

| # | Route | Status | What it unlocks | Dependencies |
|---|---|---|---|---|
| 1 | **Dump rig run** (full eMMC backup via Pi dual-LUN + `hmvup_v4.sh`) | rig bench-PASS [V `dump-rig-pi.md`]; execution pending (roadmap §D «current blocking step») | restore path + **our unit's actual rootfs as base** for every rebuild; golden-rule compliance | bench session |
| 2 | **FW route: `.atf` repack → rebuilt LRFS → custom pkg → flash** | decoder ✓ today, pkg pipeline ✓ (57/57), CSV-row machinery ✓ (cross-flash preflight), rig ✓ | F5 static theming, F6 menu patch (if needed), any HMI resource mod — **no Key, no RankTec** | encoder round-trip [GAP]; bench sign_verify acceptance [GAP catalog] |
| 3 | **Plan A sniff (intel, parallel)** | spec ready (Part 4e); needs Key + AP rig + donor unit | ground truth on install/persistence channel; their runtime layout; bundle format | Key acquisition [GAP cost $199] |
| 4 | **APP route: resident agent bootstrapped via route 2** | mechanism open (Part 4d); bootstrap provable | live theming/GIF, shortcut automation, OTA-ish self-update without reflashing | route 2 proven; channel decision (a/b/c) from route 3 or our own design |

### Why this order

- **Route 2 is achievable today** with verified machinery; it does not depend on understanding RankTec's channel — the updater path is *ours* (gates RE'd, rig built, pkg validator passing). Their product's value to us is **proof of Fase 2** (persistent third-party modification via USB on these HUs, no dealer, no CAN [V doctrine `references/ranktec.md`]) + a mechanism to learn from, not a dependency.
- **Route 4 bootstraps through route 2**: even a fully "app-style" future needs one persistent write first; the only proven persistent-write path is the updater/rootfs [V]. So the APP route is *accelerated*, not blocked, by the sniff — the sniff tells us whether to copy their channel design or invent our own (MSC-watch is the zero-new-surface favorite [I]).
- **Route 3 is cheap insurance**: the AP capture alone (fixed password `1234567890`, any SSID [V guide]) reveals the bundle format and endpoints without any HU risk; the DLT/filesystem forensics answer the channel question definitively.
- **What we deliberately skip:** buying into their ecosystem for daily use (overseas wireless still TESTING, EU item absent [V kanban]), and their factory-binary harvesting (doctrine: mechanism, not payload [V `references/ranktec.md`]).

### Risk register (cross-part)

- [V catalog] sign_verify acceptance of modified rootfs **never observed on real hardware** ⇒ bench before car, dump-first always.
- [V gates doc] mono-group pkg rejected; version anti-rollback (last-7-chars) ⇒ version bump required; CSV row must match assy (stock CSVs fail `TG7CMM*` [V cross-flash preflight]).
- [GAP] ATF encoder round-trip; rootfs runtime mount mode; HMI resource integrity checks at load.
- [V iap2 doc] UART root shell needs ~1.8 V level shifting + unknown pinout; `serial-getty-ttySC0` enablement unconfirmed on our unit.
- [V `dump-rig-pi.md`] watchdog risk: large `dd` may exceed an unknown external supervisor budget ⇒ `DUMP_BUDGET_SECONDS=600` cap stays.

### Immediate next steps (consolidated)

1. Bench: dump rig run (route 1) — unblocks routes 2/4 and the golden rule.
2. Bench: `mount` mode check + trivial rootfs write test (Parts 1b/4b datum).
3. Host: ATF encoder round-trip (AIR SDK tools or hand-rolled DXT5) on `Design_Home.atf`.
4. Bench: ShortcutService schema RE + synthetic `ShortcutCreate` (Part 2e).
5. Pre-stage AP-capture rig (hostapd, SSID visible, pass `1234567890`) for the day a Key exists (Part 4e Capture 1).
6. Decide Key acquisition (buy $199 vs community) → schedule Capture 3 forensics on a donor unit.
