# Rear camera — display-gating predicate, VSI gear path and OSD design system

2026-12-24 · static RE of the `cam` QNX process (`camhmi` stack; 693,632 B, QNX x86-64 ELF,
stripped). Build tree `MR3_2404_ms2midnam_qnx_cam_XM_build` (modules `camhmi/src`, `cs/src`,
`csd/src`, `cl/src`). Marks: **[V]** verified from the binary (address cited) · **[I]** inferred ·
**[GAP]** unresolved. Companion to the [rear camera — QNX-side architecture](2026-12-24-rear-camera-qnx-architecture.md)
overview; this note resolves several of that overview's open items with instruction-level detail.

## Process layout [V]

`cam` is a single QNX process hosting five internal modules that talk over DFW UNIX sockets in
`/tmp`:

| Channel | Listener/dispatcher | Module (source file) |
|---|---|---|
| `/tmp/cam__univ` | `cam_rcv_socket_clbk` @ `0x15450` | cam_ctrl (`cam_ctrl.c`, `cam_interface.c`) |
| `/tmp/cinf_univ` | dispatcher @ `0x1b370` | caminf (`caminf_*.c`, vehicle-signal/capture side) |
| `/tmp/chmi_univ` | `Camhmi_rcvUnivData` @ `0x20390` | camhmi (`camhmi_msg.c`, `camhmi_statem.c`, `camhmi_video.c`, `camhmi_ctrl.c`) |
| `/tmp/ccsd_univ` | csd dispatch @ `0x299e0` | csd (`csd_ctrl.c`, `csd_main.c`, `csd_design_draw.c`) |
| `/tmp/csvc_univ` | — | Csvc (service-bus glue, `csvc_msg.c`, `csvc_service.cc`) |

Senders pick a channel by index: 0 = cam, 2 = ccsd, 3 = cinf, 4 = chmi, 5 = csvc [V
`csvc_sndCommToSelect` @ `0x3bf20`, `caminf_sndCommToSelect` @ `0x19240`,
`camhmi_sndCommToSelect` @ `0x20010`].

Imported libs: `libSVGVideo.so` (svg*/VWBuilder/VWOperation/VBlind compositor API), `libvsi.so`
(`get_vehicle_signal_vsi`, `init_lib_vsi`), `libcam_if.so` (`camlib_set_cam_info`), `libEGL.so.1`/
GLESv2, `libpng16`, QNX `screen_*`.

Capture config (shipped XML, read-only observation): `svg_video_capture_config.xml` defines
**RearCameraLVDS** (MCSI capture via IPU4, RGB888 1280x720, stride 5120, input_port 1) and
**RearCameraNTSC** (UYVY 720x508→720x507, stride 1472, input_port 0); output display port 1 UYVY
720x507 stride 1472; blind time 50–250 ms, heartbeat 20 ms, `fiximg_check=1`. `slm-config-cam.xml`
starts `fhi-cam-init` (`/dev/i2c6` wait, `ipu4 -U 0:0` priority 9r, DeviceService). [V files; [I]
runtime meaning]

## 1. Camera display state machine — what gates show vs hide

### 1.1 Vehicle signals → camera-info NTI (caminf side)

`Caminf_getVehicleInfo` @ `0x1f8c0` batch-reads 5 VSI signals (IDs in a descriptor table): **12 →
reverse**, **13 → shift/gear**, **11 → parking**, **1 → vehicle speed (u16)**, **38 → unknown u16
(0x8000 = invalid)** [V descriptors + log labels; [I] on physical signal identity].

Reverse is debounced in `checkGetValueRev` @ `0x1f680`: requires status field == 1 and valid == 0;
value != 0 → `rev_on` (counter `g_2a8711`), value == 0 → `rev_off` (counter `g_2a8710`), logs
`rcv rev_on/off cnt` [V].

