# Vehicle Data on the GR86 HU — Feasibility of an RPM and Gear App

**Unit:** GR86 2023 · HU Denso CP1 · firmware `TG7CMM130-680` · region EU
**Date:** 2026-12-16
**Sources:** official GR86 firmware ZIPs v11–v14 (MSOC domain) + offline DLT trace from the unit (~1.2 GB, ~5,000 files, dealer-menu export) + US TG1CMM160-980 v14 offline RE of `CANMID_UART`/`libcanrcv.so`/`service_bus` (2026-12-17 — corrections and additions in §10.2, §10.3, §10.4, §11).
**Method:** fully offline analysis (official firmware + unit log trace); nothing flashed.
**Convention:** **[V]** verified against firmware/unit logs · **[I]** inference · **[GAP]** no evidence.

---

## 1. Question and verdict

Question: can an app be created that reads engine revolutions and gear (shift lever position) from the radio?

- **Gear: YES.** The data already reaches the HU via a firmware-verified path, and Android Auto and CarPlay consume it today.
- **RPM: NO.** There is no real-time RPM source in the HU via a verified path. The only similar thing (`DspInfo_RevRpm`) is a **configuration** item, not a measurement (§4).

## 2. Vehicle data architecture [V]

Platform: QNX host (services) + Linux guest (HMI), bridged via the kernel modules `hydra_core`/`hydra_proxy` + `service_bus`.

**QNX side** (basefs.ifs CP1.5 + GR86 v11 QNX rootfs extracted from the official pkg):

- `libVehicleInformationServicesvcontainer.so` — real-time signals: `ShiftPosInfo` (+`ValidStatus`), `VehicleSpeedProperty` (s16/u16), `UnitDistance`, `GsHvInfo`, `HandlePos`. **No engine RPM signal.**
- `libVehicleCustomizationsvcontainer.so` / `libVehicleParametersvcontainer.so` — vehicle↔HU configuration (doors, lights, wipers, ISS, TPMS, CPRMKey…).
- CAN middleware (`CANMID_UART`, `RMCANMiddle`): the HU opens the car's CAN (`CANMID open OK`, `[CAN][Ret] DISPLIB_Can_Init canlib_ret=0`, CAN send queue, `registerReceiveID_Bitmask` ×59,375). HU TX CAN-IDs: **0x6B1, 0x6BA, 0x6BB** [V, from the unit trace].

**Linux guest side** (official GR86 v14 LRFS):

- `androidauto_ps`: registers `SENSOR_GEAR` in `SensorSource` → `reportGearData/i4Gear` (integer); also `SENSOR_SPEED`, `SENSOR_PARKING_BRAKE`, `SENSOR_DRIVING_STATUS_DATA`, localization/GPS/gyroscope/night.
- `carplay_ps`: subscribes to `VehicleInformation::ShiftPosInfo`; forwards vehicle speed to CarPlay as NMEA PASCD (`VehicleSpeedData`), accelerometer PAACD, gyroscope PAGCD and heading GPHDT.
- `system_setting_service`: consumes `UnitDistance`.

## 3. What is verified in the unit's DLT trace [V]

From the offline HU trace (contexts `DN_DISP`, `DN_MET_APP`, `DN_CANMID_AP`; ECU1 records, appid format `STACK2CTX`):

- `_DspInfo_ShiftPos(d=1,c=0/1,f=0)` ×169 — gear position handshake (customization side).
- `[SVC][PRO]DspInfo_RevRpm(dsp=70|20,conn=0|1,failure=0,min=20,max=74,confirm=0)` ×169.
- `ECOgaugeAreaDispInfoFunc` ×267 — consumption gauge (ECO).
- HU↔cluster (MET): `DISPLIB_Met_Send OK` ×1137, `[PII][SEQ]CCU to MET SEND` ×580, `MET to CCU RECV` ×157, `MeterEcuSoftwareVersion` ×134, `MIDDraw` ×181, `SEND_SPEED_LIMIT` ×131.
- Odometer/speed cross the HU→cluster UART: `devc_metermid` carries `OdoVal[..] DigitalSpeed[..] AnalogSpeed[..]` and the trace logs `SKIP ODOMETER value update` (DN_DISP) [V, 2026-12-17 re-read].
- TPMS reaches the HU only as *mode* (`EN_TpmsCstmMode`: Normal/Loading/Towing, customization API); no tire-pressure values appear on any HU-side path — EU GR86 shows pressures on the cluster MID [V, 2026-12-17 cluster-feed re-read].

