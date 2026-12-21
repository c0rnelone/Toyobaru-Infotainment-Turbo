# External gen2 CAN decode sources — cross-reference with the HU registration map

**Context:** research request (2026-12-18): is the GR86 CAN bus already decoded out there in the community? If so, fold what exists into the CAN section. This note cross-references the external decodes against our own 21 RX + 3 TX registration map (from `libcanrcv.so` RE + collaborator multi-bus logging).
**Date:** 2026-12-18
**Sources:** three public community sources (S1–S3 below), accessed 2026-12-18. Desk research only — no capture, nothing flashed.
**Convention:** this note adds **[E]** = external community decode, from single-sample vehicles, **not verified on our unit or bus**. [V]/[I]/[GAP] keep their usual meaning (our evidence). Where an [E] item matches one of our [V] findings, that is called out as corroboration.

---

## 1. Sources

- **S1 — `timurrrr/ft86`, `can_bus/gen2.md`** (public GitHub page, 2022 model year GR86/BRZ).
  https://github.com/timurrrr/ft86/blob/main/can_bus/gen2.md
  Per-ID decode tables with RaceChrono equations, update frequencies, example frames, a 10-second idle histogram with per-ID message counts and port-availability notes, and physical tap-point documentation. Credits Ken Houseal for early legwork.
- **S2 — `timurrrr/RaceChronoDiyBleDevice`, `can_db/ft86_gen2.md`** (same author, curated subset).
  https://github.com/timurrrr/RaceChronoDiyBleDevice/blob/master/can_db/ft86_gen2.md
  Recommended + advanced channel list for RaceChrono (accelerator, brake, temps, RPM, speed, steering; clutch, G-forces, yaw). Same data as S1. The repo itself is an ESP32 + MCP2515 BLE CAN adapter — a working precedent for our bench CAN-node idea.