`Caminf_collectCamInfo` @ `0x1d760` packs a 0xB8 (184 B) struct from the `g_2a8600` block [V]:
`+2` = shift (VSI 13; forced to **4** when `g_2a85c0==1`); `+3` = reverse state (VSI 12, debounced,
logs `REV Confirm(rev_sts=%d)`); `+8..9` (u16) = speed (VSI 1); `+0xE` = parking (VSI 11);
`+0x18..0x19` (u16) = VSI 38 + its invalid flag at `+0x1A`; `+1` = constant `0xFF`.

This struct is sent to cam_ctrl as NTI **0x101** (`camera_info`, 184 B) on `/tmp/cam__univ` [V
`Cam_rcv_camera_info_nti` @ `0x14670` expects 0xB8].

### 1.2 cam_ctrl state cluster

`Cam_rcv_camera_info_nti` @ `0x14670` copies the first **23 bytes** of the NTI into cluster
`0x2ac1c0` [V]:

| Offset | Global | Meaning (from log labels / use) |
|---|---|---|
| +2 | `g_2ac1c2` | shift position (`shift=%d` in logs) |
| +3 | `g_2ac1c3` | reverse state; latched to `g_2ac180` **before** each copy |
| +4 | `g_2ac1c4` | secondary "camera trigger" flag (dispOn tree) |
| +5 | `g_2ac1c5` | camera type, normalized via table @ `0x2a3028` = `{0,1,2,2}`, >3 → `0xFF` (`sub_12c90`) |
| +6 | `g_2ac1c6` | language byte (`set_lang`, §2) |
| +7 | `g_2ac1c7` | `ecu_video_inf` (SVC-mode display trigger) |
| +8..9 | `g_2ac1c8` (u16) | speed (`spd=%d`) |
| +0xA | `g_2ac1ca` | delay-off enable flag (dispOffJudge) |
| +0xB/+0xC | `g_2ac1cb/cc` | → bools `g_2ac1e9/e8` (`sub_12c90`) [GAP semantics] |
| +0xD | `g_2ac1cd` | display-state flag (→ status `caution_param`, §2) |
| +0xE | `g_2ac1ce` | parking (`parking=%d`) |

Startup gate: `sub_171f0()` (cam startup status) must == 2 and `sub_172c0()` == 2, else logs
`cam is not start (cam_startup_status=%d)` and drops the NTI [V @ `0x14670`].

Dispatch `sub_14440` [V]: the event family comes from `sub_17390` @ `0x17390`, which reads the u16
**system-mode word `g_2a85b0`**: bit 8 set (`0x100/0x101/0x102`) → family **1 = BGM** (rear-view
path); bit 9 set (`0x200…`) → family **2 = SVC** (ECU-video path). `g_2a85b0` is set by
`sub_17340` from NTI **0x205/0x206** (camera-system start, handler @ `0x125a0`): payload[0]==1 →
`0x100` (BGM); ==2/3 → `0x200` (SVC) [V]. BGM/SVC acronym expansion [GAP] — they are the two
display modes tracked by the logs `BGM dispOn./dispOff.` and `SVC dispOn./dispOff.`.

Family 1 (BGM): `rev(+3)==1 || +4!=0` and startup==2 → `cam_RVC_dispOn` (`0x136c0`), else →
`cam_RVC_dispOff` (`0x13b20`) [V @ `0x14440`]. Family 2 (SVC): `ecu_video_inf(+7)` valid (1..0xFE)
and startup==2 → `cam_ECU_dispOn` (`0x13e50`), else → `cam_ECU_dispOff` (`0x14120`) [V].
`cam_ECU_dispOff` sends status codes 8 (`PRESTART_ON_REQ.`) / 9 (`PRESTART_OFF_REQ.`) [V @
`0x14120`].

### 1.3 The hide gate — `cam_RVC_dispOffJudge` @ `0x121b0` [V]

Returns "hide" (1) when **any** holds:
1. delay-enable `g_2ac1ca == 0` → `dispOff True: DELAY_OFF or forced.`
2. `cam_RVC_forced_dispOffJudge` == 1 (§1.4) → same log
3. delay-wait state `g_2acb40 == 2` → `dispOff True: RES_WAIT.`
4. rev latch `g_2ac180 != 1` → `dispOff True: Already RevOff.` (the *previous* NTI's reverse byte
   was not 1)

