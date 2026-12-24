# MeterCore PPS writer, scene/mode block and the remaining anonymous handler ids

2026-12-24 · static RE of `MeterCore` (189,736 B, QNX x86-64 ELF), `MeterService` (5,554,528 B),
`MIDDraw` (48,297,720 B) and the svcontainer libs, carved from `early.ifs`/`basefs.ifs`. Marks:
**[V]** verified · **[I]** inferred · **[GAP]** open. Corrects three premises carried by the
existing cluster docs — see "Corrections" below — and closes 8 of the 10 "anonymous" MET handler
ids tracked in [met-data-id-vocabulary](2026-12-18-met-data-id-vocabulary.md).

**Address convention:** zword reports raw ELF vaddr. The prior Ghidra-based docs in this folder use
a `0x100000` load bias (`Ghidra = vaddr + 0x100000`). Both are given below where they cross-reference
each other.

## Corrections to prior premises in this folder [V]

1. **`MeterCore` does not "only touch `powermode_type`".** MeterCore's PPS field table (517
   entries, §2) writes the whole scene/mode block: `base_type` (entry 319), `powermode_type`
   (320), `screen_status` (321), `transparency_type` (322), `interrupt_id` (318) — `base_type` is
   the scene selector, and MeterCore is the component that writes it.
2. **`MeterService` is not a candidate PPS writer.** It has **no** `libpps` NEEDED entry and zero
   `pps_encoder_*`/`pps_open` strings → it cannot write PPS directly. It is the service-bus hub
   that *feeds* MeterCore (the "service message" path), not a PPS client.
3. **No `viewmanager` binary exists** anywhere in the carved `basefs`/`early` IFS corpus. Any prior
   reference to a `viewmanager`/LayoutControl PPS writer is not supported by the binaries and should
   be read as superseded by §3 below.
4. **8 of the 10 "anonymous" MET ids are named**, just not with a `SEND_*` prefix (§1) — only ids
   **115/116** genuinely have no name anywhere in MeterCore.

The [cluster README](README.md) and [cluster scene control](2026-12-23-cluster-scene-control.md)
notes have been updated to match; this note is the evidence for that update.

## 1. The 10 "anonymous" MET handlers — identified [V]

**Dispatch table** (MeterCore): vaddr `0x227760` (Ghidra `0x327760`), 16-B entries
`{int data_id; int pad; void* handler}`, 110 entries ids 5–117, sentinel `data_id==0x7a` — matches
[met-data-id-vocabulary](2026-12-18-met-data-id-vocabulary.md) exactly. **Receive-log/name chain**:
a name-lookup function at vaddr `0x11096` (Ghidra `0x111096`) is an if/else `data_id → name` chain
that logs `MSG:recv %s` then calls the table handler. Parsing that chain names every id — the
previous pass only matched `SEND_*`-prefixed names, so the `REPLY_*`/`SOCKET_*` ids looked
anonymous.

| id | handler vaddr (Ghidra) | name in log chain | what the handler does [V decompile] |
|----|------------------------|-------------------|--------------------------------------|
| 41 | `0x10f980` | `REPLY_ROUTE_GUIDANCE_STATE` | reads route-guidance state words, stores state, jump-table dispatch. Ingests nav route-guidance-state reply. |
| 42 | `0x10fa53` | `REPLY_GET_CURRENT_ROAD_INFO` | copies a 0x10 (16 B) payload, parses current-road-info struct. |
| 43 | `0x10fae9` | `REPLY_GET_NEXT_GUIDANCE_INFO` | copies 0x22 (34 B) payload, stores stock-nav next-guidance (InfoNo etc.). |
| 44 | `0x110662` | `REPLY_GET_AA_NEXT_GUIDANCE_INFO` | copies 0x22 B, AndroidAuto next-turn info (InfoNo, icon flag, road-name string). |
| 45 | `0x110815` | `REPLY_GET_CP_NEXT_GUIDANCE_INFO` | copies 0x22 B, CarPlay next-turn info. |
| 76 | `0x10fcff` | `SOCKET_SEND_NAVI_IMAGE_UPDATE` | tail-calls a helper that stores the navi-image path/flag and clears a bit in a status word. Triggers the navi-image reload toward MIDDraw. |
| 99 | `0x110297` | `SEND_CONNECTION_SERVICE_INFO` | reads a uint32 from payload, stores it to a MeterCore global. |
| 100 | `0x110af6` | `SEND_LAYER_CONFIGURATION` | **stub** — no processing in MeterCore. |
| 115 | `0x10fff1` | *(unnamed → `Unknown-SBUS-CMD`)* | reads a uint32 from payload, stores to a dedicated global. |
| 116 | `0x110013` | *(unnamed → `Unknown-SBUS-CMD`)* | reads a uint32 from payload, stores to a dedicated (adjacent) global. |