## 4. `DspInfo_RevRpm` is configuration, not measurement [V]

RE of `system_setting` (GR86 v11 QNX rootfs, extracted from the official `MSOC/TG1CMM/ALLUPD-NAVI.pkg`):

- Class `nativesc::vehicle_customization::VehicleCustomizationService::_DspInfo_RevRpm` with fields `Getdisplay()`, **`Getrev_rpm_min()`, `Getrev_rpm_max()`**, `Getconnect()`, `Getfailure()`, **`Getconfirm()`** (type `EN_Confirm`).
- `cus_convert_rcv_data_to_disp_rev_rpm` converts **received** configuration data for display; service keys `VCSVC_dsp_info_rev_rpm` / `VCSVC_set_rev_rpm`; property changes are logged (`rev_rpm.confirm changed`, `rev_rpm_max changed`…).
- In the unit trace, min/max are constant (20/74) — configuration-item pattern, not live-signal pattern.

## 5. The cluster (MET) receives, does not send, revolutions [V]

- `MeterCore` (QNX) is an HU→MID render hub: ~80 `SEND_*` messages (audio/radio/nav/phone/AA/CP/ECO gauge/speed limit/driver monitoring…). It has fields `tachorev_val`, `tt_revredzone_sts`, `odo_val`/`odo_fail`/`odo_lock`, but in the unit trace **there is no live traffic for any of them**; the only vehicle-related thing crossing is `SEND_SPEED_LIMIT` (sign assistant) and the ECO gauge.
- The cluster does a version handshake (`MeterEcuSoftwareVersion` ×134) but only **receives** display data from the HU (`devc-metermid` shares a UART with the MID apps).

## 6. Caveats

- **[GAP] Manual transmission (MT):** there is no physical gear position sensor (mechanical selection); `ShiftPosInfo` might only be present on AT or be a derived value. A driving session is needed to verify it (drive + DLT export and check whether the values change with gear).
- **[GAP]** The analyzed corpus corresponds to a capture with no driving data (zero `speedData=`/`reportGearData` lines); the paths were verified in firmware, not in live traffic.
- **[GAP]** The SWFs in `hmi_contents/` (`VIEW_MODE_VEHICLE_INFO`, `VIEW_MODE_MINI_CAR_INFO`, `VIEW_MODE_VEHICLESETTING`) are ZWS with LZMA (property byte 0x5d + dict 2 MB) but a Denso variant that resists standard decompression — pending, not blocking for this question.

## 7. Paths for the app

- **App inside the HU** (custom firmware): gear + speed + ECO/consumption + parking brake are viable today (subscription via hydra bridge/service_bus, same as AA/CP do). RPM: no source.
- **External app (mobile) reading via the radio:** closed — iAP2 without an app-level sink and zero open TCP ports (previously verified in the project).
- **RPM outside the radio:** powertrain CAN (ESP32 + MCP25625 transceiver) or standard OBD-II (PID 0x0C = RPM). Gear is not a standard OBD PID.

## 8. Next steps

1. Map the HU RX CAN-IDs — **DONE** (§10 + RE §10.3). Pending: AppID→service mapping (daemon bus config/code) and live capture at the appropriate log level (the daemon logs 9-byte `RCV_FRAME` — real traffic) to assign concrete signals (which ID carries RPM/gear?).
2. Driving session: verify real `ShiftPosInfo` values (especially on MT).
3. Physical CAN capture at the HU connector: does the gateway forward powertrain CAN RPM to the HU segment?

