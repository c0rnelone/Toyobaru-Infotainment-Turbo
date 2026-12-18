# Cluster (MET) — living doc

Current state of the meter/cluster channel: the MET `data_id` vocabulary, dispatch mechanics and the HU→cluster receive chain. The rendering side (MIDDraw, gauges, wallpapers, texture bank) lives in [`docs/personalization/README.md`](../personalization/README.md). Deep dives are the dated notes in this folder (evidence log at the bottom).

## Verified state [V]

### MET dispatch (MeterCore RE, GR86 v14 corpus)
- Dispatch table @ `0x327760` in `MeterCore_g86.bin` (ELF x86-64 QNX, 189,736 B): 16 B entries `{ int data_id; pad; void* handler }`, **110 entries (ids 5–117)**, terminated by a sentinel (`data_id == 0x7a`).
- Plus **4 ids handled outside the table** (1–4: `SEND_CSTM_UNIT`, `SEND_XMODE_SW`, `SEND_ISS_SW`, `SEND_VDC_SW`) → 114 ids in total. The roadmap GAP «map the data_id 0–15 vocabulary» is **closed** — the real vocabulary is far larger than assumed.
- Receive chain: `/dev/MeterCom` → read loop → dispatch by `data_id` → handler → `pdmctrl` single-slot store (mutex; `_DAT_00327ea0` = expected id; error `pdmdata_id=%d is not found!` on mismatch) → MIDDraw render.
- The name lookup (`FUN_00111096`, if/else chain → `SEND_*` strings) is **logging-only**; the dispatch table is the real router.
- Ids 5–10 are the engine-app messages already known from the personalization RE (`SET_MET_LAYOUT_STATE` = id 8, `ECO_GAUGE_AREA` = id 5, …) — exact indices now mapped. Full 114-row table in the dated note.
- Cross-checks against the real DLT trace: `SEND_SPEED_LIMIT` = id 12 (×131 hits) ✓, `SEND_MET_LAYOUT_STATE` ✓, `SEND_ECO_GAUGE_AREA_DISP_INFO` ✓.

### Implication for custom cluster content
- Any new cluster element rides one of these ids with its struct (the «feed structures» route) — or MIDDraw patching (full control, heavy). The route decision itself stays open (personalization living doc).

## Open questions [GAP]
- 16 anonymous handlers (ids 41–45, 76, 99–100, 115–116) — no name in the logging chain; identify via individual decompile.
- Handler-frame struct sizes are [I] (proxy `sub rsp, N`) — not verified against the real wire format.
- Cross-market MET link (US HU ↔ EU cluster) — part of the post-install checklist in `docs/updater/README.md`.

## Evidence log
- 2026-12-18 [Cluster MET channel: complete data_id vocabulary (110 dispatch entries)](2026-12-18-met-data-id-vocabulary.md) — Ghidra headless 11.3.2 RE of `MeterCore_g86.bin` (PR #66, merged).