- **S3 — gr86.org thread "GR86 RAW CAN BUS DATA" (#16755, OP ar.86)** + the OP's public Google Sheet.
  https://www.gr86.org/threads/gr86-raw-can-bus-data.16755
  Sheet (public share link, last edited 2026-08-29): byte-level raw observations for 54 CAN IDs from a **GCC-spec 2025 GR86 MT** (DauntlessOBD + hachi ASC CAN adapter + SavvyCAN). Thread posts add decodes and topology notes (see §3, §5).
- **Existence only:** a commercial CAN database for GR86 (ZN8) 2022+ (Racelogic VBox ecosystem) surfaced in the same search. Commercial product; not used for any decode here; no URL verified at writing time.

**Sample caveat:** S1 = one 2022-MY car; S3 = one 2025 GCC-spec MT car. The S3 thread itself documents model-year/market equation differences (e.g. fuel-level and outside-temp formulas, throttle-map nonlinearity between '24 US and '25 GCC). Every [E] item below is a decode **candidate** to test on our unit, not a confirmed map.

## 2. Bus topology and tap points [E]

- **Four access points:** OBD-II connector (gen2 cars: OBD-II requests only, no high-speed CAN), the **DCM connector** (behind the glovebox near the cabin filter + 12 V socket; present on GR86 and EU BRZ, **not** on US BRZ), the **ASC port** ("fake engine noise" female connector in the dash right of the glovebox; recommended only for US BRZ — some IDs missing), and the US GR86 "secret" CAN connector behind the glovebox.
- **E/C CAN** carries the DCM and the "secret" connector, and per the S3 thread gets more broadcasts than Body CAN (notably individual wheel speeds); it "can't directly talk to anything other than the DCM and the cockpit control module (headunit / infotainment)". This matches our [V] finding that the HU sits on the EC bus.
- **B_CAN (ASC side)** is body CAN and does not relay. S1 marks per-ID availability: not on ASC — `0x13A`, `0x513`, `0x515`, `0x658`, `0x6BB`, `0x6FB`, `0x6FC`; not on the DCM port — `0x143`, `0x2D2`, `0x33B`, `0x3A7`, `0x3D9`, `0x506`, `0x509`, `0x50B`, `0x517`, `0x6DF`.
- **DIY hardware (S1):** the two middle pins of a Toyota radio harness (Amazon B0002BEQJ8) reach the DCM CAN — green = CAN H, white = CAN L; off-the-shelf adapters from Hachi Electronics (variant 49925762810145) and ansixauto; for the ASC port, TE Connectivity 1376106-1 connector + 1376109-1 pins — blue = CAN H, white = CAN L.

## 3. Cross-reference: our registration map vs external decodes

Columns: ID · our side (RX/TX) · external meaning [E] · source · note.

| ID | Side | External meaning [E] | Src | Note |
|---|---|---|---|---|
| `0x040` | RX | Engine RPM = bits 16–29 (bytes 2–3 LE, 14-bit); neutral flag (MT **and** AT); accelerator position ×3 fields (/2.55); one ??? byte | S1+S3 | **Corroborates our [V]** (bytes 2–3, mask `0x3fff`) — three independent sources agree. S1: 100 Hz → validates the ~650 ms periodic-interval math |
| `0x048` | RX | AT-only transmission data: P/R/N/D engagement + gear in M/S modes | S1 | Explains "never observed" if the logging unit is MT [I] |
| `0x138` | RX | Steering angle (bytes 2–3 LE × −0.1, + = left); yaw rate (bytes 4–5 × −0.2725; gen1 used 0.286478897); **bytes 6–7 = front brake pressures FL/FR (× 80 kPa, PCB/ACC brake input captured)** | S1+S3 | Brake-pressure bytes from S3 thread/sheet |
| `0x139` | RX | Speed (bits 16–28 × 0.015694 m/s); brake-light switch (E & 0x4); brake pressure (F × 128, gen1 coefficient "might need verification") / brake position min(F/0.7, 100); PCB/ACC brake input **ignored** here | S1+S3 | Speed path is the likely source of the cluster's `DigitalSpeed` [I] |
| `0x241` | RX | Clutch position ((F & 0x80)/1.28); **gear = bits 35–37 (0 = N, 1–6)**; S3 adds cruise-control set speed (km/h; ≤ 0xB4 ACC, ≤ 0xC8 conventional CC); S3 caveat: "sometimes 8th bit set for unknown reason" | S1+S3 | **MT gear data exists on the bus** → `ShiftPosInfo` derivation plausible [I] |
| `0x228` | RX | Reverse gear (C & 0x01, MT and AT) + rear-cross-traffic bits (7th = right side, 8th = left side while reversing) | S1+S3 | **Corroborates our [V]** `VehicleInformation::Rev` = reverse bool. But S1's idle histogram shows it circulating ~16.7 Hz parked — conflicts with the collaborator's "never observed" (see §5) |
| `0x321` | RX | ACC following-distance level (0x10–0x40 = 1–4, 0x00 off/conventional) + conventional-CC switch + CC set speed (km/h) | S3 | S3 thread: "321, 322, 323, 325 only on EyeSight cars" → explains "never observed" without ES [I] |
| `0x322` | RX | Obstacle detected (2nd bit); lane-departure warnings (right: bits 1+2+4; left: bits 3+4) | S3 | EyeSight content, consistent with the thread claim |
| `0x323` | RX | Sheet row without confirmed decode; a drive-mode ladder (Eco/Comfort/Standard/Dynamic) appears near it in the sheet export — attribution uncertain | S3 | EyeSight-gated per thread |
| `0x325` | RX | Sheet row, no decode text | S3 | EyeSight-gated per thread |
| `0x328` | RX | Track mode (byte 4, 7th bit); VSC off (byte 5, 1st bit); TRC off (byte 6, 8th bit) | S3 | Circulated on the collaborator's unit [V] — not ES-gated |
| `0x32b` | RX | Vehicle-moving bit (set even when the speedometer reads 0) | S3 | Circulated [V] |
| `0x345` | RX | Engine-oil temp (D − 40 °C); coolant temp (E − 40 °C); S3 adds manifold absolute pressure + vacuum/boost (gauge) | S1+S3 | — |
| `0x34a` | RX | — | — | **Absent from every external source** — [GAP] stands |
| `0x390` | RX | Outside-air temp (E/2 − 40 °C); S3 adds a market-code byte (0x17 USA, 0x1F Canada, 0x37 GCC, 0x4F Australia) | S1+S3 | Market code is interesting next to our region findings [I] |
| `0x393` | RX | Fuel level % = 100 − (bits 32–41 / 10.23); noisy, worse when refuelling (S3 takes the equation straight from S1) | S1+S3 | — |
| `0x3ac` | RX | Ignition mode (0x80 off / 0xA0 accessory / 0xE0 ignition-on or engine-running) + reverse lights (5th bit), handbrake (6th), brake lights (7th) | S3 | — |
| `0x39a` | RX | Histogram only (5 Hz); sheet row without decode | S1+S3 | [GAP] partial |
| `0x651` | RX | Histogram only (~0.8 Hz); sheet row without decode | S1 | [GAP] stands |
| `0x68d` | RX | **Odometer** (km × 10, 3rd byte = LSB; confirmed not Trip A/B by the sheet author) | S3 | In our RX table → HU receives odometer on CAN and forwards `OdoVal` to the cluster [I] — closes the loop with the cluster section. (S3 also decodes `0x3A2` as odometer; `0x3A2` is **not** in our RX table) |
| `0x6fc` | RX | Histogram only (10 Hz; not available on ASC) | S1 | [GAP] stands |
| `0x6b1` | **TX** | **Clock**: 3rd byte = current hour (value shifted by 1, range 0x00–0x2E = 0–23), 4th = minute (0x00–0x3B), 5th = seconds (truncated in the sheet export); 8th byte carries year/century info | S3 | Circulates ~0.8 Hz in S1's histogram ✓. Our recovered static default (`00 00 3C 3C 3C 00 00 FE`) has 0x3C in the hour position — outside the hour range → the default is a placeholder, live content differs [I] |
| `0x6bb` | **TX** | — | S1 | Circulates ~0.8 Hz, not available on ASC ✓ (collaborator [V]) |
| `0x6ba` | **TX** | — | — | Absent from every external source — matches the collaborator's "never observed" [V] |

**Coverage:** 15 of our 21 RX IDs appear in S1's idle histogram (`0x040`, `0x138`, `0x139`, `0x228`, `0x241`, `0x328`, `0x32B`, `0x345`, `0x390`, `0x393`, `0x39A`, `0x3AC`, `0x651`, `0x68D`, `0x6FC`) and 2 of our 3 TX IDs (`0x6B1`, `0x6BB`). External decode text exists for 15 RX IDs (§3 table); `0x34a`, `0x6fc`, `0x651` (+ partially `0x39a`, `0x323`, `0x325`) have no usable external decode.

## 4. Convergence with our [V] findings

- **RPM field position:** our [V] (bytes 2–3 LE, mask `0x3fff` = bits 16–29) matches S1 (`bitsToUIntLe(raw, 16, 14)`) and S3 ("first 6 bits of 4th byte + all 8 bits of 3rd byte") exactly — three independent sources.
- **RPM rate:** S1 measures `0x040` at 100 Hz → our 65-frame refresh limit ≈ 650 ms periodic interval computation is built on the right rate.
- **Reverse:** `0x228` C & 0x01 (MT+AT) matches our [V] `VehicleInformation::Rev` bool.
- **TX traffic:** `0x6B1`/`0x6BB` circulate in S1's idle capture; `0x6BA` appears nowhere — both match the collaborator's [V].
- **HU bus segment:** S3 thread places the head unit ("cockpit control module") on E/C CAN — matches the collaborator's [V] multi-bus logging.

## 5. External explanations for "registered but never observed" [I]

The collaborator's [V] field check found 6 registered IDs that never circulated. The external sources offer candidate explanations — none verified on our unit:

- `0x048` — **AT-only sender** (S1). A MT unit never broadcasts it.
- `0x321`, `0x322`, `0x323`, `0x325` — **EyeSight-gated** (S3 thread: "only on EyeSight cars"; the S3 decodes show ACC/ES content). No EyeSight (or ES dormant) → no traffic. Consistency check: `0x328`/`0x32B` (VSC/TRC/track, vehicle-moving) are *not* ES-gated and did circulate on the collaborator's unit [V].
- `0x228` — **unresolved conflict**: S1's idle histogram shows it circulating ~16.7 Hz while parked, yet the collaborator never observed it. Candidate hypotheses: model-year/market difference (S1 = 2022 MY; collaborator's unit = 2023 EU) or RCTA-equipment difference (`0x228` carries rear-cross-traffic bits). Needs our own capture to settle.