## 9. Methodology and sources

- Official GR86 v11–v14 ZIPs (MSOC domain): GR86 v14 Linux LRFS and GR86 v11 QNX rootfs (`rfs.img` 629,145,600 B, qnx6 fs at offset 0; `basefs.ifs`/`early.ifs` decompressed with dumpifs/LZO).
- Subaru CP1.5 basefs (same platform family).
- Offline HU DLT trace (~1.2 GB, ~5,000 files; export from the dealer menu).
- No dumps/binaries in git; raw logs (which carry VIN and vehicle data) stay out of the repo.

## 10. HU CAN map — decoded from the `DN_CANMID_AP` trace [V]

**Method:** decoding of the `registerReceiveID_Bitmask` records from the CAN middleware (app-id `CAN2AACC`, ECU1): grammar `[u16 len][message]\0` + labeled fields `::: AppID` (u32 LE), ` CAN-ID` (u16 LE), ` Mask` (u64 LE). Full corpus (128 files `DN_CANMID_AP.*`, 177,233 records) → **136 tuples (AppID, CAN-ID)**, 0 parse failures; cross-check against the libcanrcv static table (§10.3). The HU **does not log received frames** (`RCV_FRAME`/`ACK_FRAME` absent from the trace; only transport ACK `ACK[ID:0x%03x, seq_no]`) — the map is of **registrations**, not of signals.

**RX — 21 CAN-IDs** (apps 0–17; mask = 64-bit bitmask, semantics §10.2; format `mask → apps`):

- **0x040** `0x40008000` → 5, 9, 11–14.
- **0x048** `0x8000` → 5, 9, 11–14; `0x7000000` → 4, 6–8, 10–12.
- **0x138** `0xffff0000` → 0, 2 (empty for the rest); `0x0` → 4, 6–8, 10–12.
- **0x139** `0x6000` → 1, 3; `0x1fff8000` → 5, 9, 11–14; `0x0` → 4, 6–8, 10–12.
- **0x228** `0xc000000000000000` → 4–6, 8–10, 12, 13.
- **0x241** `0x3800000000` → 4, 6–8, 10–12.
- **0x321** `0x1000000000000` → 9–11, 13–16; `0x1000007000000` → 13.
- **0x322** `0x1f00000000` → app 13 only.
- **0x323** `0xf00000` → 9–11, 13–16.
- **0x325** `0x4000` → 1, 3; `0xc70fc30000` → 4–6, 8–13.
- **0x328** `0x80000000` → 1, 3, 4, 6–8, 10–12.
- **0x32b** `0x1800000000` → 1, 3; `0x7000000` → 4, 6–8, 10–12.
- **0x345** `0x800000` → 1, 3. **0x34a** `0x30000` → 1, 3.
- **0x390** `0x10ff0001000000` → 1, 3; `0xff00780000` → 4–7, 9–11.
- **0x393** `0x3ff00000000` → 1, 3. **0x39a** `0x6000000` → 1, 3.
- **0x3ac** (the most registered, 69k records) `0x60000`+`0x120100040000000` → 1, 3; `0x100000000` → 5, 9, 11–14; `0x10000000000000`+`0x20000000000000` → 4, 6–8, 10–12; `0x10000000000000` → 15–17.
- **0x651** `0xc004000000000` → 1, 3. **0x68d** `0x0` → 1, 3. **0x6fc** `0xff1f0000000000` → 1, 3.