**Notes [V]:**
- Ids 41–45 are `REPLY_*` — **responses** to MeterCore's own nav queries (current-road-info,
  next-guidance info, AA/CP next-guidance). They are the ingest half of the nav pipeline, which is
  why a `SEND_*`-only name search missed them.
- Ids 99/115/116 are structurally identical uint32-state stores to adjacent globals. 99 is named
  `CONNECTION_SERVICE_INFO`; 115/116 have no log name at all.

**Remaining [GAP]:** the *semantic* identity of ids 115/116 — what the two uint32 state words they
write mean. They are not named anywhere in MeterCore; attributing them needs the sender side of the
MeterCom/service-bus traffic (whoever emits ids 115/116) or a DLT trace.

## 2. PPS writers and the `map_mode`/`simple_mode` question [V + narrowed GAP]

### 2.1 Who writes PPS [V]

Corpus-wide sweep of the carved binaries:
- **`MeterCore` is the sole static writer to `/pps/pps_meter`.** It opens `/pps/pps_meter` and
  links `libpps.so.1` + `libpps_object.so` with 8 `pps_encoder_*` imports. A write loop iterates a
  **517-entry** field table (40-B records `{name_ptr, type, src/getter, ...}`), calling
  `pps_encoder_add_int` per changed field.
- **`MIDDraw` is reader-only**: 8 `pps_decoder_*` imports, **0** `pps_encoder_*`. It opens
  `/pps/pps_meter` **built at runtime** by string concatenation (`"/pps/pps"` + `"_met"` + `"er"`),
  not a static string. The earlier "/pps/ppsH" label for this surface was a `strings`-tool
  artifact spanning an immediate operand plus the next opcode byte — **MIDDraw does not open a
  separate `/pps/ppsH` surface**; it is `/pps/pps_meter`, same as MeterCore writes.
- Other `/pps/*` surfaces are unrelated to the meter channel (button, vcapture, pdmd, iconcheck,
  router).
- **`MeterService` does not write PPS** (no libpps, no `pps_encoder`/`pps_open`). It feeds
  MeterCore over the service bus.

### 2.2 MeterCore's 517-field PPS table includes the scene/mode block [V]

Representative scene/screen entries from the parsed table: `interrupt_id` (318), **`base_type`**
(319), **`powermode_type`** (320), `screen_status` (321), `transparency_type` (322),
`transition_disp` (323). A gate function guarding `base_type` treats the value **7** as special —
matching the scene enum documented in [cluster scene control](2026-12-23-cluster-scene-control.md)
(6=BASIC / 7=TBT1 / 8=AUDIO).

**So scene selection (`base_type`) IS written by MeterCore**, driven by the value MeterCore holds
in its own state, set from the MeterService service-message path. Chain: MeterService (bus) →
MeterCore → `base_type` PPS field → MIDDraw.

### 2.3 `map_mode` / `simple_mode` writer — not in the carved corpus [V negative + narrowed GAP]

Definitive sweeps across the full corpus:
- The literals `map_mode`/`simple_mode` appear in **exactly one** carved binary: `MIDDraw`, where
  they are **PPS field registrations** (name → `.bss` state buffers, coupled through a shared mode
  block). MIDDraw is the **consumer**, not the writer.
- **MeterCore's 517-field table does not contain `map_mode` or `simple_mode`** (full name dump
  checked; zero matches for "map"/"simple"). The sole `/pps/pps_meter` writer never emits them.
- **MeterService** cannot write PPS (no libpps). **No `viewmanager` binary exists** in the IFS
  corpus — this candidate from the drawing-surfaces note does not hold up against the binary
  evidence.
- Linux side: the only `map_mode` hit anywhere in the Linux rootfs is `keymap_mode` (SDL/keymap
  strings) and the kernel PTP PPS subsystem — both unrelated to the meter channel. No Linux
  meter-PPS writer was found.

