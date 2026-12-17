# F3+F7+F8 — Vehicle Data & CID Meters (中控仪表): what the HU receives, where RankTec's data comes from, and how we would build it

**Unit:** GR86 2023 · HU Denso CP1 · firmware `TG7CMM130-680` · region EU · cluster: 7" TFT MID + 8" CID (center screen)
**Date:** 2026-12-17
**Scope:** RankTec F3 (CID center meter: RPM bar, TPMS, over-speed/oil/water alarms — RTI-000003/000052/000057), F7 (vehicle settings app — RTI-000035), F8 (OBD module companion — RTI-000058).
**Sources:**
- DLT corpus (real HU logs, 11–15 dic): `fw-intake/pi-backup/{drec.tgz,drec2.tgz,drec_dec12.tgz,drec_12dic_noche}` + `drec_coches/{dec13_cierre,dec15_prueba8}` — extracted under `work-dlt/` (local evidence area, not versioned) (this doc's evidence area).
- Firmware RE: GR86 v14 Linux rootfs (mounted `/mnt/g86v14`), GR86 v11 QNX `basefs_unpacked_g86.img`/`early_unpacked_g86.img` (libs extracted to `work-dlt/qnxlibs/`), pre-extracted `fw-intake/{devc_metermid_g86.bin,cfg_libdispcan.so,canmid_uart_g86.bin,MeterCore_g86.bin}`.
- RankTec dumps: `ranktec-re/{guide.html,page_store_development.html,page_dev_2.html,page_dev_3.html}`; vendor notes (not versioned): ranktec.md.
- Repo docs cross-refs: `docs/can/2026-12-16-vehicle-data-app-feasibility.md` (read in full; this doc extends it), `docs/architecture/2026-12-16-hu-architecture-map.md` §5/§6, `docs/personalization/2026-12-16-hu-customization-aa-cluster-wallpapers.md` §2/§3, `docs/2026-12-17-roadmap.md` A/F.
- Web: Toyota EU newsroom/press pack (GR86, 2022/2024), Toyota JP manual (86 2025.08), gr86.org threads, tpms.com.au/Huf listings.
**Method:** fully offline (firmware + logs + dumps); nothing flashed; no CAN transmit.
**Convention:** **[V]** verified (symbol/string/log/measurement) · **[I]** inference · **[GAP]** no evidence.

---

## 0. Corpus mined (DLT evidence base)

| corpus | origin | files extracted (selected contexts) | size |
|---|---|---|---|
| dec11a / dec11b | `drec.tgz` / `drec2.tgz` (`all/` pre-extracted, sessions 2026121117/18) | 932 + 932 | 233 + 233 MB |
| dec12 | `drec_dec12.tgz` (= `drec_export.tgz` = `drec_noche_ext.tgz`, flat, ~1.2 GB export) | 1517 | 385 MB |
| dec12_noche | `drec_12dic_noche/CP1CCU_DREC/20261212215130` | 932 | 233 MB |
| dec13 ×7 | `drec_coches/dec13_cierre/CP1CCU_DREC/2026*` (7 sessions, "cierre"=lock tests) | ~750 each | ~185 MB each |
| dec15 ×2 | `drec_coches/dec15_prueba8/CP1CCU_DREC/2026*` | 102 + 1273 | 26 + 322 MB |

Contexts extracted per corpus: `DN_CID, DN_MET_APP, DN_DISP, DN_CANMID_AP, DN_CANMID_LIB, DN_MODE_VMG, DN_MODE_MDT, DN_CPAA, DN_MYSUBARU, DN_HMIFW` (+`DN_LBUSPROXY` where present). Total ≈ 10.9k files / 2.7 GB scanned with ripgrep (binary-as-text) + the Denso DLT record layout from `tools/dlt/dlt_parser.py`.

**Corpus caveats [V]:** all captures are parked/stationary (no driving); the HU does not log received CAN frames at the recorded log level (`RCV_FRAME` absent — feasibility §10); QNX-side services without DLT logging are invisible. Negative findings below are "not in these logs", not "impossible".

**Context identities decoded this session [V]** (from `/mnt/g86v14/etc/dlt_logstorage.conf` + `fw-intake/cfg_dlt_logstorage.conf`):
- `DN_CID` ← ctx `2ACI` ("DAIRECO_DN_CID_2ACI"), appid bytes `CID\0`+`2ACIC\0`, ECU1 records. Fed by `usr/bin/cidlog` + `libcidlog.so` (QNX): a POSIX-mq bridge reading queues `/CidlogLibQueueCUS`, `/CidlogLibQueueSIDS`, `/cidEventQueue` → DLT. Content in corpus: only `ERROR_ID=c8,c9,ca,cb,cc,cd,ce,d0,a1,14,9e` hex codes (customization-side error ids). **No vehicle values.**
- `DN_MODE_MDT` ← ctx `2MDT` (+AMCO/DEF ADIT-reserve): HMI mode/routing manager (source/sink connection graph `SRC_AUDIO/RADIO_FM/PHONE→SINK_*`, `RequestMode`/`ConfirmInterruptState` modeID/modeKind/seatKind, `VIEW_INTENT_REARCAM_REARVIEW`). Not vehicle data.
- `DN_MODE_VMG` ← ctx `2MVM` (appid `VMNG2MVMC`): `LayoutControlMaster`/`ImageQualityManager`/ILM surface compositor (1600×480 surfaces). Not vehicle data.
- `DN_LBUSPROXY` ← ctx `2BPX` (FILTER52; the QNX-side counterpart `TRC_BPX` ← ctx `2ABP` = "BUSPROXY_COMLOG"): Linux-side QNX bus-proxy comm log; payloads binary (no printable vehicle strings; the 4 "tpms"/8 "oil" regex hits are random printable runs, e.g. `TIReoz`). Not a vehicle-data source.
- Vehicle-data traffic lives in: `DN_DISP` (QNX display/CUS service; ctx `2DSP,2DMS,2CUS,2INF,2SID,2SLB`), `DN_CANMID_AP/LIB` (CAN middleware registrations), `DN_MET_APP` (HU→cluster content, ctx `2AMI,2AMC,2AMS,2AMM,2AME`).

---

## 1. Question (1) — What vehicle data does OUR HU already receive?

### 1.1 DLT corpus findings (real HU logs) [V]

Exact strings found, with contexts/counts (dec12 flat corpus unless noted; identical patterns in dec11/dec12_noche/dec13/dec15):

| signal | log evidence | count/dec12 | verdict |
|---|---|---|---|
| gear | `_DspInfo_ShiftPos(d=1,c=0/1,f=0)` — DN_DISP | 347 | **customization handshake** (`DspInfo_ShiftPosProperty` lives in `libVehicleCustomizationsvcontainer.so`), values d/c/f are config states, not live lever position |
| rpm | `[SVC][PRO]DspInfo_RevRpm(dsp=20\|70,conn=0\|1,failure=0,min=20,max=74,confirm=0)` — DN_DISP | 169 | **configuration** (feasibility §4 confirmed): min/max u8 = 20/74 → the CID tach-bar range setting (×100 rpm ⇒ 2000–7400 rpm; GR86 fuel-cut ~7500 [I]); `dsp=20\|70` toggles the two range endpoints |
| odometer | `SKIP ODOMETER value update` — DN_DISP | ~88 | odometer **value path exists** (update arrives) but is skipped in parked state |
| speed→cluster | `MSG:recv SEND_SPEED_LIMIT` — DN_MET_APP | 133 | sign-assistant speed limit only |
| eco gauge | `MSG:send ECOgaugeAreaDispInfoFunc` — DN_MET_APP | 177 | consumption gauge (HU→cluster content) |
| HU→cluster UART | `devc_metermid` string `MIDDraw Down Black screen OdoVal[0x%02X×4] DigitalSpeed[0x%02X %02X] AnalogSpeed[0x%02X %02X]` (QNX early driver, `/dev/MeterCom` multiplexer) | — | **speed (digital + analog needle) and odometer cross the HU→cluster UART** inside the MIDDraw stream [V-string] |

**Negative results [V] across all 13 corpora (11–15 dic):** zero `reportGearData`/`i4Gear`/`SENSOR_GEAR`/`SENSOR_SPEED`/`speedData` lines; zero live RPM values; zero TPMS/tire-pressure strings (only `TIReoz` binary noise in DN_LBUSPROXY); zero oil/coolant temp values; zero door/lock/window state strings (dec13 "cierre" lock sessions log nothing door-related in the extracted contexts). Consistent with feasibility §6 caveat: no driving data in the captures + no RCV_FRAME at this log level.

### 1.2 Firmware RE — the definitive service list (GR86 v11 QNX + v14 Linux) [V]

**Real-time vehicle data the HU receives** — `libVehicleInformationServicesvcontainer.so` (QNX), fed by the `vsi` binary (CAN→services bridge: `vsi` imports `VehicleInformationServiceService::_VehicleSpeed/_ShiftPos/_Odometer/_Rev/_LowFuelWarning/_SteeringAngle/_GsHvInfomation/_DrivingStatus/_Ig/_IgCan/_Acc/_Pkb/_HandlePosition/_Adim/_Bright/_Ill/_NightMode/_DrivingRegulation/_TestTerminal…`), distributed over the service bus to the Linux guest:

| property | type/signature (demangled) | meaning |
|---|---|---|
| `VehicleSpeedProperty` | `Setspeed(unsigned short const&)`, `_VehicleSpeed::Getspeed(u16&)` | vehicle speed u16 |
| `ShiftPosProperty` | `Setvalue(nativesc::VehicleInformation::ShiftPosInfo const&)` + ValidStatus | gear/shift position |
| `OdometerProperty` | `Setvalue(unsigned int const&)` + `Setunit(UnitDistance)` | odometer u32 + unit |
| `RevProperty` | **`Setvalue(bool const&)` / `Getvalue(bool&)`** | **bool ⇒ "Reverse" (R selector state), NOT revolutions** — corrects the architecture-map §5 speculation "(revolutions)"; a bool cannot carry rpm. Feeder likely reverse-lamp/selector CAN signal [I] |
| `LowFuelWarningProperty` | `Setvalue(bool const&)` | low-fuel warning flag (no fuel level/quantity) |
| `SteeringAngleProperty` | `clERKs` (s16) | steering angle |
| `GsHvInfomationProperty` | `GsHvInfo` struct | G-force/high-vertical info |
| `DrivingStatusProperty` | `Setrunstatus/Setlowspeed1/Setlowspeed2/Sethighspeed` (bools) | driving-state flags |
| `IgProperty`/`IgCanProperty`/`AccProperty`/`PkbProperty`/`BrakeHoldProperty`/`HandlePositionProperty` | bool/struct | ignition, ACC, parking brake, brake hold, handle pos |
| `Adim/Bright/Ill/NightMode/ForcedDayMode/DrivingRegulation` | bool | lighting/regulation states |

**There is NO** RPM property, **NO** per-tire TPMS pressure property, **NO** oil/water temp value property, **NO** door/window/lock-state property, **NO** fuel-level property anywhere in: the three QNX vehicle libs (`libVehicleInformationServicesvcontainer.so` 22 properties — full list above; `libVehicleParametersvcontainer.so` 8 params: `Param_Can/Param_Indata/Param_Meter/Param_Current_*/Stc_State/Data_CPRMKey`; `libVehicleCustomizationsvcontainer.so` 121 `DspInfo_*` — configuration, §1.3), the Linux AIR catalog (`ServiceContainer.ane/catalog.xml`: 28 `vehicleinformation` classes = exactly the list above), or the DLT corpus. [V-absence]

**Linux consumers (re-verified on v14 rootfs) [V]:** `androidauto_ps` links `libVehicleInformationServicesvcontainer.so` and subscribes `ShiftPosInfo`+`ValidStatus` (boost signals); `carplay_ps` strings `Received Request to send VehicleSpeedData - NMEA PASCD sentences`, `MakePASCDData`, `ShiftPosDataSave`; `system_setting_service` (Linux) references Tpms/Odometer + `MTN_POPUP_ID_TIRE`; `smartDeviceLinkCore` references Odometer; `libHMIsvcontainer.so` (AIR bridge ANE) exposes the whole property set to the SWF views.

**CAN layer (feasibility §10, unchanged):** HU RX = closed set of 21 CAN-IDs (static table in `libcanrcv.so` @0xaae0, linked ONLY by `CANMID_UART` daemon over `/dev/uart1`); TX = 0x6B1/0x6BA/0x6BB. Collaborator multi-bus logging: **RPM = CAN-ID 0x040 bytes 2–3 LE mask 0x3fff, circulating on the EC bus where the HU sits**; HU subscribes 0x040 (apps 5,9,11–14) with mask `0x40008000` (bits 15/31) — non-overlap with the RPM field remains the open tension [GAP, feasibility §11]. So **the HU's CAN frontend physically receives frames containing RPM, but no HU service exposes an RPM value** [V both sides].

### 1.3 What the HU can configure (customization channel) — and the TPMS/oil/water specifics [V]

`VehicleCustomizationService` (QNX `system_setting` 2.2 MB + `libVehicleCustomizationsvcontainer.so` 4.2 MB; Linux side `system_setting_service`; writer path `stc` → `STC_Update_VehicleParam` (libstc_if) → CAN; `stc` carries `_MET.csv`/`_CAN.csv` parameter tables):

- **TPMS:** only *mode/display configuration* — `_DspInfo_Tpms::Getdisplay(EN_DspTpms&)`, `_DspInfo_TpmsCstm::Getdisplay(EN_DspTpmsCstm&)`, `_DspInfo_Support::Gettpms_cstm_mode(EN_TpmsCstmMode&)`, ops `Set_TpmsOps`/`Set_TpmsCstmOps`, enums `EN_SetTpms`/`EN_SetTpmsCstm`. UI strings (allWords VehicleSetting, US English): **"TPMS Mode Setting: Normal Mode / Loading Mode / Towing Mode"** (resname 020-04998/04999 and 020-05514…05517). No pressure-value API anywhere. Early image also carries a lone `TPMS_CUST` string (data table, no adjacent symbols) [V-string, meaning GAP].
- **Oil/water temp:** `DspInfo_VsmFavorite_OilTemp` (carrier `operator()(short const&, ConnStatus, FailStatus, …)`; `Getdisplay(short&)`, `Getrange(EN_Range&)`, `Gettemp_unit(EN_TempUnit&)`, Getconfirm/connect/failure) and `DspInfo_VsmFavorite_WaterTemp` (carrier `operator()(char const&,…)`; `Getdisplay(char&)`, **`Getwater_status(EN_DspWaterStatus&)`**, Getrange…). `system_setting` logs: `[SVC][PRO]DspInfoWaterTemp(dsp=%d,conn=%d,failure=%d,confirm_status=%d,water_status=%d,range_status=%d)`, **`WaterTemp Fail to Normal[%d][%d]` / `WaterTemp Normal to Fail[%d][%d]`**, and `Send p_hmi_notify_func connect=%d dsp=%d failure=%d hmi_notify_kind=%d confirm=%d water_status=%d unit=%d trip=%d range=%d`. ⇒ the CUS channel delivers a **water-temp zone STATUS (Normal↔Fail transitions) + unit/range/trip config to the HU and forwards it to the HMI**; numeric oil/water temperatures are NOT proven to reach the HU [GAP — numeric values vs zone status unresolved].
- **VsmFavorite family** (which CID gauges to show + their config): OilTemp, WaterTemp, AveFuel, AvgVehicleSpeed (`Gettrip(EN_Trip)`, `Getrange`, `Getspeed_unit`), AcceleratorOpening, Slope, FavSetting1-3. **VsmPreventative**: Avh, Hdc, PowerTrain, SteeringAngle, Vdc, Xmode.
- **Doors/locks (F7 overlap):** `DspInfo_AutoDoorLock/Unlock`, `DspInfo_DriverDoorUnlock`, `DspInfo_RearGateUnlock`, `DspInfo_KeylessEntryBuzzer`, `DspInfo_AutoLockTime`, `DspInfo_WelcomeLamp*`, `DspInfo_MedMirAutoFold/RevTilt`, `DspInfo_SecurityRelocking`… UI strings: "Auto Door Lock/Unlock — Vehicle Speed / Shift into or out of PARK / Ignition OFF / Driver Door Open", "Audible Signal — the vehicle will make a sound when locking or unlocking the door using the remote key", "Hazard Warning Flasher", "Security Relocking". **No window (ventanillas) property and no active-sound property in the EU list** [V-absence].
- **RevRpm display config:** `Getdisplay(u8&)`, `Getrev_rpm_min(u8&)`, `Getrev_rpm_max(u8&)`, `Getconfirm(EN_Confirm)` — the CID tach-bar on/off + range (matches the DLT min=20/max=74).
- **Drive modes:** `DspInfo_SiDrive*` (Acn/Awd/Dam/Dccd/Egi/Eps/Eye/Tcu individual + mode info), `DspInfo_Xmode` — the OEM "DRIVE MODE SELECT" UI (Comfort/Normal/Sport/Sport+/Individual/Track strings present).

### 1.4 The OEM CID already has a gauge widget (MiniCarInfo) [V]

`/mnt/g86v14/usr/etc/hmi_contents/`:
- `VIEW_MODE_MINI_CAR_INFO` view exists in the EU firmware. Design atlas `resource/design/VIEW_MODE_MINI_CAR_INFO/High/…xml`: `WgtOilTemp`, `WgtWaterTemp`, `WgtFuelECO`, `WgtAccel`, `WgtAngle`, `WgtBoost`, `WgtTripA/B/AVGA/AVGB`, `WgtCmps`, `INF_Icon_SpeedLimit_Base/Sp`, weather icons, `Graph_Angle`.
- allWords MiniCarInfo (US English): `Cold / Norm / Hot / ℃ / ℉ / km/h / MPH / % / km/l / MPG / l/100km / φl/100km / compass points / SUN…SAT / Weather / Speed Limit / AVG. / Fuel Cons. / Angle / Accel / Speed / **Water Temp** / **Oil Temp** / 3H / 6H / Calendar`.
⇒ the OEM CID can show oil-temp and water-temp gauges (zone style Cold/Norm/Hot), fuel economy, avg speed, G, angle, trip, speed limit. **The numeric source for these widgets is not in the service catalog** [GAP] — candidates: the CUS/VSM channel (water_status/unit/trip/rip flow proven, §1.3) and/or navi-side VSM data. The widgets' EU enablement is also unproven [GAP].
- No EU CID view displays per-tire pressure: hmi_contents tire-pressure/TPMS mentions are limited to `Director20FHI.swf`, `VIEW_MODE_SERVICE_DIAG/SOFTWARE_UPDATE*.swf` (diag), catalog/ANE (the mode-setting classes) and Setting/ProfileSetting allWords (the "TPMS Mode Setting" strings). [V]

### 1.5 Verdict for question (1)

- **Already received via verified paths [V]:** vehicle speed (u16), gear/shift position (ShiftPosInfo), odometer (u32+unit), reverse state (bool), low-fuel warning (bool), steering angle (s16), G-info, ignition/ACC/parking-brake/brake-hold, lighting states, water-temp **zone status** + VsmFavorite configs, and the full DspInfo customization set (write-capable).
- **Received at the CAN frontend but not exposed by any service [V]:** RPM (0x040 bytes 2–3; EC bus) — consumption/mask tension [GAP].
- **NOT received on any verified path [V-absence]:** engine RPM as a service value, per-tire TPMS pressure, numeric oil/water temps, door/window/lock states, fuel level.
- Extension of feasibility doc: §3/§4 confirmed (ShiftPos/RevRpm handshakes are config; no live values in corpus); §5 extended (HU→cluster UART carries OdoVal/DigitalSpeed/AnalogSpeed — devc_metermid string); §7 "RPM: no source" stands for services, but 0x040 subscription is a concrete in-HU option (§4 below); **correction:** architecture-map §5's "Rev (revolutions)" speculation is wrong — `Rev` is bool = reverse.

---

## 2. Question (2) — Where does TPMS come from on the GR86 EU?

- **System type: direct, per-wheel valve sensors, 433 MHz.** Toyota EU press (newsroom 03-06-2022 + UK press pack 03-2024): "The tyre pressure warning system gives **individual pressure readings for each tyre in the multi-information display** and can be **calibrated for two different sets of tyres**." Aftermarket OE sensors listed for BRZ ZN8 2022-2025 / GR86: Denso 550-0118 (BRZ, per gr86.org) / Pacific PMV-E000 / Huf UVS7050.T6 (GR86 gen2), 433 MHz [web-V]. Sensor IDs are **registered into the "tire pressure warning computer" via the OBD2 port** with a TPMS tool (gr86.org thread; JP manual: initialization via reset switch, ID registration by dealer) [web-V] ⇒ a TPMS ECU exists and is OBD-addressable [I].
- **Display location on EU cars: the 7" cluster MID, not the 8" HU.** JP manual (same platform family): "Driving information 4 (vehicles with TPWS): displays each tire pressure"; gr86.org users: pressures shown "in the information screen on the cluster", scrollable with steering-wheel switches beside oil temp/G-meter [web-V]. Our EU firmware agrees: the HU has only TPMS *mode* configuration (§1.3) and no pressure view (§1.4).
- **So on our car:** sensors → TPMS ECU/receiver → **cluster** (its own CAN node [I]) → MID display. The HU is not in the verified pressure path [V-absence]. Which CAN ID/bus carries per-tire pressure: **[GAP]** — not among the HU's subscribed IDs with a proven meaning (no DBC; collaborator observed 0x048/0x228/0x321/0x322/0x323/0x325 never circulating; TPMS pressure would live on a body/bus-segment ID we haven't identified).
- Lead (weak): on BRZ the MySubaru telematics app also shows tire pressures (gr86.org) ⇒ pressure data reaches the DCM/connected-services network [I-web]; no evidence it reaches the HU.
- RankTec's RTI-000057 ("some China-version models have no tire-pressure data — adapting") proves their CID TPMS reads a **vehicle-side feed whose availability varies by model/market** — i.e., HU-internal data, not a generated value (§3).