**App clusters** [I]: apps 1 and 3 are a **mirror pair** (same 13 IDs/masks, counters swapped: app 1 hot on 0x139/0x325/0x345/0x34a/0x651/0x6fc, app 3 on 0x328/0x32b/0x390/0x393/0x39a/0x68d) — two instances of the same "vehicle information" service; the CarPlay stack (`DN_CPAA`) logs `vehicleinformationservice_user.cc` and `CCarplayCombination.cpp`, consistent with this pair. Apps 0 and 2 only 0x138 `0xffff0000` (app 2 very frequent: 13k); apps 4, 6–8, 10 "status" group (0x048/0x138/0x139/0x241/0x328/0x32b/0x390/0x3ac, app 6 hot on 0x390 ×13.8k); apps 5 and 9 sisters (0x040/0x048/0x139/0x228/0x325/0x390/0x3ac); apps 11, 15–17 core 0x321+0x323+0x3ac; app 12 centered on 0x228 (×10.8k); app 13 the only one with 0x322; app 14 centered on 0x3ac (×5.9k). The AppID→service-name mapping remains **[GAP]** — see §10.4.

**TX — 3 IDs**: 0x6B1, 0x6BA, 0x6BB, with `registerInitialData` (initial data mostly zeros = default state; exact framing [GAP] — static defaults recovered, see §11). Each RX registration also carries a constant 0x507 (significance unknown — corrected in §10.3).

**Transport** [V]: `CANMID_UART` communicates over `/dev/uart1` (`UARTMessenger`, `CAN_UART_SendMsgBuilder`, namespace `HCUPF::RMCANMiddle`); library `libcanrcv.so` (QNX early.ifs) with API `CANLIB_Set_rcv_bit_mask`, `CANLIB_Del_rcv_bit_mask`, `CANLIB_Set_rcv_data`, `CANLIB_Reset_fixed_data`, `CANLIB_Notify_DiagMask` and callbacks `CANLIB_cb_vehicle_parameter_confirm`, `CANLIB_cb_power_status`.

### 10.1 What the map does NOT say [GAP]

The meaning of each ID (no DBC in the firmware or in the trace); in particular, **which ID carries RPM or gear** requires DBC or live bus capture. The physical capture path goes through the HU connector (§8.3) or the OBD port if the HU segment is that of the main bus.

### 10.2 Mask semantics [V — verified by RE of libcanrcv, US v14, 2026-12-17]

The mask is a **bit-granular change-notification trigger, not a field selector**. A subscriber is notified — always with the **full 8-byte payload** — when:

- **(a)** the first frame for the ID arrives, or
- **(b)** the per-ID **periodic refresh** fires: unconditional delivery to all subscribers of the ID every 4–65 frames (per-ID limit in the table below; 0x040: 65), or
- **(c)** a **3-frame-debounced change** occurs in a statically tracked bit the subscriber's mask covers (`Canlib_filter_change_judgment` applies the debounce, `canlib_notify_check` builds the fd list).

**Mask 0 = whole frame**: `Canlib_Set_rcv_bit_mask` replaces a zero mask with all-ones.

**Static filter descriptor table** [V, dumped from libcanrcv; bits = payload bit indices; limit = periodic refresh in frames]:

| CAN-ID | tracked bits | debounce | periodic limit |
|---|---|---|---|
| 0x040 | 15, 30 | 3 frames | 65 |
| 0x048 | 15 | 3 | 15 |
| 0x139 | 15 | 3 | 15 |
| 0x325 | 14 | 3 | 20 |
| 0x34a | 16–17 | 3 | 20 |
| 0x3ac | 17–18 | 3 | 4 |
| 0x651 | 38–39, 50 | 3 | 5 |
| all other IDs | none | — | 20 (0x138: 45) |

Superseded [I] reading (kept per repo convention): fixed bits per (ID, app) tuple with **individual bit granularity** within the 8 payload bytes of a classic CAN frame (e.g. 0x138+app2 = bits 16–31 = a 16-bit signal in bytes 2–3; 0x139+app1 = bits 13–14 = a 2-bit enum; 0x3ac = bits 17–18, 30, 32, 44, 52, 53, 56 spread across apps; 0x228 = bits 62–63). Pattern of **signal/slot subscription bitmask within the message**, not byte enable. Apps 4–12 register 0x138/0x139 with an empty mask (whole frame? — resolved above: mask 0 = all bits). Exact confirmation pending the daemon's frame dispatch.

