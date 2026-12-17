# GR86 HU Customization — Wireless AA, Cluster Drawing, and Wallpapers

**Unit:** GR86 2023 · HU Denso CP1 · `TG7CMM130-680` · EU
**Date:** 2026-12-16
**Sources:** QNX v11 (`basefs`+`early.ifs`, extracted) + Linux rootfs **v14** (`gr86/v14_Linux_rfs.img`, mounted at `/mnt/g86v14`).
**Method:** fully offline analysis; nothing flashed. *Caveat:* the QNX service catalog is v11 and the Linux side is v14; the architecture (AA=USB, cluster=MIDDraw, HMI=.swf views) is consistent across versions.
**Convention:** **[V]** verified in symbols/strings/RE · **[I]** inference · **[GAP]** no evidence.
**Companion:** `docs/architecture/2026-12-16-hu-architecture-map.md` + `docs/architecture/hu-functions-map.json` (full function catalog).

Analysis scope: radio customization — (1) wireless Android Auto, (2) drawing on the dashboard/cluster screen, (3) changing the wallpapers.

---

## 1. Wireless Android Auto — the GR86 doesn't ship it, **but the Subaru CP1.5 package does** [V]

> **Post-hoc research note:** the wireless AA stack **exists in the Subaru CP1.5 package (FM1W)** (`libaauto-tcp-transport.so`, `libTelWifiServicesvcontainer.so`, `WifiReconnectingStatus`). Full detail and enablement path in **`docs/wireless-aa/2026-12-16-wireless-aa-cp15-subaru.md`**. The summary in this section describes only the GR86.

The Android Auto stack of this HU (GR86) is **wired-only (USB)**, via **AOAP/AOA** (Android Open Accessory Protocol). There is no wireless transport **in the GR86 firmware**.

**AA stack (Linux side, `/usr/lib64/`):**
- **`libaoap.so`** — AOAP/AOA protocol over **libusb**: `Claiming USB interface failed`, `No USB endpoints found`, `AOAP protocol version is: %d.%d`, `device does not support AOAP`, `supports AOA Protocol version %d.%d`, `USB device has no serial`.
- **`libaoap-usb-discoverer.so`** — `SPI USB Discoverer`, `Found a USB Hub (DevClass=%d...)`, `checkAoapSupport()` (device AOA version detection).
- **`libaauto-aoap-transport.so`** (and **`libbdcl-aoap-transport.so`** = Baidu CarLife) — `Switch to accessory mode`, `Create libaoap accessory session`, `Device with serial=%s switched to accessory mode =%d`.
- **`aoap-device-detection`** / **`aoap_test`** — `device attached. Consider to allow AOAP support check`, `device is black listed. Deny AOAP support check`, `switched to accessory mode`.
- Rest of the AA stack: `libaauto-common.so` (`AAUTO transport`), `libaauto-receiver.so`, `libaauto-gstreamer.so`, `libaauto-alsa.so`, `libaauto-sdc.so`, `libaauto-fs-auth.so`, `libaauto-developers-auth.so`, `libaauto-wl-touch.so` (**Wayland** touch, `wl_display_connect` — *not* wireless), `libaauto-usb-keyboard.so`, `libaauto-uspi-touch.so`, `libaauto-v-sensor.so`, `libaauto-ail.so`, `libaauto-logging.so`.

**QNX side:** `libAndroidAutoServicesvcontainer.so` — accessory permission/pairing layer for the USB accessory: **`EnableAOAP`**, **`DisableAOAP`**, **`PermittedAOAPDevice`**, `decode_AoapPermitParam_t`, `decode_DeviceId_t`.

**Why it is not wireless [V]:** searching for `wireless`/`wifi`/`wfd`/`miracast`/`p2p`/`direct` across the **entire** AA stack = **0 hits**. The apparent `5G`/`tcp`/`socket` hits are artifacts (length prefixes in mangled names like `_ZN25Gal...`, and generic boost::asio networking). The HU **does have WiFi** (`libwpa_client.so`, `libWifiHotspotServicesvcontainer.so`, `libConnectionServicesvcontainer.so`) but it is **not wired into Android Auto**.

**What would be needed for wireless AA:** a WiFi transport (phone↔HU associating over WiFi) + the wireless AA protocol. **They no longer need to be developed from scratch:** the Subaru CP1.5 package ships them (`libaauto-tcp-transport.so` + `libTelWifiServicesvcontainer.so` + `WifiReconnectingStatus`). The realistic path is to **port those components** to the GR86 (same ADIT/CP1 hardware family) — see `docs/wireless-aa/2026-12-16-wireless-aa-cp15-subaru.md`.

