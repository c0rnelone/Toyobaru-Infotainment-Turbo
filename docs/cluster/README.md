# Cluster (MET) — living doc

Current state of the meter/cluster channel: the MET `data_id` vocabulary, dispatch mechanics, the HU→cluster receive chain and the nav-guidance pipeline. The rendering side (MIDDraw, gauges, wallpapers, texture bank) lives in [`docs/personalization/README.md`](../personalization/README.md). Deep dives are the dated notes in this folder (evidence log at the bottom).

## Verified state [V]

### MET dispatch (MeterCore RE, GR86 v14 corpus)
- Dispatch table @ `0x327760` in `MeterCore_g86.bin` (ELF x86-64 QNX, 189,736 B): 16 B entries `{ int data_id; pad; void* handler }`, **110 entries (ids 5–117)**, terminated by a sentinel (`data_id == 0x7a`).
- Plus **4 ids handled outside the table** (1–4: `SEND_CSTM_UNIT`, `SEND_XMODE_SW`, `SEND_ISS_SW`, `SEND_VDC_SW`) → 114 ids in total. The GAP «map the data_id 0–15 vocabulary» is **closed** — the real vocabulary is far larger than assumed.
- Receive chain: `/dev/MeterCom` → read loop → dispatch by `data_id` → handler → `pdmctrl` single-slot store (mutex; `_DAT_00327ea0` = expected id; error `pdmdata_id=%d is not found!` on mismatch) → MIDDraw render.
- The name lookup (`FUN_00111096`, if/else chain → `SEND_*` strings) is **logging-only**; the dispatch table is the real router.
- Ids 5–10 are the engine-app messages already known from the personalization RE (`SET_MET_LAYOUT_STATE` = id 8, `ECO_GAUGE_AREA` = id 5, …) — exact indices now mapped. Full 114-row table in the dated note.
- Cross-checks against the real DLT trace: `SEND_SPEED_LIMIT` = id 12 (×131 hits) ✓, `SEND_MET_LAYOUT_STATE` ✓, `SEND_ECO_GAUGE_AREA_DISP_INFO` ✓.

### Implication for custom cluster content
- Any new cluster element rides one of these ids with its struct (the «feed structures» route) — or MIDDraw patching (full control, heavy). The route decision itself stays open (personalization living doc).

### Nav guidance → cluster (AA/CP/stock) + custom-app surface [V 2026-12-18]
- **The stock pipeline is alive on the EU unit**: the cluster shows turn-by-turn arrows/guidance while Android Auto navigation runs (owner observation). Chains: `androidauto_ps`/`carplay_ps` → service bus (`nativesc::androidautoservice`/`carplayservice`: `NavigationState` + `_NextTurnInformation_t`) → `MeterService` (QNX; `/tmp/naviImage%d.png`, `SocketTask ImagePathData → MeterCore`) → PPS `aa_navi_guide_*`/`cp_navi_guide_*` + MET ids 19/20/22 → `MIDDraw` TBT/IND scenes. CarPlay carries its own TBT flag (`g_cp_tbt_meter_disp_on`, «TBT Meter Disp ON»).
### Complete drawing surfaces — field vocabulary + per-content paths [V 2026-12-18]
- The cluster vocabulary (MIDDraw field table ~200 names → 256 B state buffers; `MeterCore` encode table 598 fields) covers: nav/map (31), oil/water temp (`tempseg_val`, `tt_oiltemp/oillv/oilprss/ice_sts`), **per-wheel TPMS** (`tpms_fl/fr/rl/rr_va` + unit/colors), audio metadata per source (40: `tracktitle*`/`artistname*` AA/CP/StarLink/iPod/BT/USB/CD/radio/SXM/CarLife/WeLink), telltales (49 `tt_*`), EyeSight (95 `eye_*`), odo/trip/fuel/speed-limit, config/support flags (mirror `STR_Param_Meter` trim), screen/mode (`map_mode`, `simple_mode`, `screen_status`…).
- Writer chain: Linux services → bus → `MeterService` (QNX hub) → **`MeterCore`** (universal PPS encoder + 107 `SEND_*` MeterCom messages + `SOCKET_SEND_NAVI_IMAGE_UPDATE`) → `MIDDraw`. Door-app surfaces per content class (layout MAP, orientation, TPMS unit/mode/colors, oil/water temp config, units, vehicle reads, AA media metadata) tabulated in [cluster drawing surfaces](2026-12-18-cluster-drawing-surfaces.md).
- Stock HMI catalogs contain metersvc properties and operations [V]. Access and effects from a custom view remain unverified. See the [navigation study](2026-12-18-nav-guidance-to-cluster.md).