## 6. Sharpened open questions

- **TPMS:** `0x6E2` carries per-tire pressures on the vehicle bus (1 Hz; market-dependent encoding — EU cars use bar: value × 10 → kPa; US psi; CN kPa/2; plus TPMS-light and low-pressure bits; bytes read 0xFE until first display). It is **not** in our RX table, so the HU cannot receive it through `libcanrcv` (our [V]: TPMS reaches the HU only as mode). The EU cluster nonetheless shows pressures [V] → the cluster's source is **not** the HU's CAN path. Candidates: DCM-direct, a cluster-side tap, or an HU runtime subscription outside the static table. Unresolved — the external data at least confirms the values exist on the bus.
- **MT gear:** bus-side gear data exists for MT (`0x241` gear bits 35–37 + clutch, `0x040` neutral, `0x228` reverse — all MT-capable [E]) → `ShiftPosInfo` being derived from bus data is plausible; the HU-side confirmation still needs the driving session ([GAP] unchanged).
- **TX `0x6B1` live content:** an external clock decode exists [E]; comparing live frames against the unit's clock would confirm it on our unit.
- **`0x34a` / `0x6fc` / `0x651` / `0x39a`:** no external decode — our own capture is the only path.

## 7. What this changes for the section

Folded into the living doc (`README.md`): external-decode coverage of the RX map, the never-observed explanations, the MT-gear bus-side context, the `0x6B1` clock candidate, the sharpened TPMS question, and the bench tap-point hardware (DCM connector behind the glovebox on GR86; radio-harness DIY pins; Hachi/ansixauto adapters; ESP32+MCP2515 precedent from S2).

**Nothing in this note is [V] on our unit.** All [E] items are test candidates for the planned bench/driving session (see "How to carry it out" in the living doc).