**What does exist (wired AA):** connect the phone via USB → the phone switches to *accessory mode* → AOAP session → `androidauto_ps` renders. Service functions (`AndroidAutoService`, QNX side and Linux user side): `AaScreenModeOn/Off`, `State`, `DispStatus`, `AndroidAutoScreenStatus`, `MediaPlaybackMetadata/Status`, `NavigationStatus`, `NavigationNextTurnInformation`, `DistanceToGuidancePoint`, `GetNextGuidanceInfo`, `KeyInput`, `InvokeApplication`, `RequestCallDispOperation`, `RequestMediaDispOperation`, `RequestMediaPlayOperation`, `NotifyAndroidAutoDeviceConnection`, `NotifyDeviceSettingInfo`, `SetDeviceSetting`, `CancelDeviceSetting`, `DeleteDeviceSetting`, `SplitScreenOperationStatus`, `VRStatus`, `EnableAOAP`/`DisableAOAP`/`PermittedAOAPDevice` (pairing).

---

## 2. Drawing on the dashboard screen (cluster) — fixed renderer, no "draw this" API [V]

The cluster (instrument screen behind the steering wheel) is drawn by **`MIDDraw`** with **OpenGL ES**, fed by data — **there is no "paint this image here" service API**.

**Renderer:** **`MIDDraw`** (early.ifs, **48 MB**) = the cluster's drawer:
- **GLES:** `libGLESv2.so.1`, `eglGetDisplay`, `glDrawArrays`, `glDrawElements`, `glTexImage2D`, `glCompressedTexImage2D`, `glAttachShader`, `glGetUniformLocation`; QNX screen module (`screen_get_display_property_iv`).
- **Draws (icons/gauges):** `volume_icon`, `temp_icon`, `speed_limit_icon`, `speed_limit`, `eco_gauge_area`, `eyesight_draw01..12`, `dms_user_icon`, `eye_alk_icon`, `rab_wrn_icon_fix`, `vr_change_icon`, `telcallerdisplay`, `si_icon_state`, `navi_direction_icon`, `navi_road_shield_icon`, `navi_guide_icon`.
- **AA/CarPlay navigation on the cluster:** `aa_navi_guide_next_turn_info_icon_flag`, `cp_navi_guide_next_turn_info_icon_flag`, `navi_imagepath`.
- **Fonts:** `C:/wtle/fontdata/`.

**Data path to the cluster:**
- **`libdispmet.so`** — `DISPLIB_Met_Init/Send/End`, `Displib_met_getMeterMidFd`, `Displib_met_setMeterMidFd`, `displib_met_notify_recv_data`, `displib_met_receive_thread`, `C_ConvertRcvIdBytePos`/`C_ConvertSndIdBytePos` → writes to the meter display via `devc-metermid`.
- **`libdispcan.so`** — `DISPLIB_Can_Init/Send/Fin`, `Dispcanlib_canStart/canSend/canRecvThread`, `DISPLIB_Can_SetIgStatus`, `DISPLIB_Can_AddFailCheck` (CAN→display).
- **`libdispdiagcan.so`** — diagnostic CAN (`DISPLIB_DiagCan_Read/Write`, `G_UART_RECIEVE_THREAD`, callbacks).
- **`libMeterAppSvcsvcontainer.so`** (`metersvc`) — cluster layout/gauge control: `SetECOgaugeAreaDisplayInformation`, `ECOgaugeAreaDisplayInformation`, `SetMetLayoutState`, `DispMetLayoutState`, `DispMetLayoutChangeFunctionPresent/Validity`, `StatusAreaDisplayInformation`, `StatusAreaDisplayChangeFunctionPresent`, `SetBoostPeakResetInformation`, `DispMetBoostPeakResetFunctionPresent`, `SetTBTInterruptDisplayChangeInformation` (turn-by-turn), `TBTInterruptDisplayChangeFunctionPresent`, `SetCstmUnitInfo`, `SetIssSWInfo`, `SetVdcSWInfo`, `SetXModeSWInfo`, `DispMetMapDispState`/`DispMetMapFpsState` (map on cluster), `MeterEcuVersion`.
- Binaries: `MeterCore` (early), `MeterService` (basefs, 5.5 MB), `devc-metermid` (driver, early).

