# CAN & vehicle data — living doc

Current state of the CAN/vehicle-data knowledge: what reaches the HU, what an app could consume, and the decoded signal map. Deep dives are the dated notes in this folder (evidence log at the bottom).

**Reference unit:** GR86 2023 · Denso CP1 HU · firmware `TG7CMM130-680` · region EU.

## Verified state [V]

### Decoded map
- **21 RX IDs + 3 TX IDs** decoded and cross-validated against the firmware's static table in `libcanrcv.so` @0xaae0 (identical set) — the map is of **registrations**; signal meanings are mostly unknown except `0x040` = RPM (no DBC in firmware or trace). HU TX IDs: `0x6B1`, `0x6BA`, `0x6BB` — static defaults recovered [V, US v14 RE]; `0x6BA` never observed on any bus (trigger-side, [I]).
- **Field cross-check (collaborator multi-bus logging [V]):** 6 registered IDs (`0x048`, `0x228`, `0x321`, `0x322`, `0x323`, `0x325`) never observed circulating on their unit — **registrations are not proof of live traffic** (conditional/market-gated senders?). All observed IDs DLC 8, consistent with the 64-bit mask model.
- **RPM = CAN-ID `0x040`, bytes 2–3, little endian, mask `0x3fff`** [V — collaborator multi-bus logging]; it circulates on 5 of the 6 active buses, the EC bus (where the HU sits) confirmed among them.
- Registration model: AppID 0–17 = bus client identity (vtable +0x58), max 16 subscribers per CAN-ID, 64-bit per-bit mask within the 8-byte payload, wire format 10 B/entry (`[u16 canid][u64 mask]`). AppID = service_bus connection order (stable across boots; same-class instances swap among themselves, e.g. 1↔3, 6↔7↔8).
- **Mask semantics — RESOLVED (offline RE of US v14 `libcanrcv`, 2026-12-17; PR #55):** the mask is a **bit-granular change-notification trigger, not a field selector**. Delivery always carries the full 8-byte payload — triggered by the first frame, a per-ID periodic refresh (limits 4–65 frames per ID; `0x040`: 65 ≈ 650 ms at 100 Hz) or a 3-frame-debounced change on tracked bits (`0x040`: bits 15 + 30, flanking the RPM field). Mask 0 = whole frame.

### What the HU actually consumes
- `DspInfo_RevRpm` = **configuration** (display min/max), not a live measurement. `VehicleInformation::ShiftPosInfo` = the real gear source (consumed by AA/CP today). `VehicleInformation::Rev` = **reverse (bool)**, not engine RPM.
- Verdict for a vehicle-data app: **gear YES** (verified path, already consumed by AA/CP; MT caveat below). **RPM — available via CAN subscription** (2026-12-17 correction supersedes the 2026-12-16 «NO» verdict): apps 5, 9, 11–14 subscribe `0x040` and receive the full 8-byte frame with the RPM value in bytes 2–3. The residual question is update **rate** (~650 ms periodic floor at 100 Hz — pending live measurement), not availability. `DspInfo_RevRpm` remains configuration only.
- The cluster (MET) **receives** speed + odometer over the HU→cluster UART (`devc_metermid` carries `DigitalSpeed`/`AnalogSpeed`/`OdoVal`); it has `tachorev_val`/`tt_revredzone_sts` fields but no live revolutions traffic in the unit trace — the cluster receives, it does not send revolutions. TPMS reaches the HU only as *mode* (`EN_TpmsCstmMode`), no pressure values on any HU-side path — the EU GR86 shows pressures on the cluster MID.

## Open questions [GAP]
- AppID→service-name mapping (which service consumes which ID) — the broker RE is done [V]: AppID == service_bus client uid == libcanrcv `fd`, assigned broker-side (`svc_bus_register_ex`, devctl 0x80100102 on `/dev/service_bus`) in SLM boot order. Closure path identified: the broker dumps uid→"user@host/service" via `bus_manager_get_service_status` — **one devctl on a live unit closes the mapping**; the table itself is still pending that dump (alternatives: live capture with controlled activity, timestamp correlation with service init logs).
- Signal meanings of the remaining RX IDs — no DBC in firmware or trace; only `0x040` = RPM identified so far.
- TX live content: static defaults recovered [V] (`0x6B1` = `00 00 3C 3C 3C 00 00 FE`, `0x6BA` = `00 00 00 00 F0 3F 3F 00`, `0x6BB` = `00 00 00 01 00 00 00 0A`); what circulates live beyond the defaults is unknown (`0x6B1`/`0x6BB` circulate, `0x6BA` never).
- **MT gear**: no physical gear-position sensor; `ShiftPosInfo` may be AT-only or a derived value — needs a driving session (drive + DLT export, check values change with gear). Related: the analyzed corpus has **no driving data** (zero `speedData=`/`reportGearData` lines) — paths verified in firmware, not in live traffic.
- RPM update **rate**: the ~650 ms periodic floor (65 frames at 100 Hz) is computed, not measured — live `RCV_FRAME` capture at daemon log level settles it (and confirms the mask semantics on real hardware).
- The SWFs in `hmi_contents/` (`VIEW_MODE_VEHICLE_INFO` etc.) use a Denso LZMA variant that resists standard decompression — pending, not blocking.

## How to carry it out
Bench/car session with verbose CAN middleware logging → drive/actuate (or emulate the 21 RX IDs with an ESP32 CAN node on the bench) → correlate payload bytes with actions → deliverable: signal table + AppID→service map (the map half needs only the `bus_manager_get_service_status` devctl dump). Physical CAN capture at the HU connector answers whether the gateway forwards powertrain CAN to the HU segment.

## Evidence log
- 2026-12-16 [vehicle-data app feasibility](2026-12-16-vehicle-data-app-feasibility.md) — includes §10 CAN deep RE and the 2026-12-17 US v14 corrections (§10.2–§10.4, §11).
- Roadmap §A tracks the open items: [2026-12-17-roadmap.md](../2026-12-17-roadmap.md).