---

## 3. Question (3) — How does RankTec get data for its CID gauges?

**What they declare (kanban literals, `ranktec-re/page_dev_*.html`):**
- RTI-000003 · 中控仪表 · RELEASED 0.14.13 (2026-10-22): 「优化转速条刷新，让转速变化显示更连贯」 — smoother **RPM bar (转速条)** refresh on the CID meter.
- RTI-000052 · 中控仪表 · RELEASED 0.16.2 (2026-12-07): 「中控多套内置表盘支持**四轮胎压显示**，并优化**超速、油温、水温**等默认报警阈值与提示音表现」 — multiple built-in CID dials with **4-tire pressure** + default alarm thresholds/sounds for **over-speed, oil temp, water temp**.
- RTI-000057 · 中控仪表 · IN DEV: 「针对部分国内版车型胎压暂无数据显示的反馈，正在持续排查并适配」 — some China models show **no** tire-pressure data; adapting.
- RTI-000035 · IN DEV: 「搭配即将推出的 RankTec OBD 模块，直接在原厂中控屏设置**主动声浪、门锁、车窗与胎压**等实用功能」 — with the upcoming OBD module: configure active-sound (主动声浪), door locks, windows, TPMS on the OEM CID.
- RTI-000058 · IN DEV: 「配合即将发货的 RankTec OBD 模块，提供原厂车辆**隐藏设置**及**更丰富的车辆实时数据**支持」 — hidden settings + richer real-time data via the OBD module.
- RTI-000045 · TESTING: web designer for 主仪表 (main meter) **and** 中控仪表 (CID), one-click sync to both.
- RTI-000023 · RELEASED: Track app gets driving data/speed from **RaceChrono via Bluetooth** (external device, not the HU feed).

