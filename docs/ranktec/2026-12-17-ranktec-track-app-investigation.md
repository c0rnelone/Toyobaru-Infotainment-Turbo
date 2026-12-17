# RankTec "Track" App — Deep Investigation (F4) and Replication Plan

**Date:** 2026-12-17 · **Scope:** RankTec Track app (rear camera on HU + RaceChrono Bluetooth integration) and how we would replicate it on our GR86 (EU, Denso CP1, `TG7CMM130-680`, project `CP1CCU`).
**Method:** offline corpus analysis (QNX `basefs` v11, Linux rootfs v14, DLT exports from our own car) + web research (RaceChrono docs, Toyota/Subaru brochures, RankTec's own Reddit thread). Nothing flashed, no repo/corpus modified.
**Convention:** **[V]** directly verified (path/symbol/log cited) · **[I]** inference · **[GAP]** no evidence yet.
**Companion:** `2026-12-17-ranktec-feature-inventory.md` (F4 family summary), vendor notes (not versioned) (`ranktec.md`, `denso-iap2-cp15.md`).

---

## TL;DR verdicts

1. **Our HU family has a full rear-camera pipeline — on the QNX side** (ADV7280M analog + GMSL digital capture → MIPI-CSI → Intel IPU4 → libSVGVideo compositing → LCD), and **it is alive in our car's DLT**: reverse-gear events, camera-view requests and 245 successful video-capture start/stop cycles are logged [V]. EU GR86 spec includes a reversing camera as standard [V web]. Physical camera on our unit: 10-second visual confirmation pending (next step), but every software/config signal says equipped [I].
2. **The Denso CP1 board does have video input** at design level (two camera sources configured: `RearCameraLVDS` 1280×720 and `RearCameraNTSC` 720×507) [V configs]. Which decoder is populated on our board (NTSC vs GMSL) is [GAP]; one log line says `decoder(2) not loaded` [V].
3. **RankTec's Track app almost certainly reuses the OEM camera pipeline** (control + overlay), not custom camera hardware: no camera hardware in their product line, and the OEM reverse-switching already exists [I from kanban + corpus].
4. **Our HU's Bluetooth is a Denso-proprietary stack on the Linux side** (`proc_tel` + `libbtads/btam/btavm` + `libsppif` (SPP!) + `libcim` HCI over the hydra bridge `/dev/ptap`), with BlueZ 5.41 present but **dormant** on GR86 v14 (CP1.5 does run it) [V]. svcontainer client APIs for BT device/telephony/audio are linked by AA/CP/tel platform services on Linux — the app-accessible surface [V].
5. **RaceChrono's external-device protocol is public and documented**: the RaceChrono **DIY BLE API** (service `0x1FF8`, characteristics for CAN/GPS/**Monitor**). For "driving data + speed displayed on the HU", the HU must act as a **BLE peripheral (GATT server) with the Monitor feature**, and the phone's RaceChrono app (central) pushes lap/speed/delta values [V web + I direction analysis].
6. **Linux-side video decoding**: no FFmpeg, no software H.264; hardware decode available via Intel MediaSDK (`libmfxhw64`) + VAAPI (`iHD_drv_video.so`) + `libgstmfx` GStreamer plugin; the OEM camera path needs **no decoding** (raw UYVY/RGB888) [V].
7. **Biggest unknown for replication:** how a third-party app gets BLE-peripheral (GATT server/advertising) access on this HU — the radio is not directly wired into the Linux guest (no `btusb.ko`, no HCI in kernel) [V], so RankTec's exact path is [GAP]. This is the #1 target for the Plan-A sniff + BLE sniffer.

---

## 0. What RankTec declares (verbatim sources)

### 0.1 Kanban (`ranktec-re/page_dev_3.html`, `page_dev_2.html`, `page_store_development.html`; all items last updated 2026-12-07 13:35 UTC+8) [V]

| RTI | App/ver | Status | Title (zh) | Body (zh) | EN gloss |
|---|---|---|---|---|---|
| **RTI-000004** | Track 0.4.0-rc.4 (2026-10-23 13:49) | RELEASED | Track 后摄画面优化 | 改善后摄画面、信息显示和倒车切换体验。 | "Track rear-camera view optimization — improves rear-camera view, information display, and reverse-switching experience." |
| **RTI-000023** | Track 0.5.0 (2026-10-25 21:10) | RELEASED | Track 接入 RaceChrono 数据 | 支持 RaceChrono 蓝牙连接、行驶数据与速度显示，并优化退出重连和无线 CarPlay 共存体验。 | "Track ingests RaceChrono data — supports RaceChrono Bluetooth connection, driving data and speed display; optimizes exit-reconnect and wireless-CarPlay coexistence." |
| **RTI-000050** | Track 0.5.1 | RELEASED | Track 蓝牙连接与共存体验优化 | 修复 Track 连接蓝牙设备时偶发未就绪，以及与无线投屏同时使用时的连接冲突。 | "Fixes Track BT device connection occasionally not-ready, and connection conflicts when used simultaneously with wireless projection." |
| **RTI-000059** | Track | TESTING | Track 连接与后视画面稳定性优化 | 进一步改善 Track 蓝牙重连、开机恢复及后视画面退出的稳定性。已完成开发，正在进行发布前的最终测试。 | "Further improves stability of Track BT reconnect, boot recovery, and rear-view exit. Dev complete, final pre-release testing." |

Reading: Track = one app combining **(i)** rear-camera view with info overlay and reverse switching, **(ii)** RaceChrono-over-BT driving data/speed display, **(iii)** careful BT lifecycle (reconnect, boot recovery) and coexistence with wireless projection.

### 0.2 Public guide (`ranktec-re/guide.html`) [V]

**Zero** Track/camera/RaceChrono/Bluetooth technical content — the guide covers only registration, hotspot (`1234567890`, 2.4 GHz), bind, iPod activation ritual, install channel, and safety FAQ (the single "parking" hit is "avoid underground parking garages" cellular advice). No camera hardware is mentioned anywhere in the guide, store pages, or product line (Key `app-installer-max` + OBD `ranktec-obd` only — `2026-12-17-ranktec-feature-inventory.md`).

### 0.3 RankTec's own words (Reddit `t3_1ydazjf`, u/Careless-Leg7311, 2026-12-05; read via a Reddit public-API reader) [V]

- Post: "1. wireless carplay&android auto. 2. head unit&cluster gauges. **3. Track app.**"
- "This USB device can be used to install custom applications onto the **Linux-based head unit**. These custom applications run directly on the system…" → Track runs on the Linux guest side.
- Developed on "factory head units from a 2022 BRZ and a 2025 BRZ… same hardware" → same Denso CMM platform as ours.
- u/PuzzleheadedCard8718: Rednote (Xiaohongshu) username **"Ranktec"** hosts Chinese demo videos "…like OEM headunit can use Racechro[n]…" → primary visual source for how Track behaves (not yet reviewed; next step).
- Third-party review video: YouTube `SFQMUuzAs44` "brz/gr86 车机增强大师 介绍&评测" (channel "Six mb"; description tags only: #gr86 #brz 改装 #diy 车机) [V oembed].

---

## 1. F4-a — Rear camera on the HU (RTI-000004 / RTI-000059)

### (a) What RankTec declares

Only the kanban lines above: rear-camera view optimization, information display, reverse-switching experience, and rear-view **exit stability** (RTI-000059: "后视画面退出" = exiting the rear-view screen). No hardware declared; no camera SKU sold. The phrase "倒车切换" (reverse switching) matches the OEM behavior of auto-showing the camera when reverse is engaged.

### (b) What we know about our HU — evidence

#### b1. The camera pipeline exists in firmware and lives on the **QNX side** [V]

Source: `fw-intake/basefs_unpacked_g86.img` (QNX v11 basefs, GR86 HU family) + `fw-intake/basefs_ls_g86.txt` + `docs/architecture/2026-12-16-hu-architecture-map.md` §2/§11 (repo).

- `usr/bin/cam` — camera daemon, 693,632 B [V ls].
- `usr/lib/libCameraServicesvcontainer.so` (548,976 B, 1,111 exports) — `camera::CameraServiceService`/`CameraServiceUser`, 28 members each: `CameraConnectNti`, `CameraConnectNtiAsk/StartAsk/StopAsk`, `CameraStateNti`, `CameraSetting_Status`, `GuidelinePosSet_Req`, `GuidelinePosInit_Req`, `GuidelinePosChgSw_Nti`, `RCamDelayCtrl_Status`, `Set_RCamDelayCtrl`, `SetCamCstmRab`, `SetCamCstmSonar`, `CamCautionDisp_Status`, `Set_CamCautionDisp`, `Set_StaticGuideLineDisp`, `SteeringGuideLineDisp_Status`, `ModeCameraHide_Req`, `DiagCamViewDisplay_Req`, `DiagCamViewCancel_Req`, `CameraDiagSettingsInit_Req` [V `docs/hu-functions-map.json`]. **Note: control/state API only — no frame-export operation.**
- `usr/lib/libCapturingServicesvcontainer.so` — `viewmanager::CapturingService`: `ImageQualityState`, `NotifyDispInfo`, `RequestScreenOff`, `DisplayOffNotification` [V hu-functions-map].
- Capture backends: `libcapture.so.1` → `libcapture-board-apollo-lake-fhi.so.1` (37,373 B — **Intel Apollo Lake "FHI" board**), `libcapture-videosource-GmslDeserializer.so.1` (33,328 B — **GMSL digital camera-over-coax deserializer**), `libadv7280m-capture-decoder.so.1` (37,424 B — **ADV7280M analog CVBS→MIPI decoder**), `libcam_if.so` [V ls + architecture map §11].
- `usr/lib/libSVGVideo.so` (291,080 B, 757 exports) — video compositing ("video windows `_VBlind_*`, `_VWBuilder_*`", architecture map §7) [V].
- Boot config `etc/slm-config-cam.xml` [V extracted verbatim to `analysis-scratch/track-inv/qnx-cfg/slm-config-cam.xml`]: module **`fhi-cam-init`** = `i2c-6` (wait `/dev/i2c6`) + **`ipu4 -U 0:0`** (Intel IPU4 image pipeline) + `DeviceService`.
- Video configs `etc/vcapture/svg_video_device_config.xml`, `svg_video_capture_config.xml`, `svg_video_display_config.xml` [V extracted verbatim]:
  - display `LCD`, signal device **`MCSI`** (MIPI-CSI capture);
  - source `RearCameraLVDS`: capture RGB888 **1280×720**; input_media id 0, `input_port=1`, RGB888→RGBX8888, stride 5120, timeout 1000 ms, `timeout_color`/`loss_color` = **0xff0000ff (blue)**, heartbeat 20 ms, `fiximg_check=1`;
  - source `RearCameraNTSC`: input_media id 1, `input_port=0`, **UYVY 720×508→720×507**, stride 1472;
  - display output port 1, UYVY 720×507.
  - → **No compression anywhere in the camera path** (raw formats end-to-end).
- Camera UI assets `usr/etc/cam/DesignData/BGM/*.png`: caution messages ("Rear/Directly/Brake/Behind") in **28 languages including `es_es`** (`Behind_es_es.png`, `Brake_es_es.png`, `Directly_es_es.png`, `Rear_es_es.png`), RAB (Reverse Automatic Braking — Subaru feature) toggle buttons `Base_Sw_General_btnRAB_*`, BSM icons [V ls] → the camera UI is a multi-market build; Spanish present.
- basefs strings [V]: `media_name="RearCameraLVDS"/"RearCameraNTSC"`, `SVG_VIDEO_REAR_CAMERA(LVDS)/(NTSC)`, `ntscDecoder_ReadCameraDetectionBits`, `"Camera detection status(%d)"`, `"ADV7280:"`, GMSL-deserializer register retry loops, `/dev/shmem/cameraready`, build paths `…/MR3_2208_ms2midnam_qnx_cam_XM_build/qnx/cl/src/cl_camera.c` and `…/diag_service/qnx/du_process/service/cameraservice_user.cc`.
- Linux guest side: `etc/camera/libcamhal_profile.xml` + `usr/lib64/libcamhal.so`, `libia_camera.so`, `libgsticamerasrc.so`, `libCameraServicesvcontainer.so`, `libCapturingServicesvcontainer.so` exist too — **Intel BSP heritage** (profiles reference Intel reference boards: "mondello", "adv7481 on GP MRB", sensors ov13860/imx185/imx274/ov10640/ov10635-vc) [V]. **The Linux kernel has no camera support**: no `uvcvideo`/V4L2 module in the tree (`drivers/media` = DVB tuners only) and none in `modules.builtin` (only i2c-core/designware, backlight, fbdev) [V]. → The working camera path is the QNX one; the Linux Intel camera stack is dormant/BSP leftover [I].

#### b2. The pipeline is ALIVE in our car's DLT [V]

Source: `fw-intake/pi-backup/drec_12dic_noche/CP1CCU_DREC/20261212215130/{qnx,linux}/` (our car, Dec-12 export; extracted to `analysis-scratch/track-inv/dlt/`).

- **`DN_DISP_CAM.282-311`** (QNX appid, Jan-2018→Dec-11 span): camera service running continuously.
  - Reverse signal received and acted on: `checkGetValueRev: rcv rev_off/rev_on`, `Caminf_collectCamInfo:REV Confirm(rev_sts=0)` ×348 / `(rev_sts=1)` ×239 → **reverse engaged 239 times during the logging window**.
  - Camera view requested: `Csvc_rcvRealCamView: G_ModeReq_type: 0 -> 1` ×169 (+ `255 -> 1` ×72, `1 -> 0` ×241); `Csvc_RequestMode() Cam:requestKind = 0x0002`.
  - Capture lifecycle OK: `Camhmi_video_view_camera_image:svgStartVideoCapture OK` ×245, `svgStopVideoCapture OK` ×245, `Camhmi_EventCall_OnVideoStreamStarted` ×241, `OnCaptureStopped` ×245.
  - Camera-type negotiation: `D_CAM_CAMERA_TYPE_START_NIT_ID` ×425; `S_CAM_CAMTYPE_START_NTI (cam_sys_kind=0x01, opt_cam_info=0x00, handle_info=0x01, vehicle_type=0x05)`; `Cam_set_current_camera_type: camera_type: 0->1` ×216; `Caminf_setCamSysKind (vi=1 view=1 kind=1)` ×216.
  - Vehicle config constants: `caminf_getConstantData: camsys_info = 1, car_info = 3, vehicle_height = 2, car_type = 8, dest_info = 4, tm = 1, handle = 1` ×469 → **`camsys_info=1`: our unit is configured as camera-equipped** [I: semantics inferred].
  - Guidelines: `Cl_init_guideline_data: LineUP=10 (CarType=5, DispType=1)` ×216; `S_CAM_DRAW_DESIGN_REQ (design_kind=0x00 … caution_param=0x01)` ×245 → the camera screen draws design overlays (caution graphics) — exactly the layer RankTec's "信息显示" would extend.
  - Camera-service CAN: `cam rcv can id:0x0325 / 0x0228` with `can_fail_state err` ×125 each and `can_fail data err(can rcv data:0x00ff)` ×224; `Caminf_getVehicleInfo: get_vehicle_signal_vsi error(ret=-10)` ×353. (Repo cross-check: collaborator multi-bus logging never observed 0x228/0x325 circulating — conditional/market-dependent signals, `vehicle-data-app-feasibility.md` §11.)
  - `/dev/shmem/platform/cam_capture_ready created` ×210.
- **`DN_LIBSVGV.825-852`** (libSVGVideo compositing): `CaptureMain::setSourceStatus() status … -> …` ×191 (transitions 0→1, 0→2, 1→0…), `Grp_camera` ×130, `captureDriver_->start` ×97, `onCaptureStarting/Started/Stopping/Stopped` ×97/97/98/98, `[SVGV API]svgStopVideoCapture()` ×98, `BlindWindowScreen::showScreenWindow()` ×126 → **capture actually starts/stops per reverse event and source status changes** [I: status values not decoded — GAP].
- **`DN_BSP.105`**: `capture_get_property_i(1123): decoder(2) not loaded.` ×2 (context `CAM`/`2QBCC`, interleaved with `uart_io_close … no=2/4` from `URTM`) → one capture-decoder slot is not loaded on our unit; consistent with only one of {ADV7280M, GMSL} being populated/used. Which id maps to which decoder = [GAP].
- **`DN_DISP`** (QNX): `tmd_main_CamImageSet enable_Backlight_on success!` ×122 + `EN_TMDLIB_COMMANDID_CAM_IMAGE_SET/CANCEL` → camera-image display commands handled by TMD (early.ifs `tmd`/`libtmd.so`) [V].
- **`linux/DN_TEL.304-313`** and **`linux/DN_BTA.37-83`**: see §2 — BT telephony and A2DP alive on the Linux side.
- Caution: `DN_BTNP` (QNX) is **not** Bluetooth — its content is steering-wheel/button publishing (`RSW1/RSW2/ST-SW/ESW "Send to Linux"`, `VOL UP/DOWN cnt`, context `BTNP2ABTC`, `ButtonPublisher socket connected`) [V content]. Do not confuse it with BT appids.

#### b3. Does the car have the physical camera? Market evidence [V web]

- **Toyota UK GR86 brochure (Jul 2023, `GBNGV-0720B-GR86`)**: single grade; main features include "**Reversing Camera**"; safety table marks "Reversing Camera = Standard" (+ RCTA-B, BSM). `toyota.co.uk/content/dam/toyota/nmsc/united-kingdom/brochure/gr86.pdf`.
- **Toyota UK Mag (Apr 2022, EU launch)**: equipment list includes "Reversing camera with Rear Cross Traffic Alert"; "production for Europe is limited to just two years"; single model grade.
- **Subaru US BRZ brochures 2022/2023**: "Rear-Vision Camera" standard + Reverse Automatic Braking (RAB) — matches the RAB UI assets in our firmware's DesignData (shared CMM firmware carries Subaru features) [V+I].
- US: FMVSS 111 mandates backup cameras since May 2018 → all US GR86s have one [I].
- → **EU GR86 = reversing camera standard from launch** [V brochure]; our 2023 EU car: equipped [I, strong]. Firmware side already agrees: `camsys_info=1`, `cam_sys_kind=1`, active capture cycles ×245, `es_es` UI assets.
- **Definitive check (10 s):** shift into R and look at the CID (image vs blue screen — `timeout_color=0xff0000ff` is what a missing signal would show), or look for the camera lens above the license plate. [next step]

#### b4. Which HU variant carries it / video input on `TG7CMM130-680`

- The camera stack is in the **shared CMM QNX firmware** (v11 basefs analyzed = `gr86_rb_update_2022_GR86_HU_A_11.zip` family; our unit `TG7CMM130-680` is v11-generation per `docs/2026-12-15-observed-hu-software-versions.md`). The capture board lib is named `apollo-lake-**fhi**` and `slm-config-cam.xml` initializes `i2c-6`/`ipu4`/`DeviceService` unconditionally → **the HU board design carries camera input (both analog ADV7280M and GMSL digital paths) across the family** [V configs + I].
- No per-variant camera difference found anywhere in the corpus (catalog `docs/2026-12-16-gr86-hu-a11-a14-catalog.md` lists no camera-related payload differences) [V absence].
- Vehicle-level equipment (camera + harness) is trim/market dependent, not HU part-number dependent [I].
- [GAP] board-level confirmation of which decoder is populated on our specific board (`decoder(2) not loaded` hints one is absent) — needs board photos/schematic or the live DLT at higher log level.

### (c) How RankTec likely does it — and how we would

**RankTec's likely mechanism [I]:** Track runs on Linux (vendor statement §0.3). The QNX camera pipeline renders video; a Linux app cannot pull frames through the public API (CameraService exports are control-only [V]). What an app CAN do through the service bus (hydra bridge): request/control the camera view (the `CameraConnectNti*`/`ModeCameraHide_Req`/`GuidelinePos*` API family; DISP_CAM shows the mode request path `Csvc_RequestMode Cam:requestKind=0x0002`), and draw its own overlay window through the window/layer system (`ViewManager`, `LayerManagerControl`, `libLayoutControlServicesvcontainer` `LayerConfiguration`/`SwitchLayer` on Linux; `windowrouter`/`AnimationManager`/`libSVGVideo` on QNX — architecture map §7). "信息显示" = their overlay (speed/G/lap) on top of the OEM camera view; "倒车切换" = the OEM `rev_sts` trigger they stabilize (RTI-000059 "后视画面退出" = clean exit handling). Their runtime ("车机环境") demonstrably has deep HMI integration already (themes, wallpapers, cluster, boot animations) — window/layer access is proven inside their product family [I].

**Our replication options:**

1. **App path (recommended):** Linux-side app that
   - subscribes reverse/gear/speed via `libVehicleInformationServicesvcontainer` client (`ShiftPosInfo`, `VehicleSpeed`, `Rev`, `Pkb` — architecture map §5; precedent: `androidauto_ps` registers `SENSOR_GEAR`/`SENSOR_SPEED`/`SENSOR_PARKING_BRAKE` [V strings + feasibility doc §2]);
   - controls the camera view via `libCameraServicesvcontainer` client (RE needed for exact call sequences — how Director/ModeMediator/HMI invoke it; DISP_CAM traces give the message names);
   - renders the info overlay via the window/layer stack (RE of `ViewManager`/`LayerManagerControl`/`SwitchLayer` client usage from `carplay_ps`/`androidauto_ps`/HMI binaries);
   - **no frame access needed** (OEM renders video; we overlay).
   Effort: **high RE** (no public docs; svcontainer client pattern is systematic though — `docs/hu-functions-map.json` gives every member name), no firmware modification, reversible.
2. **Firmware path (QNX):** patch `cam`/CAMHMI design rendering (`S_CAM_DRAW_DESIGN_REQ` pipeline, DesignData PNG assets) to add overlay elements. Signed firmware (`.atf` repack path exists in repo), deep RE, high risk — only if the window-overlay path proves impossible.
3. **USB/aftermarket camera path: dead end on this platform** — the Linux kernel has no UVC/V4L2 support (no module, not builtin [V]); RankTec can't be doing this either without kernel injection (their runtime could, [GAP]).

### (d) Gaps

- [GAP] Physical camera confirmation on our unit (visual check).
- [GAP] `cam_sys_kind=1` / `camera_type=1` semantics → which source (LVDS vs NTSC) our car uses; `decoder(2)` identity; why `get_vehicle_signal_vsi error(ret=-10)` ×353 yet REV confirms still log.
- [GAP] Whether 0x228/0x325 (camera CAN IDs) carry anything on EU cars (collaborator never saw them circulating).
- [GAP] RankTec's exact overlay mechanism (window vs frame-tap vs QNX-side component in their runtime) — needs Key + sniff/RE of their package, or their Rednote/Discord answers.
- [GAP] Behavior of Track on camera-less cars (blue screen? feature off?).

### (e) Next steps

1. Owner: reverse-gear visual check (image vs blue) + photo of trunk lid camera lens. *(5 min)*
2. DLT session while reversing, with camera log levels raised if possible (`dlt-control` per-appid levels) → decode `setSourceStatus` values and `decoder(id)` mapping.
3. RE pass on `libCameraServicesvcontainer`/`libDirectorServicesvcontainer`/`libModeMediatorServicesvcontainer` clients as used by HMI binaries (Ghidra; member names already cataloged in `hu-functions-map.json`).
4. Watch RankTec's Rednote demos (username "Ranktec") + ask their Discord: does Track require the OEM camera? Does it work without? What does "信息显示" overlay (speed? G? lap?)?
5. If we buy a Key (Plan A): capture their install traffic + observe Track's runtime behavior (which svcontainer calls it makes — DLT export post-install would show `CSVC`/`CAM` traffic from a new appid).

---

## 2. F4-b — RaceChrono integration over Bluetooth (RTI-000023 / RTI-000050)

### (a) What RankTec declares

Kanban §0.1: RaceChrono BT connection, driving data + speed display on the HU, exit-reconnect optimization, coexistence with wireless CarPlay/projection, BT "not ready" and conflict fixes (0.5.1). Reddit: "OEM headunit can use RaceChrono…" (demo videos on Rednote).

### (b) Our HU's Bluetooth stack — is it accessible from apps? (task question 2)

#### b1. Where the stack lives [V]

- **Linux guest — Denso proprietary tel/BT stack, centered on `proc_tel`** (708,120 B, `usr/bin/proc_tel`, started by `tel.service` → `start_tel_service.sh`): NEEDED libs include **`libsppif.so` (Serial Port Profile interface!)**, `libbtads.so`, `libbtam.so`, `libbtavm.so` (BT audio delivery/manager), **`libcim.so`** (Connectivity Interface Module: strings `/BTModule/HCI`, `CIM_HCI_Async_ReqConnect/Send/Recv`, `BTMC_changeBtModuleMode`, `/BTArbit/CP100`, `/BTArbit/CP163`, `/WiFiStack/WiFi2`), `libwcp/libwccm/libwcm/libwcna/libwdms/libwhs` (wireless family), `libdcmbridge` (DCM telematics bridge), plus svcontainer clients `libConnectionServicesvcontainer`, `libTelephoneServicesvcontainer`, `libSmartphoneServicesvcontainer`, `libBluetoothAudioDeviceServicesvcontainer` [V objdump -p / strings].
- **HCI transport = hydra bridge, not a local controller:** `proc_tel` and `kns_btout` reference **`/dev/ptap`**; `hydra_proxy.ko`/`hydra_core.ko` register `ptap_service_driver_*` [V strings]. `proc_tel_init.sh`: GPIO 447 (`DCM_VBUS_PON`), `ldattach -e2s 921600 19 /dev/ttyS1` (bridge UART; same ttyS1 used by `kns_wifi.sh` → `hydra-synergy-reload-modules -p /dev/ttyS1 -b 921600`), GPIO 434 reset pulses (shared with WiFi module reset) [V scripts].
- **No BT kernel driver in the Linux guest:** no `btusb.ko` anywhere in the module tree, `modules.builtin` has no BT/HCI, live `DN_DMESG` shows no HCI attach [V]. `etc/kmodule_loader_cfg/bt-setup.conf` (modprobe `btusb` + `/sys/class/bluetooth/hci0` root:root 700) exists but **no unit references it** → orphan/BSP leftover [V grep].
- **BlueZ 5.41 present but dormant on GR86 v14:** `usr/libexec/bluetooth/bluetoothd` (strings `../bluez-5.41/`, profiles `hfp-ag`/`hfp-hf`/"Handsfree Audio Gateway", AVRCP/AVCTP, `a2dp_config: selected SEP`, HoG/GATT), `obexd`, `bluetoothctl`, `hciattach`, `hciconfig`, `rfcomm`, `libbluetooth.so.3.18.13`, `/etc/bluetooth/{input,network}.conf`, D-Bus `org.bluez.obex.service`, `bluetooth.target` (StopWhenUnneeded, no Wants), `obex.service` — **no unit starts bluetoothd** [V]. Contrast **CP1.5**: `/mnt/cp15lin/lib/systemd/system/aauto-bluetooth.service` runs `bluetoothd --compat` (BusName `org.bluez`, `ConditionPathIsDirectory=/sys/class/bluetooth`, WantedBy `bluetooth.target`) for AA wireless pairing [V] → the platform lineage supports BlueZ; GR86 v14 simply doesn't enable it.
- **QNX side owns the service APIs:** `libConnectionServicesvcontainer.so` (4,010,096 B, 6,675 exports: `ConnectBtDevice_*`, `AutoPairingBtDevice*`, `BtDeviceList`, `AddBtDevice`, `ConnectLatestHistoryBtDevice`, `ConnectWaitBtDevice`), `libTelephoneServicesvcontainer.so` (4,776,048 B, 9,304 exports: `CallStatus_Notification`, `AnswerIncomingCall_Instruct`, `AutomaticPhonebookTransfer_*` = PBAP), `libBTAudioSvcsvcontainer.so` (Play/Pause/TrackUp/TrackDown/Notify — AVRCP-like), `libBluetoothAudioDeviceServicesvcontainer.so`; `deviceBluetoothAddress` strings [V hu-functions-map + basefs strings]. No BT daemon binary in QNX `usr/bin` → QNX-internal BT implementation [GAP].
- **BT controller hardware candidates** (Linux `/lib/firmware`, multiple market variants): `BCM20702A1-0b05-17cb.hcd` (Broadcom), `CSR_4422666C/4422XXXX/XXXXXXXX_*.hcf` ×9 + `unitest_profile_CSRC9xxx_Cust_BGA.txt` (CSR), `mrvl/pcieuart8897_combo.bin` (Marvell 8897 combo: **WiFi PCIe + BT UART**); WiFi side confirmed Marvell: `wifi-setup.conf` loads `mwifiex_pcie`, renames `mlan0`→`wlan0`; `unifi_sdio` (CSR/Marvell SDIO WiFi driver, `CsrWifi*` symbols) + `csr_wifi_application` tool [V]. `kns_btout.cfg` = raw HCI test commands (`[kns_btout:HCI] sendn 03 0C 00 / sendv 00 FC 13 C2 …`) [V]. **Which chip is populated on our board = [GAP]** (board photos; no hci/USB-BT enumeration in live dmesg).
- **iAP2 has a Bluetooth transport plugin:** `libipod-iap2_bluetooth_plugin.so`, linked by `connectmanager_ps` [V objdump + `denso-iap2-cp15.md` ref] → Denso's own stack speaks iAP2-over-BT somewhere in the product line.

#### b2. It is live in our car [V]

- `linux/DN_TEL.304-313` (context `TELS2TL1C`): `Bluetooth P…` ×209, `l=TO:HFP` ×97, `MAP Connect…` ×3 → BT hands-free + message-access events logged by the Linux tel service.
- `linux/DN_BTA.37-83`: `a2dpp` (A2DP player) fully active — `a2dpp_init/startSocket/threadSocket` ×1166, `shm_open ok` ×1165, socket `connect ok` ×1165 vs `Connection refused` ×6523 (retry pattern), **SBC codec config** `u2rate=44100, u2channel=2, u2bit_pool=53, u2block_length=16, u2sub_band=8` ×739; contexts `BTAU2BTAC` ×70k, `TELS2A2DC` ×27k, `A2DP2A2DC` ×25k, `BTAU2A2DC` ×8k → A2DP sink path (QNX/bridge → Linux decode/play) confirmed working. `a2dpplayer.service` + `btaudio.service` (user `ivilinux`, `proc_launch.sh`) [V]; `/usr/etc/tel/a2dp/a2dpplayer_config.ini` = `10,32,BASE_playback,512000U,90000,32000U,24,0,0,500,80,4,5` [V].

#### b3. Accessible from apps? [V precedent + I]

- **Precedent:** platform apps on Linux link the same svcontainer client libs for BT functionality — `androidauto_ps` (Telephone+Connection+BluetoothAudioDevice), `carplay_ps` (Telephone+Connection+BTAudioSvc), `btaudio_ps` (BTAudioDevice+BTAudioSvc+Telephone), `proc_tel` (four), `connectmanager_ps` (iAP2 BT plugin) [V objdump NEEDED]. A third-party Linux app can in principle link the same clients over the hydra `service_bus` (the bus is reproduced on the guest side, `service_bus.ko` — architecture map §4). Identity/permissions for third-party appids = [GAP].
- **SPP (classic RFCOMM serial):** `libsppif.so` exists in the tel stack [V] → classic SPP capability is in the product; exposure to third-party apps = [GAP].
- **BLE peripheral/GATT server + advertising:** no public API found anywhere in the corpus [GAP]. This is the critical unknown for RaceChrono-style integration (see c).

### (c) What protocol does RaceChrono use over BT? (task question 3) [V web]

RaceChrono (the popular lap-timer app, Android/iOS) documents an external-device interface — the **RaceChrono DIY API**:

1. **Legacy `$RC2`/`$RC3`** — clear-text streaming protocol, "sort of a RaceChrono extension to NMEA 0183"; Android: **Bluetooth RFCOMM** and TCP/IP (Wi-Fi); iOS: TCP/IP only. Direction: **device → app** (feeding GPS/data INTO RaceChrono). Not suitable for showing RaceChrono data on the HU. (racechrono.com/article/2572 "Tutorial: DIY devices".)
2. **New DIY BLE API** (RaceChrono v7.4.0 beta+, Android+iOS) — the DIY **device** exposes one BLE service; the **app is the central/client** (github.com/aollin/racechrono-ble-diy-device README, fetched verbatim):
   - **Service UUID `0x1FF8`** (`00001ff8-0000-1000-8000-00805f9b34fb`); all encoded values **big-endian** unsigned unless stated.
   - **`0x0001` CAN-Bus main** (READ+NOTIFY): bytes 0-3 = 32-bit packet ID (**little-endian**, exception), 4-19 = payload 1-16 B.
   - **`0x0002` CAN-Bus filter** (WRITE w/ response): cmd 0 = deny all; cmd 1 = allow all + notify interval (ms); cmd 2 = allow one PID + interval + u32 PID.
   - **`0x0003` GPS main** (READ+NOTIFY): sync bits + time-from-hour-start (21 bits), fix quality + satellites, lat/lon (deg×10⁷, s32), altitude, **speed (km/h×100** with ×10/0x8000 fallback encoding), bearing (deg×100), HDOP/VDOP (×10).
   - **`0x0004` GPS time** (READ+NOTIFY): date/hour packed 21 bits; matched to 0x0003 via sync bits.
   - **`0x0005` Monitor configuration** (INDICATE+WRITE): the **device** INDICATEs commands — 0 remove all, 1 remove, 2 add incomplete / 3 add complete (**equation payloads** per racechrono.com/support/equations, RaceChrono Pro v6+ equation language: `raw`, `bytesToUint`, OBD/CAN variables, 64-bit floats), 4 update all, 5 update; the **app** replies WRITE with result (0 success / 1 payload out-of-sequence / 2 equation exception + type/position/length).
   - **`0x0006` Monitor values** (WRITE_WITHOUT_RESPONSE): the **app writes** the monitored values — `{Monitor ID u8, value i32}` tuples, max 4 per write (effective window ≤ 20 B); lat/lon in Monitor = deg×6,000,000 (note: different scale from GPS input).
3. **Ecosystem proof of the app→device direction:** ApexDuck 7" dash — "Timing data is streamed **back from RaceChrono to** ApexDuck, so lap times and the live delta … appear on the ApexDuck display in real time", channels `RACECHRONO_LAP_TIME`, `RACECHRONO_PREVIOUS_LAP_TIME`, `RACECHRONO_BEST_LAP_TIME`, `RACECHRONO_DELTA_LAP_TIME`, `RACECHRONO_LAP_NUMBER`, `RACECHRONO_SATELLITES`, `RACECHRONO_SPEED` (apexduck.pl/en/racechrono). GAINS "Telemetry Dongle Pro" documents service 0x1FF8 characteristics and the CAN-ID-request flow (gainsecu.com/telemetry-dongle-pro/developers). Pairing UX: RaceChrono → Settings → Add other device → **RaceChrono DIY** → Bluetooth list (racemeasureapp.com/racechrono).
4. **"RaceChrono Hub":** no official product by that name found in searches; third-party live-export projects exist (e.g., MagnusThome/Racechrono-LIVE-telemetry-data-export — live feed to a web server). Whether RankTec uses anything private = [GAP].

**Direction analysis for RankTec [I, strong]:** kanban says the HU **displays** RaceChrono's driving data and speed ("行驶数据与速度显示"). The only documented app→device data path in RaceChrono's public API is the **Monitor feature** (0x0005/0x0006). Therefore Track's HU side most plausibly **implements the RaceChrono DIY BLE device role**: the HU advertises service `0x1FF8` as a BLE peripheral with the Monitor characteristics; the driver's phone runs RaceChrono (central), connects as a DIY device, the HU INDICATEs its Monitor equations (speed, G, lap time, delta…), and RaceChrono pushes `{id, value}` writes to 0x0006 → Track renders them. A secondary possibility [I]: Track also implements the CAN feature (0x0001/0x0002) to feed the car's CAN data (speed/RPM/G — available HU-side via `VehicleInformation`) INTO RaceChrono for richer lap timing. The Rednote demo videos would settle which.

**HU-side requirements this implies:** BLE **peripheral/GATT-server + advertising** capability reachable from an app on this HU. Our stack evidence (§2b): classic profiles yes (HFP/PBAP/MAP/A2DP/AVRCP/SPP-lib), BLE peripheral = [GAP] — no public API in corpus; the radio is not Linux-direct (no HCI in guest kernel [V]). Candidate routes for us: (i) revive BlueZ on Linux **if** an HCI transport can be reached (unproven — CP1.5 precedent shows bluetoothd can run on this lineage, but GR86 v14's controller wiring is [GAP]); (ii) Denso CIM/libbt* vendor paths (RE); (iii) QNX-side component (their runtime might ship one — [GAP]); (iv) USB BT dongle — blocked by missing `btusb.ko` unless modules can be injected ([GAP]). **RankTec made it work on the same platform → a route exists; identifying it is a top sniff/RE target.**

### (d) How we would replicate (components, firmware vs app, effort)

1. **BLE DIY-device server on the HU** (the hard part, §2c): GATT server advertising `0x1FF8` + chars 0x0005/0x0006 (Monitor) [+ optionally 0x0001/0x0002 CAN feed]; equation definitions for the values we want displayed. Transport route = the [GAP] above. Effort: **unknown until the route is identified** — protocol itself is trivial (documented, byte-level spec in hand); BLE-peripheral access on Denso's stack is the risk.
2. **Track-style display on the CID:** same window/layer RE as F4-a overlay (§1c) — gauge/speed/lap view. Effort: high RE, no firmware mod.
3. **Coexistence manager:** BT arbitration with wireless CarPlay/projection sessions (RTI-000050's "connection conflicts" lesson). On our HU: wired CarPlay infra exists (`carplay.service`, `cplay-hostapd.service`, `connectmanager_ps` [V]); wireless CarPlay is exactly what RankTec's RTI-000017 (TESTING) is adapting for overseas GR86 — if/when we port it (repo `wireless-aa-port-plan.md`: CP15 flow = BT RFCOMM pairing → WiFi creds over BT → AP start → TCP session; GR86 receiver already carries `BluetoothPairing*`/`WifiDiscovery` protos [V repo]), the BLE/SPP + CarPlay-pairing sharing must be scheduled. Effort: medium.
4. **Cheaper alternative — "Track lite" without RaceChrono:** speed + G + gear **directly from the car**: `libVehicleInformationServicesvcontainer` client (`VehicleSpeed`, `GsHvInfo`, `ShiftPos`, `Rev`/RPM via CAN 0x040 bytes 2-3 per collaborator measurement — feasibility doc §11) → display on CID. No BT, no phone, no BLE-peripheral problem. Lap timing/delta would still need a GPS source: phone (RaceChrono) or an own GPS module [GAP whether HU has internal GPS — `kns_gpsant` utility exists; `androidauto_ps` `SENSOR_LOCATION`/`SENSOR_GPS_SATELLITE_DATA` are phone-GPS pass-through for AA, not proof of HU-internal GPS]. Effort: medium (vehicle-data RE already 80% done by the feasibility doc).

### (e) Gaps

- [GAP] BLE peripheral/GATT-server capability reachable from third-party apps (THE key unknown; also: which BT chip is populated, and its transport — USB? UART? QNX-side?).
- [GAP] ldisc `19` semantics of `ldattach -e2s 921600 19 /dev/ttyS1` (BT HCI over bridge? DCM? — no `ldattach` protocol table found in rootfs).
- [GAP] Whether QNX or Linux owns the BT radio (svcontainer servers on QNX + CIM/HCI client on Linux suggests bridge-mediated ownership; no QNX BT daemon binary found).
- [GAP] RankTec's exact RaceChrono role (Monitor-only vs Monitor+CAN feed) and transport (BLE vs classic) — Rednote videos / Discord / sniff.
- [GAP] `MAP Connect` detail (Message Access Profile) — which side runs MAP.
- [GAP] HU-internal GPS presence.

### (f) Next steps

1. Rednote demo review (username "Ranktec") + YouTube `SFQMUuzAs44`: look for the Track UI (camera overlay? lap/speed display? connection flow with RaceChrono).
2. Discord question to RankTec (already drafted topics in `ranktec.md`): does Track need the OEM camera; how does it connect to RaceChrono (BLE? which device role); EU adaptation plans for TG7CMM130-680.
3. BLE sniffer (nRF52840/ESP32) + phone running RaceChrono during a Plan-A Key install session: capture the advertising service/UUIDs and Monitor traffic → confirms §2c hypothesis byte-level.
4. Bench/rootfs work: try `modprobe btusb`-equivalent paths / inspect whether any HCI transport appears when the tel stack runs (needs live HU access — via installed runtime or serial).
5. RE `libsppif.so` + `libcim.so` (Ghidra) for SPP/BLE vendor commands — the likely app-accessible doors.
6. Decide Track-lite scope (speed/G/gear from VehicleInformation) as the no-BT fallback deliverable.

---

## 3. Video decoding on the Linux side (task question 5) [V]

- **No FFmpeg/libav*** in the rootfs (no `libavcodec/avformat/swscale`, no `ffmpeg` binary, no x264/x265/vpx/openh264) [V ls/grep].
- **GStreamer 1.x, 113 plugins** (`usr/lib64/gstreamer-1.0/`): **no H.264/H.265/MPEG-2 video decoder plugins**; present video-adjacent: `libgstjpeg.so` (JPEG codec), `libgstuvch264.so` (UVC H264 *capture*), `libgstvideo4linux2.so`, `libgsticamerasrc.so`, `libgstmfx.so` (**Intel MediaSDK plugin**), `libgstwaylandsink.so`, `libgstshm.so`, `libgstbluez.so`, `libgstsbc.so` (**SBC audio** — the A2DP codec, matching §2b2 config), demuxers (avi/flv/matroska/isomp4/dash), audio codecs (flac/opus/speex/vorbis/wavpack/theora-video) [V ls].
- **Hardware decode path exists:** `opt/intel/mediasdk/` (`libmfxhw64.so.1.24.x` hardware, `libmfxsw64.so` software, mfx_dispatch) + `usr/lib64/dri/iHD_drv_video.so` (Intel VAAPI driver, Apollo-Lake generation) + `libgstmfx.so` glue [V ls]. CarPlay video sink: `libcarplay-gstreamer.so` exists (its decoder element = [GAP] — presumably MSDK/VAAPI or internal).
- **Cinemo middleware:** `usr/lib64/cinemo/libNmeVideoMSDK.so` (+ `libNmeAudio*` AAC/FLAC/MP3/WMA, `libNmeEncoder.so`) — Cinemo NME media wrappers over MSDK [V ls].
- **OEM camera path needs no decoding:** raw UYVY/RGB888 end-to-end in QNX configs (§1b1) — compression is not involved anywhere in the rear-camera chain [V].
- **Kernel:** no V4L2/UVC (not in modules, not builtin) → no USB-camera or CSI capture on the Linux guest without kernel changes [V].
- **Implication for replication:** (i) reusing the OEM camera → no decode work at all (overlay approach); (ii) playing compressed video (files/dashcam/USB sources) on Linux → hardware MSDK/VAAPI route (`libgstmfx`), no software H.264 available; (iii) MJPEG sources (e.g., some USB cams) → `libgstjpeg` exists but capture side (UVC) is kernel-blocked anyway.

---

## 4. Cross-cutting: wireless-CarPlay coexistence context [V]

- GR86 v14 Linux has the full projection/wireless infra: `carplay.service` (ipod-auth.target, weston, mdnsresponder deps), `cplay-hostapd.service` (hostapd `/etc/hostapd/cplay-hostapd.conf`), `wifi-setup.service` (mwifiex_pcie → wlan0), `connectmanager.service` (iAP2 gadget/role-switch libs, libusb), hostapd/wpa_supplicant/dnsmasq binaries [V ls/units].
- CP1.5 wireless-AA precedent (repo `docs/2026-12-16-wireless-aa-port-plan.md`): BT RFCOMM pairing channel (`adit::aauto::BtRfCommMsgHandler`, `libaauto-btrfcomm-msghandler.so` — CP15-only file) → WiFi credentials sent **over Bluetooth** → AP start (TelWifi/hostapd) → AA session over TCP; GR86 receiver already carries the `BluetoothPairing*`/`WifiDiscovery` protos [V repo].
- RankTec's overseas wireless CarPlay (RTI-000017, TESTING) will share the same BT radio with Track's RaceChrono link — hence RTI-000050's conflict fixes. Our replication must plan the same arbitration (§2d.3).

---

## 5. Consolidated gaps (ranked by replication impact)

1. **[GAP] BLE peripheral (GATT server/advertising) access for apps** — decides whether the RaceChrono integration is replicable as an app at all. (§2c/2e)
2. **[GAP] BT controller identity + transport** (chip variant populated; USB vs UART vs QNX-owned; ldisc-19 semantics) — prerequisite for #1. (§2b)
3. **[GAP] RankTec's actual Track mechanisms** (camera overlay route; RaceChrono device role/transport) — Rednote/Discord/sniff. (§1c, §2c)
4. **[GAP] svcontainer client-call RE** (CameraService, Director/ModeMediator, window/layer APIs for third-party apps; identity/permissions). (§1c)
5. **[GAP] Camera hardware details on our board** (LVDS vs NTSC populated; `decoder(2)`; `cam_sys_kind` semantics; 0x228/0x325 liveness). (§1b)
6. **[GAP] Physical camera on our unit** (visual check). (§1b3)
7. **[GAP] HU-internal GPS** (for own lap-timing without phone). (§2e)
8. **[GAP] CarPlay video decoder element** (`libcarplay-gstreamer` internals) — minor. (§3)

## 6. Consolidated next steps (ordered)

1. **Visual camera check** on our car (reverse → CID image vs blue; trunk lens photo). *(minutes)*
2. **Rednote + YouTube demo review** of RankTec Track (camera overlay, RaceChrono flow). *(hours)*
3. **Discord outreach** (questions drafted above; pairs with the existing "cliente inocente" draft in `ranktec.md`).
4. **DLT capture while reversing** with raised camera log levels → decode source-status/decoder ids. *(one drive)*
5. **Ghidra RE plan:** `libCameraServicesvcontainer` + `libDirectorServicesvcontainer` + `libLayoutControlServicesvcontainer` clients (overlay/mode paths); `libsppif` + `libcim` (BT doors); `libSVGVideo` (video windows).
6. **BLE sniff session** (nRF52840) with RaceChrono phone + (if Key acquired) RankTec install/usage → confirm DIY-API hypothesis and discover their BLE route.
7. **Decide Track-lite fallback** (speed/G/gear from VehicleInformation svcontainer — feasibility doc already maps the data path; RPM = CAN 0x040 bytes 2-3 per §11 collaborator measurement).
8. Fold verified findings back into the repo (`docs/`).

---

## 7. Sources

**Local corpus (read-only):**
- `fw-intake/basefs_unpacked_g86.img` + `fw-intake/basefs_ls_g86.txt` (QNX v11 basefs: cam stack, svcontainer libs, vcapture/cam configs, DesignData, strings) — configs extracted verbatim to `analysis-scratch/track-inv/qnx-cfg/`.
- `fw-intake/early_unpacked_g86.img` + `early_ls_g86.txt` (tmd/libtmd).
- `/mnt/g86v14` (GR86 Linux v14 rootfs: proc_tel/tel stack, libcim/libbt*/libsppif, BlueZ binaries, firmware dir, kmodule_loader cfgs, systemd units, gst plugins, mediasdk, cinemo, modules.builtin, boot/bzImage) — cross-checked vs `/mnt/v14` (BRZ F41: identical BT firmware + bluetoothd md5) and `/mnt/cp15lin` (CP1.5: aauto-bluetooth.service, iap2-wireless.service, kns_btout_24*.MHz.cfg).
- `fw-intake/pi-backup/drec_12dic_noche/CP1CCU_DREC/20261212215130/{qnx,linux}/*.tar.gz` (our car's DLT: DN_DISP_CAM, DN_LIBSVGV, DN_BSP, DN_TEL, DN_BTA, DN_BTNP, DN_DMESG) — extracted to `analysis-scratch/track-inv/dlt/`.
- `ranktec-re/` (guide.html, page_dev_2/3.html, page_store_development.html — kanban verbatim).
- Repo (read-only): `docs/architecture/2026-12-16-hu-architecture-map.md` (§2, §4, §5, §7, §10, §11, §21), `docs/can/2026-12-16-vehicle-data-app-feasibility.md` (§1-2, §10.4, §11), `docs/2026-12-16-wireless-aa-port-plan.md`, `docs/2026-12-15-observed-hu-software-versions.md`, `docs/hu-functions-map.json`, `tools/dlt/dlt_parser.py`.
- Local vendor notes (not versioned): ranktec.md, denso-iap2-cp15.md, iap2-protocolo.md, iap2-ffs-pitfalls.md.

**Web:**
- RaceChrono: racechrono.com/article/2572 (DIY devices tutorial); github.com/aollin/racechrono-ble-diy-device (README fetched — full BLE API spec); racechrono.com/support/equations (equation language, fetched); apexduck.pl/en/racechrono (Monitor direction + channel names); gainsecu.com/telemetry-dongle-pro/developers (0x1FF8 char table); racemeasureapp.com/racechrono (pairing flow); MagnusThome/Racechrono-LIVE-telemetry-data-export.
- GR86/BRZ camera: Toyota UK GR86 brochure Jul-2023 (GBNGV-0720B) + gr86-may-22.pdf; mag.toyota.co.uk world-debut article (Apr 2022); subaru.com 2022/2023 BRZ brochures (Rear-Vision Camera, RAB); ft86club.com t=65777 (factory camera install, 1st gen); gr86.org t=15043 (OEM camera retention); ebay 398098643980 (OEM camera removed from 2023 GR86).
- RankTec: reddit t3_1ydazjf (48 comments via arctic-shift mirror); youtube.com/watch?v=SFQMUuzAs44 (oembed).

**Extracted artifacts (scratch, this session):** `analysis-scratch/track-inv/qnx-cfg/{slm-config-cam.xml, svg_video_device_config.xml, svg_video_capture_config.xml, svg_video_display_config.xml}` + `analysis-scratch/track-inv/dlt/{qnx,qnx2,linux,tel,dmesg}/` (DLT extractions). Re-extractable from the corpus at any time.