Otherwise it logs `delay timer start.`, checks `sub_17a30(1,0)==1`, sets wait state 1 via
`Cam_set_delay_wait_status` (log `cam_delay_wait_status change %d->%d.`) and returns "keep
showing".

### 1.4 `cam_RVC_forced_dispOffJudge` @ `0x12120` — instruction-verified [V]

```c
pow = g_2acb30;                    // sys_pow_sts (sub_17640)
if (pow != 6)                       return 1;   // force hide
if (parking(cluster+0xE) == 1)      return 1;
if (speed(cluster+8, u16) > 0x4F)   return 1;   // > 79
if ((shift(cluster+2) - 1) > 0xFD)  return 1;   // shift == 0 or 0xFF
if (parking == 0xFF)                return 1;
return 0;                                         // not forced
```

Verified at asm level (`cmp dl,6` / `cmp cl,1` / `cmp si,0x4F` / `lea eax,[rdi-1]; cmp al,0FDh` /
`cmp cl,0FFh`); log format `forced dispOff True(sys_pow_sts=%d parking=%d spd=%d shift=%d)`.

**So the camera feed is gated by reverse gear AND power state == 6 AND speed ≤ 79 AND valid shift
AND parking not in {1, 0xFF} — not purely reverse.** Exact physical meaning of `pow==6` and
`parking==1` [GAP — needs the VSI/signal database]; the polarity of the predicate is verified.

`sys_pow_sts` (`g_2acb30`) is written by `Cam_set_power_state` (log `power_state = %d.`) from
`Cam_ctrl_CnangePowerState` [V]; that decoder composes the state from a 3×2-bit field word [V]; its
caller is unresolved [GAP — indirect call]. IG/power also arrives over CAN (§3.3).

### 1.5 Show/hide execution (camhmi side)

cam_ctrl publishes the decision as NTI **0x201 `CAMERA_STATE_NTI`** (24 B) to `/tmp/chmi_univ`
(`Cam_snd_status_nti` @ `0x15b10`) [V]. Status payload bytes used by camhmi: `[0]` mode (0=BGM,
1=SVC), `[4]` state code (0=on, 5=off, 8=PRESTART_ON, 9=PRESTART_OFF), `[0xB]` lang, `[0xC]`
caution [V mapping via §2 senders].

camhmi receive chain [V]: `Camhmi_rcvUnivData` `0x20390` → `Camhmi_analyzeRcvMsg` `0x202f0` →
`Camhmi_change_EventNumber` `0x23830` (msg-id → STM event) → `Camhmi_call_statemachine` `0x23780`
(dispatch table @ `0x29ef20`, layout `[event 0..0x2D][state 0..6]`, 8 B/entry; empty →
`sfn_Abort` `0x22a70`). State variable `g_2a8738` (4 = video shown, 6 = hidden) [V handlers].

Show handler `sfnS002_em060` @ `0x246f0` [V]: updates design params (`sub_21150`), echoes
`ecu_video_inf` NTI 0x202 to cam_ctrl, if `g_2acd00==1` sends a design request + timer, then
`Camhmi_video_view_camera_image` @ `0x25aa0` → **`svgStartVideoCapture`**, sets `g_2a8738=4`. Hide
handler `sfnS006_em065` @ `0x24b80` [V]: `Camhmi_video_hide_camera_image` @ `0x25ba0` →
**`svgStopVideoCapture`**, sets `g_2a8738=6`.

**So capture is started/stopped per show/hide — the video feed is not continuously captured while
hidden** [V].

### 1.6 What it would take to keep the feed always-on [I, from verified logic]

1. Bypass the reverse latch + `forced_dispOffJudge` in cam_ctrl (`0x12120`/`0x121b0`, and the
   family-1 dispatch at `0x14440`, which requires rev==1).
2. Prevent hide events from reaching the camhmi STM (event map `0x23830` / table `0x29ef20`), or
   make the show handler re-arm itself.
3. Keep `svgStartVideoCapture` running and the video window visible; the capture pipeline
   (FHI/IPU4 + the `cam_capture_ready` semaphore) must stay up.