### Scene control via PPS — what works and what does not [V 2026-12-23, corrected 2026-12-24]
- PPS (`/pps/pps_meter`) drives directly the **screen power** (`powermode_type`) and the **data fields inside the active scene** (audio metadata, speed, temps, TPMS — MIDDraw paints ~200 fields); strings use `::`, not `:s:`. **`MeterCore` is the sole writer of `/pps/pps_meter`, and its 517-field table includes the whole scene/mode block — `base_type` (the scene selector) included, not just `powermode_type`.** Injecting `base_type` still did not reliably switch the scene on the VM bench; the mediating step is the MeterService→MeterCore service-bus hand-off that sets the value MeterCore holds for `base_type`, not a missing PPS path. `MeterService` itself has no `libpps` dependency and cannot write PPS directly; there is no `viewmanager` binary in the firmware. The `map_mode`/`simple_mode` writer is confirmed **absent from the entire carved corpus** (narrowed from [GAP] candidate-list to a negative result). Verified AUDIO-scene recipe, the corrected writer chain and the PPS-surface-name fix (`/pps/pps_meter`, not `/pps/ppsH`): [cluster scene control](2026-12-23-cluster-scene-control.md) and [MeterCore PPS writer + handler ids](2026-12-24-metercore-pps-writer-and-handler-ids.md).

### MeterCore PPS writer and handler-id identification [V 2026-12-24]
- 8 of the 10 "anonymous" MET handler ids (41–45, 76, 99, 100) are **named** in MeterCore's
  receive-log chain once matched against `REPLY_*`/`SOCKET_*`/`SEND_CONNECTION_SERVICE_INFO`/
  `SEND_LAYER_CONFIGURATION` prefixes, not just `SEND_*`. Only ids **115/116** remain genuinely
  anonymous (no name anywhere in MeterCore; semantic identity still [GAP]). Full table + nav-struct
  layout confirmation: [MeterCore PPS writer + handler ids](2026-12-24-metercore-pps-writer-and-handler-ids.md).

## Open questions [GAP]
- Semantic identity of MET ids 115/116 (uint32 state words with no log name) — needs the MeterCom sender side or a DLT trace.
- Handler stack reservations are compiler observations. Wire lengths require independent evidence.
- Cross-market MET link (US HU ↔ EU cluster) — part of the post-install checklist in `docs/updater/README.md`.
- `map_mode`/`simple_mode` writer — confirmed absent from the static corpus; needs a dynamic PPS trace (bench/emulator) to find the writer pid, or sender-side grep of the service bus.
- Nav-pipeline struct layouts (`TBT_INTERRUPT_DISP_INFO_FUNC`, `MET_MAP_DISP_STATE_INFO`, `_NextTurnInformation_t`) are now confirmed via mangled C++ symbols; byte-offset re-derivation of the QNX `encode_*_t`/`decode_*_t` bus payloads and `SocketTask ImagePathData` semantics remain [GAP] — see the nav-guidance note §4 and the 2026-12-24 note §3.

## Evidence log
- 2026-12-18 [Cluster MET channel: complete data_id vocabulary (110 dispatch entries)](2026-12-18-met-data-id-vocabulary.md) — Ghidra headless 11.3.2 RE of `MeterCore_g86.bin` (PR #66, merged).
- 2026-12-18 [Nav guidance to cluster (MID) — stock pipeline and exploitation routes](2026-12-18-nav-guidance-to-cluster.md) — strings/symbols from the AA/CP services, `MeterService` and the metersvc ANE catalog; owner observation: guidance arrows alive on the EU unit.
- 2026-12-18 [Cluster drawing surfaces — complete field vocabulary and per-content paths](2026-12-18-cluster-drawing-surfaces.md) — RE round 3: MIDDraw/MeterCore tables, ANE AS3 export (5,075 classes), exfm bridge; covers map/full-map, oil & water temp, TPMS, song metadata + door-app surface table.
- 2026-12-23 [Cluster scene control — PPS reach + AUDIO scene recipe](2026-12-23-cluster-scene-control.md) — VM bench session: PPS drives `powermode_type` + in-scene data fields (strings via `::`); scene/mode selection is service-layer mediated (raw `base_type` injection does not switch); AUDIO-scene recipe verified (`base_type:8`, `audiosource` 16419/16420/16405).
- 2026-12-24 [MeterCore PPS writer, scene/mode block and the remaining anonymous handler ids](2026-12-24-metercore-pps-writer-and-handler-ids.md) — corrects the "MeterCore only touches powermode_type" / "MeterService or viewmanager writes map_mode" premises; identifies 8 of the 10 anonymous MET handler ids; confirms the PPS surface is `/pps/pps_meter` (not `/pps/ppsH`).