### 10.3 RE of the CAN stack (libcanrcv + CANMID_UART, GR86 v11) [V]

- **`libcanrcv.so` is linked ONLY by the `CANMID_UART` daemon** (verified: no other binary in the GR86 basefs/early references CANLIB). The QNX services (system_setting, MeterCore, ACN…) receive via the daemon's message bus, not via the library.
- **Static table of 21 CAN-IDs in libcanrcv** (0xaae0): `0x40, 0x48, 0x138, 0x139, 0x241, 0x228, 0x321, 0x322, 0x323, 0x325, 0x328, 0x32b, 0x345, 0x34a, 0x390, 0x393, 0x3ac, 0x6fc, 0x39a, 0x651, 0x68d` — **exact cross-validation with the trace map §10**: the HU's RX set is closed, the library only knows those 21.
- **Registration flow**: service → UART message to the daemon → `CANMID_UART` parses `(AppID, num, [(canid, mask)])` and calls `CANLIB_Set_rcv_bit_mask(appid, num, arr16, arr32out)`. The **AppID (0–17) acts as subscriber identifier** ("fd" in the API); **16 subscribers** fit per CAN-ID (error `[TRC]%d,%d fd over`). The daemon logs every entry (`<T>` + AppID + CAN-ID u16 + Mask u64 — exactly what was decoded in §10) and validates against the table of 21.
- **Per-CAN-ID store** (328 B record in libcanrcv): +4 = subscriber count, +8 = array of 16×u32 AppIDs, +72 = array of 16×u64 masks.
- **Logged registration errors**: `data num error! n_data = `, `size error! size = `, `already regist appID`, `CANLIB_Set_rcv_bit_mask error! ret = `.
- **Transport**: `/dev/uart1` via `devctl()`; classes `UARTMessenger`/`SimpleReceiver`/`SimpleSender` (`HCUPF::RMCANMiddle`); transport ACK `ACK[ID:0x%03x, seq_no]`. The receive handler logs raw **9-byte** frames (`, RCV_FRAME[` + raw) with an M/S bit (bit 7 of byte 4) — no RCV_FRAME appeared in the offline trace (log level), but **a live capture at the appropriate level would yield real CAN traffic**.
- **libcanrcv beyond reception**: per-message diagnostics monitor (timers `diagCheckCounterFail`, `diagCheckNonArrivalFail`, `diagCountCheckSum`, `Canlib_rcv_can_decision_failure`, recovery `diagFailRecoveryTimer`), vehicle parameter confirmation (`CANLIB_cb_vehicle_parameter_confirm` via STC), power state (EXFM/power), and fixed-data API (`CANLIB_Set_rcv_data`, `CANLIB_Reset_fixed_data` — default values for TX frames, cf. §10 TX) **(corrected below)**.
- **Correction (2026-12-17, US v14 RE) [V]:** the "fixed-data API" reading above is wrong — `Canlib_Set_rcv_data` is the **frame-ingest/dispatch entry point**: the daemon feeds every UART frame through it, and fan-out runs via `Canlib_filter_change_judgment` + `canlib_notify_check`, which build the fd list the daemon forwards over the bus.
- **Constant 0x507** in every trace registration: unidentified (constant across the 177,233 records). **Correction (2026-12-17, US v14 RE) [V]:** 0x507 is not a record field — it is the **DLT source-line number** of the registration log statement inside CANMID_UART (`mov esi,0x507` immediately before `dlt_user_log_write_int` @0xd6aa; every CANMID DLT record carries that line field, with other line numbers at other log sites). The registration wire format is `[u16 n][n × {u16 canid, u64 mask}]`, n ≤ 64; the AppID comes from the bus message object (vtable+0x58), not from the payload.
- **TX**: 0x6B1/0x6BA/0x6BB with `registerInitialData` (data ≈ zeros). The HU does not listen beyond the 21 IDs in the table.

### 10.4 AppID = connection order to the bus [V] + path to service mapping