**Feasibility [I]:** the cluster is a **fixed renderer with a defined set of icons/gauges/layouts**. There is no service function to draw arbitrary content. To get custom content onto the cluster:
- **(a) Clean path (existing data):** feed the already-existing gauges/icons/layout via `MeterAppSvc` + `libdispmet`/`libdispcan` (e.g. change icon states, layout, ECO gauge, units). That is what the HU normally does.
- **(b) Mod path:** patch `MIDDraw`'s resources/code (icons, fonts, GLES textures) — firmware modification, no API.
- There is no "draw this image/bitmap freely on the cluster" option as a service.

**Detail (what exactly is controlled) [V]:**
- **`MIDDraw` is a self-contained GLES renderer:** no external image resource paths (`.png`/`.bmp`/icon directories) were found — the icons/gauges (`volume_icon`, `eco_gauge_area`, `eyesight_draw*`, `speed_limit_icon`…) are **graphics embedded in the binary** (GLES drawing routine identifiers + textures). Its "paths" are only IPC/synchronization: `/dev/MeterCom` (data path to the meter), `/dev/shmem/platform/firstMeterDrawing`, `/dev/shmem/platform/meterready`, `/semMeterDraw`. → Changing cluster graphics = **patching MIDDraw** (hard), not replacing resource files.
- **Control surface = `MeterAppSvc` display structures:** `ECO_GAUGE_AREA_DISP_INFO` (+`_FUNC`), `CSTM_UNIT` (units), `MET_BOOST_DISP_STATE_INFO`, `ISS_OFF_SW`, `SetMetLayoutState`/`DispMetLayoutState` (layout), `StatusAreaDisplayInformation`, `SetTBTInterruptDisplayChangeInformation` (turn-by-turn), `DispMetMapDispState`/`MapFpsState` (map), `SetVdcSWInfo`/`SetXModeSWInfo`/`SetIssSWInfo` (switches), `MeterEcuVersion`. Sent via `libdispmet` (`DISPLIB_Met_Send`) / `libdispcan` → `/dev/MeterCom` / `devc-metermid`.
- **Conclusion:** for "painting" on the cluster, the realistic option is **feeding these structures** (icon states, gauges, layout, units, TBT) — that is what the HU does. Custom graphics content = MIDDraw mod.

**Concrete data flow (RE of libdispmet + MIDDraw) [V]:**
- **`DISPLIB_Met_Send(id, data_pointer, cnt, hitCount)`** (libdispmet, 0x17e0): validates parameters (`Parameter error! id/snd_num/pointer/hitCount`), builds a large struct on the stack and writes to the **"MeterMiddle" fd** with retries (`MeterMiddle send success/failure! ret/cnt`, `send retry out! cnt/ret_code`). The fd is set via **`Displib_met_setMeterMidFd`** / read via `Displib_met_getMeterMidFd`; there is a recv thread (`displib_met_recv`, `displib_met_notify_recv_data`, `rcvSettingInfo.pRecv_data`).
- **Device = `/dev/MeterCom`** (driver `devc-metermid`, early.ifs). MIDDraw opens it with `middle_open` (`middle_open success. fd=%d try_count=%d`, `@middle_open re-open!`).
- **MIDDraw** draws on screen via **`/dev/screen/0/blt-%d`** (QNX screen blit) + syncs with `/dev/shmem/platform/{firstMeterDrawing,meterready,screen_initialized}`. **Icons/gauges are numbered textures** with an RM API: `RMreference_get_texture_by_number(texid)`, `RMtexture_get_bitmap(texid)` (GLES: `glGenTextures`/`glBindTexture`/`glTexImage2D`/`glCompressedTexImage2D`). There is **`navi_imagepath`** (navigation image path) and `image/gif0!0`. `pps %s open ok fd=%d` (PPS objects).
- **Implication:** the cluster is **data-driven** — you send `(id, data)` to `/dev/MeterCom` and MIDDraw renders with its numbered textures (RM). There is no "dump this bitmap"; for custom content you would need (a) the existing `id`s/structures, or (b) modding MIDDraw's RM textures (resource bank in a file or embedded? — **GAP**: RE of the RM API `RMreference_get_texture_by_number` to know whether the textures are patchable).

---

## 3. Radio wallpapers — HMI views (.swf/.xml) + AnimationManager; no "set wallpaper X" API [V]

The radio's background/screens are the **HMI views** (`.swf` + `.xml` files), rendered by the windowing system (QNX `screen` + EGL/GLES + ION buffers, via `AnimationManager`/`windowrouter`/`ViewManager`). **There is no "change the wallpaper to image X" service function.**