4. No service-bus blocker: `ModeCameraHide` is a **no-op log** in this build (§3.4), so it does not
   hide the feed by itself.

Caveat [I]: the speed/parking/power gates may exist intentionally (regulatory/safety); the reverse
latch also guards `svgSetVideoMedia BUSY` (-18) transitions during gear changes.

## 2. OSD design system (design_kind / set_lang / caution_param → PNGs → GLES)

### 2.1 Design parameters (camhmi)

`sub_21150` (called by every STM view/hide handler with the received msg) stores design params
into `g_2a3760..g_2a3767` [V]:
- NTI 0x201: `g_2a3760=payload[8]`, `g_2a3761=[9]`, `g_2a3762=[0xA]`, `g_2a3763=[0xB]`,
  `g_2a3764=[0xC]`, `g_2a3765=[0xD]`, `g_2a3766=[0x13]` (= status lang byte `g_2ac1c6`),
  `g_2a3767=[0x14]` (= status caution byte `(g_2ac1cd!=0)`)
- NTI 0x204: `g_2a3761=[8]`, `g_2a3762=[9]`, `g_2a3763=[0xA]`, `g_2a388a=[0xB]` (window-layout
  variant, §4)
- NTI 0x207: `g_2a3766=[8]`; NTI 0x208: `g_2a3768=1`, `g_2a376a=[8..]`, `g_2a3882=[0x120..]`,
  copies 0x23 B from `[0xE]` to `0x2a3770`

### 2.2 `S_CAM_DRAW_DESIGN_REQ` (msg 0x401)

`Camhmi_sc_snd_draw_design_req` @ `0x212a0` [V]:
- `design_kind` = 2 if (`g_2a3761==1 && g_2a3760==1`); 1 if `1<=g_2a3761<=3`; else 0
- 8-byte payload: `design_kind, g_2a3762, g_2a3763, g_2a3765, g_2a3766, g_2a3767`
- Log: `<S_CAM_DRAW_DESIGN_REQ> (design_kind=0x%02x ecu_video_inf=0x%02x set_lang=0x%02x
  caution_param=0x%02x)` — `set_lang`=`g_2a3766` (cluster `+6`), `caution_param`=`g_2a3767`
  (`+0xD` flag) [V]
- Sent via `camhmi_sndCommToSelect` select 2 → `/tmp/ccsd_univ`; retry variant
  `Camhmi_sc_lastsnd_draw_design_req` @ `0x21420` resends the last payload [V]

### 2.3 csd side (overlay renderer)

csd dispatch `0x299e0` routes 0x401 → `csd_rcvDrawDesignReq` `0x29010` →
`Csd_act_update_design` `0x30fd0` [V]:
- `field_8` = design_kind → `Csd_refresh_fixedItem` `0x2f830`
- `field_9/field_a` → ECU/lang state handler [V call; [I] semantics]
- `field_b` = caution_param → caution display state (`g_2a8811`, `g_2ad1a9`) [V]
- `field_c`/`field_d` → separate handlers [V calls; [GAP] semantics]
- guideline refresh (`cl_calc_guideline`, `cl_calc_steerline`, `Cl_set_guideline_width`) [V]
- sonar/RCTA warning states updated here too [V]

`Csd_refresh_fixedItem` `0x2f830` [V]: design_kind==0xFF → error; if kind != current `g_2a3db8` →
dirty flag set, rebuilds item lists from four texture/asset tables (ids computed as `u16 ^ 0x8000`
against table strides 20/92/96).

### 2.4 PNG assets and GLES path

Asset table A (stride 96, id = `u16 ^ 0x8000`) holds NUL-terminated PNG names + geometry; 148
entries scanned [V]:
- Switch icons: `Base_Sw_General_Aleart_{nml,ON_exe,OFF,OFF_exe,dis}.png`,
  `Base_Sw_General_btnRAB_{nml,ON_exe,OFF,OFF_exe,dis}.png`, `Base_Sw_CAM2_{nml,exe}.png`
