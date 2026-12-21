# Vehicle parameters & region mechanism (STC / INDATA)

**Context:** how the head unit learns the car's configuration (destination, grade, ASSY number) and why the region is set by the car, not by the firmware. Backs the cross-market flash analysis (see `../updater/`). Derived from offline RE of the US v14 image; the mechanism is platform-wide.
**Date:** 2026-12-19
**Method:** offline RE of the US v14 image (`TG1CMM160-980`): Linux rootfs + QNX rootfs (`dumpifs` extract) — symbols, strings, disassembly. Reference unit: EU (`TG7CMM130-680`).
**Convention:** `[V]` = verified via symbols/strings/disassembly on the image; `[I]` = inference; `[GAP]` = not confirmed. eCall/SOS diagnostics are out of scope for this repo (tracked separately) — the eCall item here is strictly a flashing-boundary note.

---

## 1. Vehicle parameters source: CAN → `stc` [V]

Vehicle configuration arrives from the car over CAN and is brokered by the `stc` pair (Linux `/usr/bin/stc` + QNX `stc`, `libstc_if.so`):

- **QNX side (source + persistence):** QNX `stc` opens `/dev/uart11` + the CAN library (`DISPLIB_Can_Init`, `Stc_init_uart`, `Stc_para_recv_candata`) and receives frames (`[CAN][Recv] can_id=… data_name=… can_data_val=…`). It keeps a backup list (`G_STC_Backup_data_list`) written to `/data/stH`.
- **Linux side (in-memory broker):** Linux `stc` + `libstc_if.so` expose `nativesc::vehicle_parameter`, the structs `STR_Param_Can` / `STR_Param_Meter` / `STR_Param_Indata` / `STR_Param_CPRMKey`, and the API `STC_Update_VehicleParam` / `STC_Get_CPRM_Key`. Distribution is **in-memory IPC only** — shared memory (`/LEGRES_STCL_shm`), message queue (`/STC_QUE_NAME`), `/tmp/STCL_univ`. **No config file on the Linux side.**
- **Consumers:** `libVehicleParametersvcontainer.so` (`dest_part_no`, `destination_code`, `destination_info`, `car_name`), `MySubaruService`, and the updater (`soft_vup`).

**Consequence [I, strong]:** neither `stc` nor `libVehicleParametersvcontainer` persists a vehicle-config file that an update package could overwrite, and the QNX backup lives under `/data/` (outside the update package). Therefore flashing the HU update package does **not** reset the car's stored configuration/region — the values are re-read from the car over CAN. *Assumption: `/data/` survives the flash; bench/dump confirmation pending.* [GAP]

## 2. Region & grade are set by the car, not the firmware [V]

`MySubaruService` decodes the INDATA fields into region/grade enums:

| Field (from car) | Decoded enum |
|---|---|
| `destination` | `DEST_PART_EUROPE_STC`, `DEST_PART_JAPAN_STC`, `DEST_PART_NORTH_AMERICA_STC`, `DEST_PART_OTHER_STC` |
| `grade` | `GRADE_BASE_STC`, `GRADE_MIDDLE_STC`, `GRADE_HIGH_STC`, `GRADE_NO_STC` |

The full enum (incl. `AUSTRALIA`/`CHINA`) is compiled into `androidauto_ps` + `MySubaruService` — **the US build recognises EU at runtime.** The region is fixed by the car's `destination`: US firmware in an EU car reads `DEST_PART_EUROPE_STC` and behaves EU-aware. The packaged MSOC family (`TG1CMM`=NAM / `TG7CMM`=EUR) selects the *payload*, not the runtime region.

## 3. Updater ASSY gate [V]

`soft_vup` reads the **ASSY Number (8 bytes BCD)** from `TY_PARAM_INDATA_STC` and matches it against the package's `REPRO_MNG.csv`:

- pass: `check assy id ok, set mng info!`
- fail: `MNG.csv file assy id not exist`

The CSV maps each ASSY range to its MSOC family (EU and US ASSY ranges resolve to `TG7CMM` and `TG1CMM` respectively). This is a flash-time compatibility gate, independent of the runtime region logic of §2. Gate detail + cross-flash payload analysis: `../updater/2026-12-17-crossflash-us-eu-preflight.md`.

## 4. eCall/DCM boundary — reassurance only (out of scope) [I]

eCall/SOS diagnostics are tracked **outside** this repo (separate project). The one flashing-relevant boundary fact: the DCM is a **separate hardware unit** — a USB telematics modem with its own firmware (visible HU-side as the `cdc_dcm.ko` module + `/dev/ttyDCM*` device nodes). An HU firmware flash writes the HU partitions only and does **not** reflash or modify the DCM, so a HU flash — including a cross-market flash — leaves the eCall/DCM hardware and its firmware intact; DCM enablement on the HU side follows the car's `destination` (region-aware). No eCall behaviour is changed by the HU package. SOS-button behaviour after a cross-market flash is a bench-confirmation item and is **not** a repo track.

## 5. Open items [GAP]

- Bench/dump confirmation that `/data/` (STC backup) survives an HU flash (backs the §1 [I]).
- SOS-button behaviour post cross-market flash (bench; eCall itself out of scope).