The corpus includes the DLT context **`DN_CANMID_LIB`** (appid `CAN2LIBC` = libcanrcv itself inside the daemon), which logs `[CANLIB][End]Canlib_Set_rcv_bit_mask fd=N,num=M,ret=0`:

- **`fd` == AppID** confirmed: the logged values (1, 2, 3, 4, 6, 8, 9, 11, 12, 14…) match the daemon registration AppIDs. The AppID is obtained in the daemon handler from a vtable method (+0x58) on the bus message object → **bus framework client identity** (`service_bus`/`bus_proxy` in `slm-config-animation.xml`), not a message field.
- **Registration order stable across boots**: the sequence `1:7 2:1 3:8 4:0 6:1 8:7 9:4 11:2 12:2 14:1` repeats identically across the 34 LIB files (Aug–Dec), with minor variations: **instances of the same service class swap AppIDs among themselves** (1↔3: `1:8 3:7`; 6↔7↔8: `6:7 7:1`, `6:1 7:7`; sporadic 0:1, 15:1). The AppID is assigned by **connection order** (deterministic by boot order, except for equivalent instances).
- **`num` of the initial registration = each app's set of "hot" IDs** (exact cross-check: fd=1 num=7 = 0x139/0x325/0x345/0x34a/0x651/0x6fc/0x3ac; fd=2 num=1 = 0x138; fd=3 num=8; fd=6 num=1 = 0x390; fd=8 num=7; fd=9 num=4 = 0x40/0x48/0x139/0x3ac; fd=11 num=2 = 0x321+0x323; fd=12 num=2 = 0x228+0x325; fd=14 num=1 = 0x3ac). Repeated registrations (0x3ac ×57k on app 1) = re-registration on page/display state change.
- **Re-registration is not only at boot**: the rounds repeat several times per file (each ignition/wake cycle re-registers).
- Libcanrcv also logs `[CANLIB][OUT]can_id=X,fail=Y,fd_num=Z` (diag state per ID), `[CANLIB]can_id=X, option_ecu_exist=1` (ECU existence per message: observed on 0x32b and 0x651), `[CANLIB][IG][Param]IG [0]->[0]` (ignition state).
- **AppID→service-name mapping: [GAP]** — no DLT context other than CANMID logs its CAN registration (grep `AppID`/`registerReceive`/`canmid` across the whole corpus: 0 hits outside `DN_CANMID_*`). Ways to close it: (a) live capture with controlled activity (launch CarPlay/AA and observe which AppID receives data), (b) RE of the `service_bus` broker (id assignment on connection), (c) timestamp correlation with each service's init logs at boot (HU clock unreliable across boots). **(b) is now done (2026-12-17, US v14 service_bus RE) [V]:** AppID == service_bus client uid == libcanrcv `fd`, assigned broker-side at `svc_bus_register_ex` (devctl 0x80100102 to `/dev/service_bus`) in SLM boot registration order — which explains the cross-boot stability and the same-class swaps (1↔3, 6↔7↔8) as same-service instances racing. A fully static table is not derivable from disk (`bus_proxy` forwards Linux clients), but the broker dumps uid→"user@host/service" via `bus_manager_get_service_status` — **one devctl on a live unit closes the mapping**. The table itself remains **[GAP]** with that closure path.
- **CAN boot** (`slm-config-uart.xml`): `devc-serpci` (PCI 8086:5aee → /dev/ser2 @921600 8N) → `devc-uartmid` (multiplexer) → `/dev/uart1` → `CANMID_UART` → `can-started` → `stc`, `vsi`. The physical CAN↔UART bridge goes through that PCI serial port.
## 11. On-vehicle cross-check — collaborator multi-bus logging [V, 2026-12-16]

A collaborator with multi-bus CAN logging on a second unit measured the real traffic and cross-checked our decoded map:

- **The HU ("Navigation ECU" in Toyota terms, "Cockpit Control" in Subaru's) sits on the Exterior Connection (EC) bus.** Consistent with the wiring glossary of the 2023MY BRZ manual (PubNo G4610BE): `(J)_E/C CAN_H/L` = *Exterior connection CAN*, one of the 7 named buses in the car.
- **RPM travels in CAN-ID `0x040`**: bytes 2–3, little endian, mask `0x3fff`; it circulates on **5 of the 6 active buses**, EC confirmed among them. This **closes the "which CAN-ID carries engine speed" gap** of §10.1: `0x040` is in the HU RX set (subscribed by apps 5, 9, 11–14).
- **`0x6BA` (one of the 3 TX IDs of the map) never appears** in their logs on any bus. The other two TX IDs (`0x6B1`, `0x6BB`) do circulate, content unknown — remains **[GAP]**. Recovered static TX defaults [V, US v14 RE, 2026-12-17], all seeded at daemon startup by `CANConfig::registerInitialData`: `0x6B1` = `00 00 3C 3C 3C 00 00 FE`, `0x6BA` = `00 00 00 00 F0 3F 3F 00`, `0x6BB` = `00 00 00 01 00 00 00 0A`. Conclusion [I]: 0x6BA's absence is **trigger-side** — no client ever triggered a 0x6BA send on that unit (feature/market-gated sender) — not a daemon difference, since the daemon seeds all three identically.
- Of the RX set, **`0x048`, `0x228`, `0x321`, `0x322`, `0x323`, `0x325` were never observed** in their logs on any bus — registered by the HU firmware (static table §10.3) but not circulating on their unit. Notably `0x325` was the first registration in our offline DLT trace, so **registrations are not proof of live traffic**; these six look conditional (feature/market-dependent) or emitted in states their unit never reached.
- The rest of the RX IDs **do circulate on the EC bus**, matching the HU's bus assignment.
- All listed IDs observed with **DLC 8** — consistent with the 64-bit mask model of §10.2 (subscriptions are per-bit within an 8-byte payload).

**Open tension [I]:** the apps subscribing to `0x040` register mask `0x40008000` (§10) = **bits 15 and 31** of the payload, while the measured RPM field is bytes 2–3 mask `0x3fff` = **bits 16–29**. Non-overlapping: either the HU apps consume *other* signals of `0x040` (bits 15/31) than the RPM field, or the mask semantics need re-reading (§10.2 is inference, not verified). A live capture of `RCV_FRAME` payloads (daemon log level) plus the app consuming them would settle it — remains **[GAP]**. **(Resolved offline — see the Correction below.)**

**Correction (2026-12-17, US v14 libcanrcv RE) [V]:** the tension is an artifact of reading the mask as a field selector. The mask is a **notification trigger** (§10.2): for `0x040` the static filter tracks bits 15 and 30 — the two bits *flanking* the 14-bit RPM field (bits 16–29; bit 30 = field bit 14, likely a validity/overflow flag). No overlap with `0x3fff` is required: every 65th `0x040` frame notifies all subscribers unconditionally and the RPM bytes ride in the delivered full payload. The residual question is update **rate**, not correctness: the periodic floor is 65 frames ≈ 650 ms at 100 Hz (plus any bit-15 toggles), to be measured live — remains **[GAP]**.

**`VehicleInformation::Rev` is reverse (bool), not RPM [V, 2026-12-17]:** re-examination of libVehicleInformationServicesvcontainer shows `RevProperty::Setvalue(bool const&)` / `_Rev::Getvalue(bool&)` — the component carries reverse-gear state, consistent with the single value byte in its serialized property. Engine RPM is **not** distributed by this service. It reaches subscribers directly: apps 5, 9, 11–14 subscribe CAN-ID `0x040`, and per the mask-semantics Correction above each receives the full 8-byte frame (first frame, debounced tracked-bit change, or the 65-frame periodic refresh), with the RPM value in bytes 2–3 (mask `0x3fff`, §11). The residual live question is update **rate** (~650 ms periodic floor at 100 Hz), not availability. Shift position goes through the confirmed `ShiftPos` property (consumed by AA/CP).