- Caution texts, locale-suffixed (33 locales — enUS, jp_ja, de_de, fr_fr/frUS, es_es/esUS, it_it,
  nl_nl, ru_ru, pt_pt, se_sv, no_no, dk_da, fi_fi, gr_el, pl_pl, ua_uk, tr_tr, hu_hu, cz_cs, sk_sk,
  ro_ro, au_en, gb_en, …): `Base_Di_Txt_imgCautionMessage_Directly_<locale>.png`,
  `Base_Di_Txt_imgCautionMessage_Rear_<locale>.png`,
  `Base_Di_Txt_imgRABAlertInterruput_Brake_<locale>.png`,
  `Base_Di_Txt_imgRABAlertInterruput_Close_Behind_<locale>.png`
- Icons: `Base_Di_Icon_BSM_{Left,Right}.png` (blind-spot)

Loading/draw: `csd_glib_png_load`/`cld_glib_png_load` (libpng16) → `Csd_gl_make_texture`/
`Cld_gl_make_texture` → GLES; item builders named in strings: `Csd_make_tex_fixedItem`,
`Csd_make_tex_floatItem_{RCTA,RAB,ECU,CamSw}` [V strings; [I] exact call graph].

### 2.5 Other overlay requests (csd) [V]

`csd` dispatch `0x299e0` also handles: 0x20a → caution-disp-set (payload size 8 required); 0x801 →
RCTA alert disp ctrl; 0x803 → RAB disp req; 0x208 → RAB draw-info req/res. caminf-side caution:
NTI 0x616 (`D_CSVC_CAMINF_CAUTION_DISP_REQ_ID`) → caminf caution handler.

## 3. Reverse trigger — VSI/gear and `/dev/can` roles

### 3.1 Gear path (verified end-to-end)

```
libvsi.so get_vehicle_signal_vsi (signal 12, debounced in checkGetValueRev)
  → Caminf_collectCamInfo  (g_2a8603 = rev_sts; "REV Confirm(rev_sts=%d)")
  → NTI 0x101 (184 B) /tmp/cam__univ
  → Cam_rcv_camera_info_nti  (cluster 0x2ac1c0; +3 = rev, latched to g_2ac180)
  → BGM family dispatch (needs rev==1)
  → cam_RVC_dispOn 0x136c0 / cam_RVC_dispOff 0x13b20 (gates §1.3/1.4)
  → CAMERA_STATE_NTI 0x201 /tmp/chmi_univ
  → camhmi event map → STM table
  → sfnS002_em060 0x246f0: svgStartVideoCapture   [show]
    sfnS006_em065 0x24b80: svgStopVideoCapture    [hide]
```

All addresses [V]. **The gear itself never touches `/dev/can` inside `cam` — it arrives via VSI**
[V import + call chain]. This refines the "possible direct CAN path" open item in the architecture
overview: the gear/reverse signal path is VSI-only; `/dev/can` carries a different set of signals
(§3.3).

Speed/shift/parking (§1.1) come from the same VSI batch read.

### 3.2 What `/dev/can` is actually used for (cs module)

`cs_main` (`cs_main.c`) registers DFW comms: a UNIV channel and a **CAN channel on `/dev/can`**
(log `DFW_regist_comm(CAN)`) [V]. CAN RX dispatches by CAN id [V]:
- `0x2a1` → `Cs_rcv_reg_chng_pow_sts_res`: extracts **IG state** (log `ig_state = %d.`) →
  `cs_set_ig` → `Cs_change_powerState`
- `0x802`/`0x804`/`0x805`/`0x806` → RAB/RCTA (parking-sonar) handlers
- `0x1300` → `Cs_rcv_vehicle_parameter_confirm_nti` (RAB/RCTA config)

**So `/dev/can` in `cam` carries ignition/power + parking-sonar (RAB/RCTA) data, not the gear
signal.** Power-state changes reach cam_ctrl via NTI 0x2a0 → `Cam_ctrl_CnangePowerState` →
`Cam_set_power_state` → `g_2acb30` [V; the exact 0x2a0 sender is [GAP] — likely the cs module].

### 3.3 ModeCameraHide (service bus) is a no-op [V]