**Drawing/windowing system:**
- **`AnimationManager`** (QNX) = HMI window/animation system: QNX **screen** module (`screen_create_window`, `screen_create_context`, `screen_set_window_property_*`, `screen_join_window_group`, `screen_share_window_buffers`, `screen_flush_context`) + **EGL/GLES** (`eglCreateWindowSurface`, `eglDestroySurface`, `glDrawElements`, `glCompressedTexImage2D`, `glViewport`) + **ION image buffers** (`ionImage` — QNX contiguous memory allocator). Service operations: `_CreateAnimationWindow_Reply`, `_PlayAnimation_Reply`, `_StopAnimation_Reply`. Draws background images: `fail draw background image. skip draw background... imgindex==skipindex`.
- Service library: `libAnimationManagersvcontainer.so` (`CreateAnimationWindow`, `PlayAnimation`, `StopAnimation`, with `EnumAnimationType`, `windowgroup`).
- Routing/windows: `windowrouter` (QNX, 1.8 MB), `ViewManager`/`LayerManagerControl` (Linux), `libLayoutControlServicesvcontainer.so` (`SwitchLayer`, `LayerConfiguration`, `_LayerInformation`, `_SurfaceInformation`), `libPopupServicesvcontainer.so`, `libSVGVideo.so` (video windows `_VBlind_*`, `_VWBuilder_*`).

**Where screen content lives:**
- **HMI views:** `usr/etc/hmi_contents/VIEW_MODE_*.swf` + `VIEW_MODE_*-app.xml`. **Confirmed [V]:** the `-app.xml` is an **Adobe AIR descriptor** (`xmlns="http://ns.adobe.com/air/application/3.8"`, `<id>VIEW.MODE.APPS</id>`). The `.swf`s are **uncompressed Flash SWF** (header `FWS`+version 21+length) whose content is **XMP metadata `asc:compiler` (ActionScript Compiler 2.0.0 build 353981) + ActionScript bytecode** (class/method strings). **HMI stack [V]: Adobe AIR 3.8 + Feathers (UI, `feathers.themes.BasicTheme`, `feathers.controls.Button`) + Robotlegs/bender (MVC, `robotlegs.bender.framework.api`, mediatorMap).** The `adobeair` component starts on the HU. → The `.swf`s are the **logic** of each view; component `adobeair` + `air_hibernation.dat.lz4`.
- **Design/wallpaper assets [V]:** `usr/etc/hmi_contents/resource/design/VIEW_MODE_*/` contains **TexturePacker atlases**: `Design_*.xml` (`<TextureAtlas imagePath="*.png">` + `<SubTexture name= x= y= width= height=>`, header "Created with TexturePacker codeandweb.com") + **binary `.atf` files** (header `ATF\0`+version; 134 total; "Gradation_Rightwhite/Downwhite" variants = gradient backgrounds). The referenced `.png`s **are not loose** (only 2 PNGs in the whole tree) → the atlas pixels are in the `.atf` or embedded in the `.swf`. Wallpapers are referenced as assets: `appsMenu001_t1BackGround_img` (component `GeneralImage`), `*Assets` classes in `resource.design.VIEW_MODE_*` (`AppsAssets`, `AndroidAutoAssets`), theme `BasicTheme`/`defaultTheme`. Other resources: `resource/dayNightMode/` (day/night theme), `resource/allWords/` (multilingual texts jp-ja/jp-en/us-fr/us-en/us-es), `resource/TextFormat/`.
- **How to change wallpapers [I]:** replace the design assets (`resource/design/VIEW_MODE_*/` `.atf`/`.xml`, TexturePacker atlas — requires a `.atf` decoder/editor) or edit the `.swf` (Flash/AIR tooling). The day/night theme (`dayNightMode/`, Feathers `BasicTheme`) is the most accessible appearance lever; the MySubaru/SmartAccess HTML UI (`localhtml` + js/css/images) is the most open surface (but it is a specific app, not the general HMI).
- **Wallpaper located exactly [V]:** `resource/design/home/Design_Home.atf` (**4 MB**) + `Design_Home.xml` — the atlas declares `imagePath="Design_Home.png"` with SubTextures: **`Home_Background_Top` (800×480)**, **`Home_Background_Bottom` (800×480)** (= screen resolution), `Home_Background_Caution_Base` (400×240), `Home_St33_TYT_Background_*`, and icons `Home_SwIcon_AM/Android/Apps/AUX/AVH/BSD_RCTA/Add…` with states `_nml/_dis/_exe/_dec` (normal/disabled/pressed). Also `Design_Home_1.atf` (4 MB) and `Design_Home_2.atf` (1 MB). **132 atlas `Design_*.xml` in total** spread across `resource/design/`, **with variants by vehicle grade** (`High/`, `Mid/`, `High_plus/`, `HIGH_MID_GRADE/` — e.g. `VIEW_MODE_ANDROIDAUTO/HIGH_MID_GRADE/`). `.atf` = **Adobe Texture Format** (signature `ATF\0`; payload with compressed blocks, repetitive in flat areas = gradient backgrounds) — texture format from AIR/Stage3D/Starling, consistent with the Feathers stack.
- **Concrete replacement path [I]:** decode the `.atf` (Adobe AIR SDK: `png2atf`/`atfencode` are the official encoders; the format is documented in the Starling ecosystem) → PNG → edit SubTexture `Home_Background_Top/Bottom` → re-pack the atlas with TexturePacker → **re-encode to `.atf`** and replace the file (keeping the atlas `.xml` coherent). Firmware mod: replace `Design_Home*.atf` on the corresponding partition.
- **Concrete background resources:** `usr/etc/smartaccess/sdl/hmi/img/SDL_BG.png` (Starlink/SDL background), `usr/etc/mysubaru/localhtml/Test_Server_localhtml/LocalContents/images/localbg.png` + `js/`/`css/` (the **MySubaru/SmartAccess UI is HTML/JS/CSS/PNG** — more accessible, but it is the MySubaru app, not the main HMI).

