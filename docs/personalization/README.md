# Personalization — living doc

Current state of the customization knowledge: wallpapers, cluster (MID) drawing, texture bank and themes. Deep dives are the dated notes in this folder (evidence log at the bottom).

## Verified state [V]

### Wallpapers (radio HMI)
- Real wallpaper located: `resource/design/home/Design_Home.atf` + `Design_Home.xml` (TexturePacker atlas); `Home_Background_Top/Bottom` = **800×480** (= screen resolution). 132 atlases with per-grade variants.
- ATF format decoded (header + DXT5/BC3 payload). **Decoder in repo: `tools/firmware/atf_decode.py`** (proven against `Design_Home.atf`). Pure-Python BC3 re-encoder + verified round-trip recipe: `tools/firmware/atf_encode.py` (PR #62) — no AIR SDK/wine needed; header ver/b6/b7 and mip tail copied from the stock file.
- Substitution path: decode → edit PNG (power-of-two, RGBA) → re-encode → drop `wallpaper.atf` into `hmi_contents/resource/design/home/` on a test stick. HMI views are `.swf`/`.xml` + AnimationManager; there is **no "set wallpaper X" API** — static assets only, no stock runtime theming.

### Cluster (painting on the dash display)
- Pipeline mapped end-to-end: `MeterAppSvc` → `libdispmet` (`DISPLIB_Met_Send`) → `/dev/MeterCom` (`devc-metermid`) → **MIDDraw** (self-contained GLES renderer). ~80 `SEND_*` message types; **no free-form "draw this" API** — either feed the structures or patch MIDDraw.
- Gauge/layout definitions are **code** (embedded textures + draw routines); layout/state selection is **data** (`SetMetLayoutState`, `ECO_GAUGE_AREA_DISP_INFO`, `CSTM_UNIT`).
- Two stock-supported wins: **boot animation** — `OpeningAnimation_Meter` reads PNG frame sets (`%s/%d-%d.png`) from `AnimationImages/Opening/Meter/`, a slot that **ships empty** → asset-only firmware win; **nav map on cluster** — MeterService "navi Image path" → MIDDraw `navi_imagepath`/`map_mode` pipeline, gated by `DispMetMapDispChangeFunctionPresent`.

### MIDDraw texture bank (RM)
- Fully **embedded** bank: 13 scene references, 27 numbered texture objects (25 real bitmaps, ≈14.6 MB contiguous in the executable segment). Formats: RGBA8 + ETC2_RGBA8, no containers, no mipmaps. **No file-backed texture resources** — the reskin path is an `early.ifs` rebuild; the single exception is the `navi_imagepath` channel.
- Cluster content path = three channels, so the route answer is "both" (feed structures AND patch, depending on target).

## Open questions [GAP]
- Encoder round trip on the bench: verify the HMI loads a modified `.atf` (and whether the updater's `HASHLIST.DAT` hashes accept regenerated assets).
- `data_id` 0–15 vocabulary of the MET channel (what each slot controls).
- Route decision: feed existing structures (safer) vs patch MIDDraw (full control, heavier).
- RE of the `OpeningAnimation_Meter` asset loader (validate the frame-set on a unit) + CP1.5 `MIDDraw` binary diff (5.3 MB larger — dormant layouts?).
- Shortcuts are data-driven (`ShortcutService`) — third-party extensibility bench-testable [GAP].

## Tools
- `tools/firmware/atf_decode.py` — ATF → PNG decoder.
- `tools/firmware/atf_encode.py` — pure-Python BC3 re-encoder (PR #62, round-trip verified offline).

## Evidence log
- 2026-12-16 [HU customization: AA, cluster drawing, wallpapers](2026-12-16-hu-customization-aa-cluster-wallpapers.md)
- 2026-12-17 [MIDDraw RM texture bank](2026-12-17-middraw-rm-texture-bank.md)
- In review: PR #62 adds the wallpaper ATF round-trip note + `tools/firmware/atf_encode.py` (round-trip verified offline).