`Csvc_ModeCameraHide_ReqHandler` tail-calls `Csvc_sndModeCameraHide_Req`, which builds msg **0x620**
and sends it to the caminf channel. The caminf dispatcher's case for 0x620
(`D_CSVC_CAMINF_MODE_CAM_HIDE_REQ_ID`) **only logs and returns** — a no-op in this build [V]. The
handler's registration site (on the `CameraService` provider imported from
`libCameraServicesvcontainer.so`) was not located [GAP]. `Camhmi_video_hide_camera_image` is
called only from the camhmi STM hide handlers (§1.5), never from the service-bus path [V callers].

## 4. Window / z-order / Blind-window details

`Camhmi_init_video` @ `0x260b0` [V]:
1. `svgCreateVideoContext` → ctx (once); `VWBuilder_initialize` → `VWBuilder_setWindowType(ctx,1)`
   → `VWBuilder_setGroupName(ctx,0xA,"Grp_camera")`
2. Video rect: default `{g_2ace38..44}` + params; **variant** rect when `arg==1 && g_2a388a==5`
   (`g_2a388a` set from NTI 0x208 payload[0xB], §2.1)
3. `VWBuilder_setVideoWindow`; arg==3 logs `VWBuilder_setVideoWindow call.(for LVDS)`
4. `svgSetVideoMedia`: media 0 for LVDS, else 1; ret -18 handled as `svgSetVideoMedia BUSY.`
5. `svgSetFixSetting`: LVDS → fixed rect `{0x21C,0xB4,0xC8,0x64}` = `(540,180,200,100)`; else zeros
6. `VWBuilder_setInitialVisibility` → `VWBuilder_build`
7. `VWOperation_getNativeHandle` → native QNX Screen window `g_2a8750`
8. `screen_set_window_property_iv(handle, 0x26, g_2ace00)` ⇒ **`0x26` = `SCREEN_ROTATION`**
   (value source [GAP])
9. `Camhmi_set_window_VideoZorder(1)` → **`VWOperation_setZorder(ctx, 1)`**
10. `screen_set_window_property_iv(handle, 0x39, 2)` ⇒ **`0x39` = `SENSITIVITY`**, value 2
11. `Camhmi_set_window_BlindZorder(3)` → **`VBlind_setZorder(ctx, 3)`**
12. Hooker registrations: `onVideoStreamStarted` (100 ms timeout) and `onCaptureStopped`, each
    posting a statem event back into camhmi
13. Semaphore `/dev/shmem/platform/cam_capture_ready` created (0x100)

Visibility toggling: `Camhmi_set_bg_window_visualization` →
`screen_set_window_property_iv(g_2a8778, 0x33, &vis)` ⇒ **`0x33` = `VISIBLE`** [V].

**Z-order summary [V]: Video window Z=1, Blind window Z=3** (libSVGVideo stacking; lower value is
further back [I]). The Blind window is the SVGVideo transition/occlusion layer above the video;
OSD (csd) renders via GLES into its own window(s) — overlays drawn "on top" ride these higher
windows plus the design-window VISIBLE toggles.

## Open [GAP]

- Physical meaning of `sys_pow_sts==6`, `parking==1`, `shift∈[1..0xFE]` encodings (needs a VSI
  signal DB / CAN DBC).
- Sources of cluster bytes +4, +6 (within caminf), +7 (`ecu_video_inf`), +0xA (delay-enable),
  +0xB/+0xC, +0xD — `Caminf_collectCamInfo` only fills +2/+3/+8/+0xE/+0x18; the rest are set
  elsewhere in caminf (not traced).
- Caller of the power bitfield decoder — indirect/unresolved; NTI 0x2a0 sender not located.
- `ModeCameraHide` handler registration site (service-bus table) — no static pointer found;
  framework-internal.
- Exact camhmi STM state numbering (functional mapping verified, name↔column correspondence
  inferred).
- BGM/SVC acronym expansion; the 0x209 payload (0x120 B) consumer.
- csd `field_c`/`field_d` consumer semantics beyond call sites.