**Appearance settings that DO exist (not wallpapers):** `SystemSetting`: `LineColor`, `IconLanguage`, `SenceLevel`, `SetKeyLayout`, `SetKeepScreen`. `VehicleCustomization`: `DspInfo_AmbientLighting`, `DspInfo_AutoLightSensitivity`, `DspInfo_GreenLight` (lighting/color). `Personalize`: driver profiles (`CurrentProfile`, `DriverProfileInfo`) — not wallpapers.

**Feasibility [I]:** "changing the radio wallpapers" = **replacing/patching the HMI view resources** (`.swf`/`.xml` in `hmi_contents`) or the background PNGs (SDL/MySubaru). The HMI is drawn by `windowrouter`/`ViewManager` (Linux) + `AnimationManager`/windowing system (QNX). There is no "set wallpaper" function; the wallpapers are **embedded in the view resources**. Customizing = resource mod (replacing `.swf`/`.xml`/`.png`), which is firmware modification, not an API call. The **most accessible** surface is the MySubaru/SmartAccess HTML UI (`localhtml` + js/css/images), but it is a specific app, not the general HMI.

---

## Summary — customizing the radio

| Goal | Possible? | Why / how |
|---|---|---|
| **Wireless AA** | **GR86: no; Subaru CP1.5: yes** → port [V] | The GR86 only does AA over USB (AOAP/AOA), without WiFi/TCP transport. But the Subaru **CP1.5 (FM1W)** package ships the wireless stack (`libaauto-tcp-transport.so` + `libTelWifiServicesvcontainer.so` + `WifiReconnectingStatus`). Same hardware family (ADIT/CP1) → porting is the path. See `2026-12-16-wireless-aa-cp15-subaru.md`. |
| **Drawing on the cluster** | **Only via existing data or mod** [I] | `MIDDraw` (GLES) is a fixed renderer of icons/gauges/layouts. No "draw this" API. Clean path = feed `MeterAppSvc`/`libdispmet`; mod path = patch `MIDDraw`. |
| **Wallpapers** | **Resource mod only** [I] | Wallpapers are HMI views (`.swf`/`.xml` in `hmi_contents`) + background PNGs (SDL/MySubaru). No "set wallpaper" API. Customizing = replacing resources. The MySubaru/SmartAccess HTML UI is the most accessible surface. |

**Honest conclusion:** all three customization ideas collide with the HU's closed design: AA is wired-only, the cluster is a fixed renderer with no free-drawing API, and the wallpapers are embedded in view resources with no change API. What **does** exist: (a) the complete wired AA stack (functions listed), (b) the cluster data paths (icons/gauges/layout via `MeterAppSvc`/`libdispmet`), and (c) identifiable view/wallpaper resources (`.swf`/`.xml`/`.png`) for a mod. Any deep customization requires **modifying the firmware** (resources or code), not invoking service functions — and it carries risk (the HU may fail to boot; keep an original dump, cf. CONTRIBUTING §5).