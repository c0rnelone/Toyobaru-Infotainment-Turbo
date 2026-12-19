# Personalization — living doc

Current state of the customization knowledge: wallpapers, cluster (MID) drawing, texture bank and themes. Deep dives are the dated notes in this folder (evidence log at the bottom).

## Verified state [V]

### Wallpapers (radio HMI)
- Real wallpaper located: `resource/design/home/Design_Home.atf` + `Design_Home.xml` (TexturePacker atlas); `Home_Background_Top/Bottom` = **800×480** (= screen resolution). 132 atlases with per-grade variants.
- [V] The US v14 home atlas contains ETC2 RGBA in slot four. The offline decoder and encoder preserve the extended ATF directory. [Format and commands](2026-12-18-wallpaper-atf-roundtrip.md)
- The XML names 800 × 480 top and bottom sprites. Editing atlas pixels offline preserves their positions when the image dimensions are unchanged. HMI loading remains open.

### Cluster (painting on the dash display)
- Pipeline mapped end-to-end: `MeterAppSvc` → `libdispmet` (`DISPLIB_Met_Send`) → `/dev/MeterCom` (`devc-metermid`) → **MIDDraw** (self-contained GLES renderer). **No free-form "draw this" API** — either feed the structures or patch MIDDraw.
- The MET channel vocabulary is **fully mapped** (PR #66): 110 dispatch-table entries (ids 5–117) + 4 off-table ids (1–4) — mechanics, receive chain and the full table in [`docs/cluster/README.md`](../cluster/README.md).
- Gauge/layout definitions are **code** (embedded textures + draw routines); layout/state selection is **data** (`SetMetLayoutState`, `ECO_GAUGE_AREA_DISP_INFO`, `CSTM_UNIT`).
- The stock opening-animation loader and navigation-image interface are identified. Runtime behavior for added assets and full navigation maps remains open.

### MIDDraw texture bank (RM)
- Fully **embedded** bank: 13 scene references, 27 numbered texture objects (25 real bitmaps, ≈14.6 MB contiguous in the executable segment). Formats: RGBA8 + ETC2_RGBA8, no containers, no mipmaps. **No file-backed texture resources** — the reskin path is an `early.ifs` rebuild; the single exception is the `navi_imagepath` channel.
- Cluster content path = three channels, so the route answer is "both" (feed structures AND patch, depending on target).

## Open questions [GAP]
- [GAP] Runtime acceptance and displayed fidelity of edited atlases.
- ~~`data_id` 0–15 vocabulary of the MET channel~~ — **closed by PR #66**: 110 dispatch entries (ids 5–117) + 4 off-table ids; see [`docs/cluster/README.md`](../cluster/README.md). Remaining cluster GAPs (16 anonymous handlers, wire-format verification) live there.
- Route decision: feed existing structures (safer) vs patch MIDDraw (full control, heavier).
- RE of the `OpeningAnimation_Meter` asset loader (validate the frame-set on a unit) + CP1.5 `MIDDraw` binary diff (5.3 MB larger — dormant layouts?).
- Shortcuts are data-driven (`ShortcutService`) — third-party extensibility bench-testable [GAP].

## Tools
- `tools/firmware/atf_decode.py` — ATF → PNG decoder.
- `tools/firmware/atf_encode.py` encodes supported ETC2 and DXT5 slots and preserves the reference layout.

## Evidence log
- 2026-12-16 [HU customization: AA, cluster drawing, wallpapers](2026-12-16-hu-customization-aa-cluster-wallpapers.md)
- 2026-12-17 [MIDDraw RM texture bank](2026-12-17-middraw-rm-texture-bank.md)
- 2026-12-18 [Home atlas and offline round trip](2026-12-18-wallpaper-atf-roundtrip.md).