**Analysis [I, strong]:**
1. **The CID gauges (0.14.13/0.16.2, Oct–Dec 2026) predate the OBD module** (RTI-000058 still "开发中…将随模块发货陆续上线" = ships later). ⇒ their RPM bar / TPMS / temp alarms run on **HU-side data**, not the OBD dongle.
2. RTI-000057 (model-dependent TPMS absence) ⇒ the TPMS numbers come from the **vehicle feed reaching their HU** (China-market BRZ 2022/2025 Denso HUs — the platform their vendor statements name), whose firmware apparently exposes tire pressure on some models and not others. Whether that's a China-firmware TPMS *service* or their runtime subscribing CAN directly is **[GAP]** (we have no China firmware to check).
3. Their runtime has deep HU access ("apps run natively on your factory head unit", vendor: "Linux-based head unit", persistent 「车机环境」 runtime) — enough to (a) subscribe the QNX/Linux service bus beyond the OEM AIR catalog, and/or (b) register as a new CAN subscriber through `CANMID_UART` (16 AppID slots per CAN-ID; feasibility §10.3), which would explain RPM from 0x040 without an OEM RPM service. [I]
4. The OBD module (F8) is positioned for what the HU feed **cannot** give: hidden settings writes + "richer real-time data" (RTI-000058) — i.e., the same split we derived: HU-internal for gauges, external OBD for beyond-feed data. The vendor's Reddit detail ("dedicated cable connecting the head unit to the instrument cluster, originally included for other Subaru models") matches our `/dev/MeterCom` UART finding (§1.1) — their cluster apps plausibly inject content through that same path. [I]
5. Active sound (主动声浪 = engine/exhaust sound enhancement, not the OEM lock-beep "Audible Signal"): no OEM property exists (§1.3) ⇒ needs the OBD module or an external amp path; on EU GR86 there is no factory active-sound to toggle. [V-absence + I]

