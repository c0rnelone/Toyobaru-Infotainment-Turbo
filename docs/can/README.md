# CAN & vehicle data — living doc

Current state of the CAN/vehicle-data knowledge: what reaches the HU, what an app could consume, and the decoded signal map. Deep dives are the dated notes in this folder (evidence log at the bottom).

**Reference unit:** GR86 2023 · Denso CP1 HU · firmware `TG7CMM130-680` · region EU.

## Verified state [V]

### Decoded map
- **21 RX IDs + 3 TX IDs** decoded and cross-validated against the firmware's static table in `libcanrcv.so` @0xaae0 (identical set). HU TX IDs: `0x6B1`, `0x6BA`, `0x6BB` (0x6BA never observed on any bus).
- **RPM = CAN-ID `0x040`, bytes 2–3, little endian, mask `0x3fff`** [V — collaborator multi-bus logging]; it circulates on the EC bus where the HU lives.
- Registration model: AppID 0–17 = bus client identity (vtable +0x58), max 16 subscribers per CAN-ID, 64-bit per-bit mask within the 8-byte payload, wire format 10 B/entry. AppID = connection order to the service bus, stable per boot.
- **Mask semantics — RESOLVED (2026-12-18, offline RE, PR #55):** the mask is a **bit-granular change-notification trigger, not a field selector**. Delivery always carries the full 8-byte payload (+ per-ID periodic refresh: `0x040` every 15/30 frames, 65-frame limit, 3-frame debounce), so subscribers receive the RPM bytes regardless of their mask. A live DLT capture (`RCV_FRAME` raw 9-byte frames) remains wanted as hardware confirmation.

### What the HU actually consumes
- `DspInfo_RevRpm` = **configuration** (display min/max), not a live measurement. `VehicleInformation::ShiftPosInfo` = the real gear source (consumed by AA/CP today). `VehicleInformation::Rev` = **reverse (bool)**, not engine RPM.
- Verdict for a vehicle-data app: **gear YES** (verified path, already consumed); **RPM NO** — there is no real-time RPM source in the HU via a verified path; a deeper CAN subscription (0x040) or OBD hardware would be needed.
- The cluster (MET) receives speed/gear/odometer via the HU→cluster UART; TPMS reaches the HU only as *mode*, no pressure values on any HU-side path.

## Open questions [GAP]
- AppID→service-name mapping (which service consumes which ID) — needs a live DLT capture with controlled activity.
- TX IDs `0x6B1`/`0x6BB` content unknown.
- Hardware confirmation of the mask semantics (live capture at daemon log level).

## How to carry it out
Bench/car session with verbose CAN middleware logging → drive/actuate (or emulate the 21 RX IDs with an ESP32 CAN node on the bench) → correlate payload bytes with actions → deliverable: signal table + AppID→service map.

## Evidence log
- 2026-12-16 [vehicle-data app feasibility](2026-12-16-vehicle-data-app-feasibility.md) — includes §10 CAN deep RE and the 2026-12-17 US v14 corrections (§10.2–§10.4, §11).
- Roadmap §A tracks the open items: [2026-12-17-roadmap.md](../2026-12-17-roadmap.md).
