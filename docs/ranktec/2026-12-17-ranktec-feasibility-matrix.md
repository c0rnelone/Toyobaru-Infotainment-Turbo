# RankTec features → how we could build them — consolidation matrix (consolidated)

Deep dives: `2026-12-17-ranktec-cluster-investigation.md` (F2), `2026-12-17-ranktec-track-app-investigation.md` (F4), `2026-12-17-ranktec-vehicle-data-cid-investigation.md` (F3/F7/F8), `2026-12-17-ranktec-runtime-theming-install-channel.md` (F5/F6/F9 + install channel), `docs/wireless-aa/2026-12-16-wireless-aa-port-plan.md` (F1). Inventory: `2026-12-17-ranktec-feature-inventory.md`.
Convention: [V] verified · [I] inference · [GAP] no evidence. Routes: **FW** = firmware route (verified pkg-rebuild + dump-rig pipeline) · **APP** = app/runtime route (RankTec-style persistent install) · **HW** = external hardware.

## Summary table

| # | Family | RankTec status | Best route for us | Effort | #1 gate |
|---|---|---|---|---|---|
| F1 | Wireless AA/CarPlay | China released; overseas TESTING | FW (port 17 files) | M-L | Bench-verify GR86 CSR AP behavior |
| F2a | Cluster boot animation | Released (6 slots) | **FW (assets only)** | **S** | None — stock slot exists, unfilled |
| F2b | Nav map on cluster | Released | FW (stock pipeline exists) | M | Gate flag `DispMetMapDispChangeFunctionPresent` |
| F2c | Custom layouts/anime/designer | Released/Testing/Dev | APP (patched renderer) | **XL** | No stock draw API — RankTec runs replaced QNX renderer [I] |
| F3 | CID gauges (TPMS/RPM/alarms) | Released | Mixed: CID render easy (Linux guest); data = HU feed + CAN subscription | M | Live vehicle values need CAN subscriber (0x040) or HU feed; parked DLT shows no live values [GAP] |
| F4a | Rear camera on HU | Released | FW/service-bus control of OEM QNX camera pipeline | M | Camera confirmed alive in our car [V]; overlay control surface [GAP] |
| F4b | RaceChrono BT integration | Released | APP (HU as BLE peripheral) | M | Third-party BLE-peripheral access [GAP — #1 unknown] |
| F5 | Runtime theming (wallpapers/GIF/icons) | Released | FW (.atf repack, static) now; APP (live/GIF) later | M / XL | FW: encoder round-trip gate; APP: install-channel bootstrap |
| F6 | OEM desktop shortcuts | Released | Stock ShortcutService (data-driven!) | S | Third-party extensibility [GAP — bench-testable] |
| F7 | Vehicle settings app | In dev | HW (own OBD/CAN module) + APP UI | L | Windows/active-sound have no OEM property [V-absence] |
| F8 | OBD companion data | In dev | HW (nanoESP32-C6 TWAI candidate) | M | Tap points ranked; in-HU 0x040 subscriber alternative |
| F9 | Boot/update speed | Released | n/a (consequence of APP maturity) | — | — |
| X | Install channel / persistence | Open | **Sniff (Plan A)** — mechanism unknown | — | The big question of Fase 2 |

## Per-family detail

### F1 Wireless AA/CarPlay — `docs/wireless-aa/2026-12-16-wireless-aa-port-plan.md`
Stack exists in CP1.5 package [V]; GR86 = USB-only variant of same base, identical cplay-hostapd/dhcpd configs ship [V]; GR86 WiFi = CSR via SDIO (unifi_sdio.ko, csr_wifi_application, CsrWifiHip symbols) [V]; port = 17 files [V]. Route FW via verified pipeline. Gate: bench CSR AP behavior [I — biggest physical risk]; ABI compat [GAP]. RankTec overseas releases (RTI-000017/20) still TESTING; EU in their support list but no specific item.

### F2 Cluster OEM — `2026-12-17-ranktec-cluster-investigation.md` (289 lines)
- **Rendering [V]:** QNX side renders the 7" TFT cluster: `MIDDraw` (48 MB GLES renderer, QNX display #2, embedded RM numbered textures) fed by `MeterCore` (~100 `SEND_*` messages) / `MeterService`; `devc-metermid` = UART `/dev/MeterCom` (checksummed frames, "Meter ECUver/COMver" handshake, GMSL serializer init, GPIO VMUTE/wake). Matches RankTec vendor statement "dedicated cable HU<->cluster". CP1.5 identical design.
- **Data model [V]:** sc:: services -> `metersvc` structs (JSON) -> MeterCore PPS objects (`HCUPF::PPSBaseObject`) -> metermid/MIDDraw. **Layout/gauge definitions are CODE** (embedded textures + draw routines; no layout data files in either IFS); **layout/state selection is DATA** (`SetMetLayoutState`, `ECO_GAUGE_AREA_DISP_INFO`, `CSTM_UNIT`, TBT, `XMode`, map-disp states).
- **Live on our unit [V DLT]:** 4 active appids (MCOR/METM/METS/MIDD); AA nav distance already reaches the cluster path.
- **F2a boot animation — cheapest win [V]:** stock `OpeningAnimation_Meter` already reads PNG frame sets (`%s/%d-%d.png`, 6-group-compatible naming) from `AnimationImages/Opening/Meter/` — a slot that **does not ship** in GR86/CP1.5 -> asset-only firmware change via our update-pkg rebuild.
- **F2b nav map on cluster [V]:** rides existing stock pipeline (MeterService socket "navi Image path" -> MIDDraw `navi_imagepath`/`map_mode`; gated by `DispMetMapDispChangeFunctionPresent`).
- **F2c custom layouts/anime/web designer [I]:** cannot use stock control surface (no draw API) -> RankTec runs a **patched/replaced QNX-side renderer** with their own asset format (consistent with their factory-binaries-upload adaptation flow). Effort S->XL staged plan in doc sections 4-5. Designer 500+ widgets + 6 theme slots + 6 animation groups + 13 layout sets => data-driven renderer consuming external bundles + multi-slot asset store on HU; Plan-A sniff would capture the bundle format directly.
- Auto-restore moot under FW route; Linux-side `MeterAppSvc` client pattern proven by `volumedisplay`.
- Next: CP1.5 MIDDraw diff (+5.3 MB — dormant-layout lead) -> OpeningAnimation RE -> bench MeterAppSvc test -> live /pps + UART sniff -> RM texture RE -> Plan A sniff.
- Ruled out with evidence: `spimid` (Linux) = audio-SPI, not meter.

### F3/F7/F8 Vehicle data + CID — `2026-12-17-ranktec-vehicle-data-cid-investigation.md` (32.8 KB)
- **HU already receives [V]:** VehicleSpeed (u16), ShiftPos, Odometer, **Rev = bool -> reverse (NOT revolutions — corrects repo architecture-map section 5)**, LowFuelWarning, SteeringAngle, GsHv, ignition/parking-brake/lighting — via CAN->`CANMID_UART`->`vsi`->VehicleInformation services.
- **DLT corpus (13 captures, parked) [V]:** only config handshakes (`_DspInfo_ShiftPos`, `DspInfo_RevRpm min=20/max=74` = CID tach-bar range config), `SKIP ODOMETER value update`, ECO gauge + `SEND_SPEED_LIMIT` to cluster; **zero live rpm/speed/gear/tpms values, zero RCV_FRAME**.
- **HU->cluster UART [V]:** carries OdoVal/DigitalSpeed/AnalogSpeed; water-temp **zone status** (EN_DspWaterStatus Normal<->Fail) reaches HU via CUS; numeric oil/water temps [GAP]. OEM CID already has a **MiniCarInfo gauge widget** (oil/water Cold/Norm/Hot, fuel ECO, G, angle, trip) [V assets].
- **TPMS GR86 EU [V web+fw]:** direct 433 MHz per-wheel sensors (Denso 550-0118/Pacific/Huf); pressures shown on the **7" cluster MID**, not the HU; HU gets **no pressure values on any verified path** — only TPMS *mode* (Normal/Loading/Towing) via customization.
- **RankTec data source [I strong]:** CID gauges predate their OBD module + RTI-000057 model-dependent TPMS absence => HU-side vehicle feed + deep runtime access (service-bus subscription beyond OEM catalog and/or CAN subscriber registration via `CANMID_UART`, 16 AppID slots/CAN-ID) — explains RPM from 0x040 without OEM RPM service. OBD module = hidden settings + beyond-feed data.
- **External CAN [V inventory]:** nanoESP32-C6 TWAI + SN65HVD230 receive-only logger; tap points ranked: OBD port (RPM PID 0x0C, TPMS ECU discoverability) -> EC bus at HU connector (RPM=0x040 proven by collaborator) -> body bus sweep for TPMS. In-HU alternative: register 0x040 subscriber via CANMID daemon (mask tension [GAP]).
- **Display split [V]:** CID = free-render Linux guest (AIR/OEM views + RankTec-proven native apps) -> easy half; cluster stays data-driven (MIDDraw fixed renderer, SEND_* only).
- **F7:** OEM CUS already covers door-lock/unlock/mirrors/lights/drive-modes/TPMS-mode [V]; **windows and active sound have no OEM property** [V-absence] -> need RankTec-style external OBD path; EU GR86 has no factory active-sound to toggle. HU owns a diag-CAN channel (`libdispdiagcan`, UDS SIDs) — lead for hidden-settings writes.
- **Repo corrections (doc section 7, pending landing):** architecture-map section 5 "Rev (revolutions)" -> **Rev = reverse (bool)** [V `RevProperty::Setvalue(bool const&)`]; feasibility doc additions (`SKIP ODOMETER`, devc_metermid strings); new evidence (Tpms/RevRpm customization API, EN_TpmsCstmMode, EN_DspWaterStatus, MiniCarInfo assets, DN_CID/DN_MODE_VMG/DN_MODE_MDT/DN_LBUSPROXY contexts, libdispdiagcan).

### F4 Track — `2026-12-17-ranktec-track-app-investigation.md` (281 lines)
- **F4a rear camera — YES, alive in our car [V]:** QNX-side pipeline (`usr/bin/cam`, `libCameraServicesvcontainer` 1,111 exports, ADV7280M analog + GMSL digital capture, `slm-config-cam.xml` -> i2c-6/ipu4/DeviceService, `svg_video_*.xml` with RearCameraLVDS 1280x720 + RearCameraNTSC raw formats, es_es UI assets). Our DLT: 239 reverse events, 245 successful `svgStartVideoCapture` cycles, camera-type negotiation (camsys_info=1). EU GR86 = reversing camera standard [V web]. Which decoder is populated = [GAP] (`decoder(2) not loaded` logged).
- **RankTec camera [I]:** no camera hardware sold; reuses OEM QNX pipeline via service-bus control + window/layer overlay ("information display"/"reverse switching" = OEM reverse trigger they stabilize). USB-camera route kernel-blocked on this platform.
- **F4b BT stack [V]:** Denso-proprietary on Linux (`proc_tel` + `libbtads/btam/btavm` + **`libsppif` (SPP)** + `libcim` HCI over hydra bridge `/dev/ptap`); **no BT kernel driver in Linux guest** (no btusb.ko, orphaned bt-setup.conf); BlueZ 5.41 present but dormant on GR86 v14 (CP1.5 runs it). App-accessible surface = svcontainer client libs (AA/CP/btaudio precedent). Live HFP/MAP/A2DP-SBC in our DLT. `DN_BTNP` = buttons, not Bluetooth (trap avoided).
- **RaceChrono protocol [V web]:** public DIY BLE API (racechrono.com/article/2572 + aollin/racechrono-ble-diy-device): service `0x1FF8`, chars 0x0001-0x0006; **Monitor feature** (0x0005 equations INDICATE + 0x0006 value pushes, app=central) is the only documented app->device path -> **HU must act as BLE peripheral**; RankTec Track most plausibly implements that role [I strong]. Legacy $RC2/$RC3 RFCOMM = input-only. "RaceChrono Hub" not an official product [GAP].
- **Video decode [V]:** no FFmpeg/no software H.264 on Linux side; hardware path Intel MediaSDK (`libmfxhw64`) + VAAPI (`iHD_drv_video.so`) + `libgstmfx`; OEM camera path needs no decode (raw UYVY/RGB888).
- **Track-lite fallback [V]:** speed/G/gear already mapped via VehicleInformation svcontainer (feasibility doc) — a driving-data display without BT/camera is reachable now.
- Next: BLE-peripheral access for third-party apps (#1 unknown — sniff/RE target); BT controller identity/transport; visual camera confirmation on our car (10 s).

### F5/F6/F9 + install channel — `2026-12-17-ranktec-runtime-theming-install-channel.md` (296 lines)
- **F5 theming [V]:** stock HMI has NO wallpaper API and NO animated-background mechanism — wallpapers are static DXT5 `.atf` atlases (`Design_Home.atf` 2048x2048, `Home_Background_Top/Bottom` 800x480; decoder run -> valid PNG). RankTec live/GIF theming necessarily implies a **resident privileged runtime**. FW route for us: `.atf` repack -> rebuilt LRFS -> custom 2-group pkg (pipeline verified; **encoder round-trip is the open gate**; static-only, flash per change). APP route: resident agent — must be **bootstrapped by the FW route anyway** (updater = only proven persistent-write path).
- **F6 shortcuts — big discovery [V]:** stock HU **already ships a data-driven `ShortcutService`** (`ShortcutCreate/Delete/Move/GetButtonList/Subscribe` ops, JSON `buttonInfo` with name/iconKind/screenID/funcID, PDM persistence, own MQs, CarPlay/AA position handling) -> F6 may NOT require SWF patching; FFDec compiled-menu route = fallback. Third-party target extensibility [GAP], bench-testable.
- **F9 [V]:** context only — stock boot machinery catalogued (AIR hibernation preload, zram, PRCM 124-component phases/priorities) as design constraints for a future agent.
- **Install channel [V+I]:** `RPRO8ARPC` (updater soft_vup) dominance re-confirmed in DN_REPRO. **New [V]:** stock udev (`20-auto-mnt-usb.rules` -> `mount_chk.sh` -> `/tmp/usb_path`) **auto-mounts any USB stick to `/media/usb-*` with zero interaction** — materially strengthens hypothesis (a) (resident runtime reads the Key already-mounted volume). New hypothesis (c) [V]: stock COMM/remote staging path (`/data/swupdate/remote_data/ALLUPD-NAVI.pkg`, SCOMO events). Evidence chain documented: guide quotes, DLT experiment, iAP2 verdict, persistence surfaces (rootfs rw-mode ambiguity flagged for bench, `/data` has no stock exec hooks, PRCM/systemd registration, sample component manifests). **Plan A sniff spec concrete:** AP impersonation with fixed password (documented in the doc) to capture the bundle format; USB timeline with ESP32-S3/Pi; HU-side DLT/filesystem forensics discriminator table; in-line USB MITM = hardware gap.
- **Side finding [V]:** `serial-getty-ttySC0` (UART root shell) exists in v14 rootfs but no `.wants` symlink found — enablement on our unit [GAP].
- **Synthesis (self-sufficiency order) [I]:** (1) dump-rig car session (blocking step, bench-PASS) -> (2) FW `.atf` repack pilot -> (3) Plan A sniff in parallel if/when a Key exists -> (4) APP-route agent bootstrapped through FW. Risk register: sign_verify acceptance of a modified rootfs never observed on real hardware.

## Roadmap cross-references

Prioritized next steps live in `docs/2026-12-17-roadmap.md` (sections A–H); the highest-value new items surfaced by these investigations:
- **Cluster boot animation pilot** (roadmap §F): stock `OpeningAnimation_Meter` slot exists but ships empty — asset-only firmware change; cheapest end-to-end test of the FW pipeline.
- **Bench tests, no car needed** (roadmap §F/§C): `MeterAppSvc` client prototype; `ShortcutService` third-party extensibility probe (F6 may need no SWF patch at all).
- **Live data capture** (roadmap §A): parked DLT shows zero live rpm/speed/tpms values — driving capture or external CAN logger.
- **BLE peripheral access RE** (roadmap §H): the #1 unknown for Track-style (RaceChrono) integrations.
- **Install-channel sniff, Plan A** (roadmap §H): AP impersonation + USB timeline + post-install DLT forensics — needs a RankTec Key in hand.