---

## 4. Question (4) — If we need data the HU doesn't receive: external CAN interface

**Doctrina (ranktec.md):** CAN is NOT part of the HU-access vector (RankTec's proven vector = USB-iPod emulation + WiFi/nube); using CAN as a **parallel data source is fine**. Everything below is receive-first.

**Hardware at home [V, ranktec.md inventory]:**
- **nanoESP32-C6** (V1.7.11, MuseLab/UNIT Pulsar): has **TWAI (CAN controller)** + onboard need for **SN65HVD230** (3.3 V CAN transceiver) → OBD/CAN logger. Caveat: the C6's USB is fixed Serial/JTAG (CDC) — no TinyUSB/OTG, so no USB-CAN-probe role; fine as a standalone logger (UART/USB-CDC to the Pi, or WiFi).
- Arduino Uno: descartado (16U2 serial bridge). ESP32-S3 DevKitC: the iAP2 probe role, not CAN.

**Tap points, in order of value:**
1. **OBD-II port** (pin 6 HS-CAN / pin 14 LS-CAN): standard for RPM (PID 0x0C) and coolant temp (PID 0x05) [V-general]; the TPMS ECU is OBD-addressable (sensor-ID registration flows through OBD, §2) ⇒ tire pressures may be readable via a proprietary/TPMS-ECU request [GAP — needs discovery]. Which power bus the OBD pins mirror on this car: [GAP].
2. **EC bus at the HU connector**: collaborator logging proved RPM (0x040) circulates on the EC bus — the HU's own bus segment; a passive tap there gets RPM/speed/gear-adjacent traffic without opening the HU. [V-collaborator for 0x040; tap point = physical work]
3. **Body/bus segment for TPMS**: unknown ID/bus [GAP] — discover with a passive sniffer sweep (inflate/deflate a tire while logging; watch for the 4 pressure values changing).

**Software plan [I]:** ESP32-C6 TWAI @ 500 kbps (bus speed on this car [GAP — confirm by sniffer]) → ring-buffer → stream to the Pi (UART-CDC/WiFi-UDP) → DLT-style pcap for offline decoding; deliver to a CID app over WiFi/BT/USB-CDC into the Linux guest. **Safety: receive-only by default; never TX on vehicle buses** (the HU itself TXes only 0x6B1/0x6BA/0x6BB with near-zero initial data — feasibility §10 — which is not a template for us to imitate).

**In-HU alternative (no external hardware) for RPM:** register a new subscriber with `CANMID_UART` for 0x040 (the daemon validates against the static 21-ID table — 0x040 is in it; 16 fd slots per ID, error `[TRC]%d,%d fd over` when full; feasibility §10.3). Requires firmware-level integration (our Fase-2 app path) + solving the mask-tension [GAP] via live `RCV_FRAME` capture at daemon log level. Gear is not a standard OBD PID — for gear, the in-HU `ShiftPosInfo` service (§1.2) is the better source anyway.

---

## 5. Question (5) — How would we display on the CID (and how does that compare to the cluster/F2)?

**CID = the 8" center screen, Linux guest [V]:**
- OEM HMI = Adobe AIR app: `Director20FHI.swf` + 135 `VIEW_MODE_*.swf` views in `/mnt/g86v14/usr/etc/hmi_contents/`, bridged to QNX services by `ServiceContainer.ane` (`libHMIsvcontainer.so` + `catalog.xml` — the full property catalog in §1.2/§1.3), composited via Weston/ILM (`DN_MODE_VMG` logs the surface layer).
- RankTec-style apps "run natively on your factory head unit" (vendor, Linux-based HU) with their persistent 「车机环境」 runtime — i.e., **free-rendering apps on the Linux guest are a proven commercial pattern on this exact platform**.
- Our own paths (repo): custom-firmware HMI views (.swf/.xml + AnimationManager — personalization doc §3; caveat: Denso SWF = ZWS+LZMA variant that resists standard decompression, feasibility §6) or native apps delivered through our updater channel (docs/apps/2026-12-13). A gauge app on the Linux guest renders with ordinary GPU/2D — **no fixed-renderer constraint on the CID**.

**Cluster (F2) is the constrained one [V, roadmap F]:** `MeterAppSvc` → `libdispmet` (`DISPLIB_Met_Send`) → `/dev/MeterCom` (`devc-metermid`) → **MIDDraw** (self-contained GLES renderer; IPC `/dev/shmem/platform/meterready`, `/dev/screen/0/blt-%d`); ~80 `SEND_*` message types; **no free-form "draw this" API** — feed structures or patch MIDDraw. RankTec's cluster designer (RTI-000045) + layout hooks in `libMeterAppSvcsvcontainer.so` (`DispMetLayoutState/DispMetMapDispState/ECOgaugeAreaDisplayInformation/StatusAreaDisplayInformation/MeterEcuVersion…` [V]) are how they stay inside that model.

⇒ **CID gauges are the easy half**: render freely on the Linux guest; data via service-bus subscriptions (same hydra bridge `androidauto_ps`/`carplay_ps` use) for speed/gear/odo/rev/low-fuel/steering/G, plus external-CAN or daemon-level 0x040 subscription for RPM, plus discovery work for TPMS/numeric temps (§2/§4). The cluster half (F2) stays data-driven-structures-only.

---

## 6. Per-functionality synthesis (a–e)

### F3 — CID center meter (中控仪表): RPM bar, TPMS, alarms
- **(a) RankTec declares:** smoother RPM bar (RTI-000003, 0.14.13 RELEASED); 4-tire pressure dials + over-speed/oil-temp/water-temp alarm thresholds & sounds (RTI-000052, 0.16.2 RELEASED); China-model TPMS adaptation (RTI-000057 IN DEV); web gauge designer syncing cluster+CID (RTI-000045 TESTING).
- **(b) Our HU today:** speed/gear/odo/reverse/low-fuel/steering/G via VehicleInformation services [V §1.2]; RPM at the CAN frontend (0x040) but no service [V §1.2/§4]; TPMS pressure NOT received (cluster-only display; HU has mode-setting only) [V §1.3/§2]; water-temp zone status via CUS, numeric temps unproven [V/GAP §1.3]; over-speed alarm trivially buildable from VehicleSpeed [I]. OEM MiniCarInfo widget proves gauge-style CID rendering exists in EU firmware [V §1.4]. DLT corpus: zero live vehicle values in 11–15 dic captures (parked; no RCV_FRAME logging) [V §1.1].
- **(c) How we'd do it:** CID app on the Linux guest (free render, §5); data: service-bus subscriptions for what exists; RPM via `CANMID_UART` 0x040 subscription (in-HU, needs daemon-level live capture to close the mask tension) or external logger (§4); TPMS via external CAN discovery (OBD first, then bus sweep) — no internal shortcut exists on EU [V-absence]; alarms: over-speed from VehicleSpeed, water over-temp possibly from `water_status` (Fail transition) pending numeric-value GAP, oil temp needs external source.
- **(d) Gaps:** mask tension 0x040 [GAP]; AppID→service map [GAP]; MT gear behavior of ShiftPosInfo (feasibility §6) [GAP]; numeric oil/water temps to HU [GAP]; TPMS pressure CAN ID/bus [GAP]; MiniCarInfo numeric source [GAP]; whether China HUs expose a TPMS service (would explain RTI-000057) [GAP — no China firmware].
- **(e) Next steps:** (1) driving session + DLT export at daemon log level (`RCV_FRAME`) → assign 0x040 consumption + verify ShiftPosInfo on MT; (2) bench: ESP32-C6+SN65HVD230 emulate/verify 0x040 RPM framing; (3) OBD-port passive capture: identify bus + RPM PID 0x0C + TPMS discoverability; (4) tire pump/deflate session with sniffer to find the TPMS pressure ID; (5) prototype CID gauge app consuming VehicleSpeed+ShiftPos (both [V]) before adding RPM/TPMS.

### F7 — Vehicle settings app (原厂设置增强, RTI-000035 IN DEV)
- **(a) RankTec declares:** with the OBD module, configure 主动声浪 (active sound), 门锁 (door locks), 车窗 (windows), 胎压 (TPMS) on the OEM CID.
- **(b) Our HU today:** the OEM CUS channel already writes/reads a large settings set — Auto Door Lock/Unlock (+conditions), DriverDoor/RearGate unlock modes, keyless buzzer, welcome lighting, mirror fold/tilt, security relocking, lights, wipers, drive modes (SiDrive*), X-Mode, **TPMS mode (Normal/Loading/Towing)**, RevRpm display range [V §1.3]; UI strings prove the OEM screens exist ("Loading/Changing vehicle customization settings…"). **Windows: no property** [V-absence]; **active sound: no property** (EU car has no factory active sound) [V-absence].
- **(c) How we'd do it:** for CUS-supported items, reuse the existing path (HMI → `system_setting` CUS service → `stc` → `STC_Update_VehicleParam` → CAN TX 0x6B1/0x6BA/0x6BB) — an app can call the same service-bus ops (`Set_TpmsOps`, `Set_*` ops in catalog.xml [V]) instead of new CAN work; per-item car support is answered by the `DspInfo_*Support/Available` properties (support matrix read from the car) [V symbols]. For windows/active-sound: external OBD module like RankTec's (body-module commands) — [GAP] commands/safety, do not attempt without it.
- **(d) Gaps:** which settings the EU GR86 actually supports (support-matrix readout pending); CAN TX framing for customization writes [GAP, feasibility §10]; window/active-sound command sets [GAP].
- **(e) Next steps:** read the support matrix from our car (DspInfo_*Support/Getdisplay dumps via a debug session or DLT at the right level); test ONE harmless write (e.g., Audible Signal / interior-light timeout toggle) with DLT capture of the CUS→CAN path; map `stc` `_CAN.csv`/`_MET.csv` tables (strings present [V], content [GAP]).

### F8 — OBD module companion (RTI-000058 IN DEV) + enriched data
- **(a) RankTec declares:** hidden vehicle settings + richer real-time data via their upcoming OBD hardware.
- **(b) Our HU today:** the HU already owns a **diagnostic CAN channel**: `libdispdiagcan.so` (`DISPLIB_DiagCan_Write/Read` over UART, UDS SID-based — `[rev thread] SID(0x%x) is unknown`) [V]; `stc` holds `_CAN.csv`/`_MET.csv` param tables + `Param_Can/Param_Indata/Param_Meter` services [V]; dealer-menu DREC export itself flows through this stack. Enriched real-time data (RPM/TPMS/numeric temps) is exactly what the HU feed lacks (§1.5) — hence RankTec's dongle.
- **(c) How we'd do it:** the nanoESP32-C6 + SN65HVD230 logger (§4) is our "OBD module": passive CAN at the OBD port (RPM PID 0x0C, coolant PID 0x05, TPMS ECU discovery) feeding the CID app over WiFi/BT/USB-CDC; optionally later mirror RankTec's hidden-settings writes through a proper diagnostic session (UDS via the HU's own diag-CAN path is the *in-HU* alternative to study first — `DISPLIB_DiagCan_*` [V]).
- **(d) Gaps:** OBD pin bus mapping on this car [GAP]; TPMS PID/ID [GAP]; UDS SID catalog for hidden settings [GAP — RE of `libdispdiagcan` + dealer-menu traffic would help]; safety rules for any TX.
- **(e) Next steps:** passive OBD capture session (identify buses/PIDs); RE `libdispdiagcan.so` + `stc` CSVs for the diagnostic vocabulary; decide external-logger vs in-HU diag-CAN reuse for the settings-write feature.

---

## 7. Corrections & cross-references for the repo (for the parent to land, NOT done here — repo untouched)
- `docs/architecture/2026-12-16-hu-architecture-map.md` §5: the "**Rev** (revolutions)" annotation should read **Rev = reverse (bool)** — `RevProperty::Setvalue(bool const&)`, `_Rev::Getvalue(bool&)` [V this session]. Roadmap A's "Rev feed unknown [GAP]" can be narrowed: it is a bool state (reverse selector), fed through `vsi` like the rest of VehicleInformation.
- Feasibility doc §3 table can gain: `SKIP ODOMETER value update` (DN_DISP) and the `devc_metermid` OdoVal/DigitalSpeed/AnalogSpeed string (§1.1 here) as evidence that odometer+speed cross the HU→cluster UART.
- New evidence not yet in repo docs: the full VsmFavorite/Tpms/RevRpm customization API + `EN_TpmsCstmMode` (Normal/Loading/Towing) + `EN_DspWaterStatus` transitions (§1.3); MiniCarInfo widget assets (§1.4); context identities DN_CID/DN_MODE_VMG/DN_MODE_MDT/DN_LBUSPROXY (§0); `libdispdiagcan` diag-CAN channel (§6 F8).

## 8. Evidence index (work-dlt layout)
- `work-dlt/dec12/drec_dec12/` — dec12 flat corpus (14 contexts, 1517 files).
- `work-dlt/dec11a|dec11b|dec12_noche|dec13_*|dec15_*` — other corpora, selected contexts.
- `work-dlt/qnxlibs/` — extracted QNX binaries: `libVehicleInformationServicesvcontainer.so`, `libVehicleCustomizationsvcontainer.so`, `libVehicleParametersvcontainer.so`, `libMeterAppSvcsvcontainer.so`, `system_setting`, `MeterService`, `vsi`, `stc`, `libstc_if.so`, `libdispcan.so`, `libdispmet.so`, `libdispdiagcan.so`, `cidlog`, `libcidlog.so`, `OpeningAnimation_CID`.
- `work-dlt/rg_counts.json`, `mine2.json` — keyword scan aggregates (contexts × categories, samples).
- `work-dlt/mine.py` — first-pass miner (superseded by ripgrep scans; kept for reproducibility).