**Conclusion [V negative]:** the writer of `map_mode`/`simple_mode` is **not present in the carved
basefs/early QNX corpus**, and MeterCore (the only static `/pps/pps_meter` writer) does not emit
them.

**Leading hypotheses [I]:**
1. **Runtime-constructed field name** in an un-carved agent (the names may be assembled from
   fragments, so a literal-string search over static binaries misses the writer).
2. **Vestigial / currently-undriven fields.** Bench evidence from a prior emulator session is
   consistent with this: setting `map_mode`/`simple_mode` via PPS produced no frame change, and
   apparent "hits" at TBT1-scene offsets turned out to be unrelated scene-struct offsets, not PPS
   reads. MIDDraw registers the fields but nothing in the current corpus is confirmed to drive
   them.

**How to settle [GAP → next]:** a dynamic PPS trace on bench/emulator — capture `/pps/pps_meter`
writes and watch whether `map_mode`/`simple_mode` ever appear and from which pid — or grep the
*sender* side of the MeterCom/service-bus traffic for ids that would carry them. Static RE of the
carved corpus is exhausted for this field: the writer is provably not present in it.

## 3. Nav-pipeline struct layouts [V via ANE AS3 export + QNX mangled-type confirmation]

The QNX C++ types are confirmed present by mangled symbols (demangled) in `MeterService` and the
svcontainer libs:

- `nativesc::metersvc::MeterAppSvcService::_DispMetMapDispState(const MET_MAP_DISP_STATE_INFO&)` —
  ANE layout: enum `{MAP_DISP_NORTH_UP=0, MAP_DISP_HEADING_UP2D=1, MAP_DISP_HEADING_UP3D=2}`.
- `..._DispMetMapDispChangeFunctionPresent(const MET_MAP_DISP_STATE_INFO_FUNC&)` →
  `{FUNC_OFF=0, FUNC_ON=1}`.
- `..._TBTInterruptDisplayChangeFunctionPresent(const TBT_INTERRUPT_DISP_INFO_FUNC&)` →
  `{FUNC_OFF=0, FUNC_ON=1}` (the TBT-interrupt gate struct).
- Also present: `MET_LAYOUT_STATE_INFO(_FUNC)`, `MET_MAP_FPS_STATE_INFO`,
  `STATUS_AREA_DISP_INFO(_FUNC)`, `ECO_GAUGE_AREA_DISP_INFO(_FUNC)`,
  `MET_LAYOUT_STATE_INFO_OP_VALIDITY`, `MET_BOOST_DISP_STATE_INFO_FUNC`.
- `nativesc::androidautoservice::AndroidAutoServiceUser::GetNextGuidanceInfo::GetReply(_NextTurnInformation_t&)`
  → `_NextTurnInformation_t` (AA). ANE: `{result:int, InfoNo:uint, InfoIconFlg:Boolean,
  roadName:String}`.
- `nativesc::carplayservice::CarPlayServiceUser::NaviGetNextGuidanceInfo::GetReply(_NaviNextTurnInformation_t&)`
  → `_NaviNextTurnInformation_t` (CP). ANE: `{result, InfoNo, InfoIconFlg, roadName,
  filePath:String}`.
- `_NextTurnDistance_t`/`NextTurnDistance_t` `{InfoNo, distance:String, unit:int}` (AA & CP).

**MeterCore wire-side confirmation [V]:** the `REPLY_GET_*_NEXT_GUIDANCE_INFO` handlers (ids
43/44/45, §1) each copy a **0x22 (34 B)** MeterCom payload and store InfoNo + icon-flag +
road-name string fields into adjacent globals — consistent with the `_NextTurnInformation_t`
shape. Byte-offset re-derivation of the QNX `encode_*_t(json_t*)`/`decode_*_t` bus payloads is the
remaining narrow [GAP] — needs the svcontainer encode functions decompiled or a runtime JSON-bus
capture.

## Cross-references

- [Cluster README](README.md) · [met-data-id-vocabulary](2026-12-18-met-data-id-vocabulary.md) ·
  [cluster drawing surfaces](2026-12-18-cluster-drawing-surfaces.md) ·
  [cluster scene control](2026-12-23-cluster-scene-control.md) ·
  [nav-guidance-to-cluster](2026-12-18-nav-guidance-to-cluster.md)
