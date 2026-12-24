# Rear camera — QNX-side architecture (GR86/BRZ Denso HU)

2026-12-24 · static RE of the v14 corpus (Linux rootfs + QNX `basefs`/`early` IFS) · no bench.

## Summary [V]
The rear-camera video path lives entirely on the **QNX hypervisor side**, not in the Linux guest /
AIR HMI. The Linux side exposes only a control API; it never receives camera frames. That bounds
what an HMI app can do with the feed (relevant for "camera always-on" and "overlays on top").

## Video capture path [V]
- The camera input is presented to QNX as `RearCameraNTSC` / `RearCameraLVDS` — an NTSC decoder with
  sync detection, plus an LVDS/serial variant. A GMSL deserializer source
  (`libcapture-videosource-GmslDeserializer`) shows a serialized camera link over coax is supported.
- Board capture + processing: `libcapture-board-apollo-lake-fhi` plus an Intel IPU (`ipu4`). The
  camera init SLM module `fhi-cam-init` brings up `i2c-6` (sensor control over I2C), `ipu4`, and
  `DeviceService`.
- Composition/display is handled by the **`cam` process** (the camera HMI; ~693 KB QNX x86-64 ELF).
  Build tree `MR3_…_qnx_cam_XM_build`; relevant sources `camhmi_{ctrl,main,msg,statem,timer,video,window}.c`,
  `cam_state_manager.c`, `csd/src/csd_design_draw.c`, `cl/src/cl_guideline.c`.

## On-screen composition [V]
- `libSVGVideo.so` drives **QNX Screen** windows: a **Video window** (the feed) and a **Blind
  window** (overlay/mask), each with its own z-order (`Camhmi_set_window_VideoZorder`,
  `Camhmi_set_window_BlindZorder`) and visibility (`SCREEN_PROPERTY_VISIBLE`, hide/show). Capture
  config lives in `/etc/vcapture/svg_video_{device,display}_config.xml` (library `libsvgv`).
- The camera OSD — parking guidelines, steering lines, caution messages, blind-spot icons — is
  rendered with **OpenGL ES over PNG textures** (`libGLESv2`, `libEGL`, `libpng16`), not a flat blit.
  The drawn design is selected by `S_CAM_DRAW_DESIGN_REQ(design_kind, ecu_video_inf, set_lang,
  caution_param)`; the assets are multilingual PNGs (`Base_Di_Txt_imgCautionMessage_{Directly,Rear}_<locale>.png`,
  `Base_Di_Icon_BSM_{Left,Right}.png`, …).

## Reverse trigger [V]
- `cam` is the provider of **CameraService** on the service bus (`Csvc_ModeCameraHide_ReqHandler`,
  `Csvc_sndModeCameraHide_Req` → `Camhmi_video_hide_camera_image`,
  `Camhmi_exec_retry_screen_set_window_visible`). **`ModeCameraHide` is a no-op in this build**: the
  caminf-side handler for the message it sends only logs and returns — the service-bus path does not
  hide the feed by itself.
- The reverse/gear signal does **not** reach `cam` over `/dev/can`: it arrives through **VSI**
  (`libvsi.so get_vehicle_signal_vsi`, signal 12, debounced), end to end through a verified chain
  (caminf → NTI 0x101 → cam_ctrl's display-gating predicate → `CAMERA_STATE_NTI` → camhmi state
  machine → `svgStart/StopVideoCapture`). `/dev/can` inside `cam` instead carries ignition/power
  state and parking-sonar (RAB/RCTA) data, consumed by a separate module (`cs`).
- The hide/show decision is not purely reverse-gated: it is `reverse AND power-state==6 AND
  speed≤79 AND valid shift AND parking not in {1,0xFF}` (instruction-verified predicate).
- Full gating predicate, OSD design system (design_kind/set_lang/caution_param → PNG → GLES) and
  window z-order detail: [rear camera — display-gating predicate, VSI gear path and OSD design
  system](2026-12-24-rear-camera-display-gating-and-osd.md).

## Linux guest side [V]
- Linux exposes only a **control** surface: the `CameraService` vcontainer (hide/show request,
  guideline position, caution, rear-camera delay, a diagnostic camera view) and `libcamhal`, which is
  a **MIPI/V4L2 digital-sensor HAL for a different camera** (auto-exposure sensor, `/dev/video*`,
  DMABUF) — not the NTSC/GMSL rear camera.
- AIR reaches services through `ServiceContainer.ane` → `libHMIsvcontainer.so`, but only
  control/diagnostic calls (`DiagCamView`); there is **no camera frame/feed API**. No QNX→Linux video
  channel exists for the rear camera.

## Implications for "camera always-on + overlays" [V]/[I]
- Both goals are **QNX-side**, not an AIR/Linux app:
  - *Always-on*: the `cam` state machine hides the feed outside reverse; keeping it visible means
    changing `cam` logic (or the trigger) — a QNX binary change.
  - *Overlays*: the OSD is already a GLES+PNG design system, so custom overlays either reuse that
    asset/design mechanism or require a `cam` change.
- The `cam` binary and its assets live in the QNX **read-only boot IFS** (`basefs.ifs`), and the
  firmware enforces boot integrity, so changing QNX content requires a verified-dump reflash or QNX
  root access. [V] integrity constraint exists; [GAP] the exact reflash/root procedure and whether the
  camera IFS region is separately signed are not settled by this pass. See the [HU software
  modification guide](2026-12-12-hu-software-modification-guide-denso-cp1.md) and the [qnx boot
  verification](../updater/2026-12-17-qnx-boot-verification.md) notes for the integrity/reflash mechanics.

## Open questions [GAP]
- Whether the shipping EU unit uses the NTSC or the GMSL/LVDS camera input.
- The runtime asset load path for the OSD PNGs (loaded via `fopen`, path resolved at runtime).
- Whether the camera IFS region is independently signed vs covered only by the host hash list.