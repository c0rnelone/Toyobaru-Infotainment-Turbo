# MIDDraw RM texture bank — embedded, formats, patch path, and the `navi_imagepath` channel

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** US v14 package `TG1CMM160-980` · **Region:** US
**Date:** 2026-12-17
**Sources:** static RE of `early/usr/bin/MIDDraw` (48,297,720 B; QNX x86-64 ELF, no section headers) from the US v14 `early.ifs`; QRFS/IFS layout from the same package's carved images.
**Method:** offline static RE (capstone + pyelftools). All offsets are virtual addresses (== file offsets for the first PT_LOAD). No texture pixels are reproduced here — extracted textures are firmware content and are excluded per CONTRIBUTING §3.
**Convention:** **[V]** verified directly · **[I]** inference · **[GAP]** no evidence yet.

Closes the RM-texture GAP in `2026-12-16-hu-customization-aa-cluster-wallpapers.md` §2 ("resource bank in a file or embedded? — GAP: RE of the RM API") and feeds its cluster-route decision (feed existing structures vs patch MIDDraw).

## 1. Texture storage: a fully embedded bank [V]

- An RM ("resource manager") world holds **13 scene references** — `AUDIO BASIC DMS EYESIGHT IND INFORM OPENING SET TBT1 TOP WARNING DIAG OPENING1` — with **27 numbered texture objects** (per-scene counts: AUDIO 2, BASIC 2, DMS 3, EYESIGHT 2, IND 1, INFORM 4, OPENING 1, SET 1, TBT1 4, TOP 2, WARNING 3, DIAG 1, OPENING1 1). DIAG and OPENING1 have no backing bitmap → **25 real bitmaps**.
- **25 static bitmap descriptors** (table @0x2ef7b00, 0x80-byte entries: `+0x4 w, +0x8 h, +0xc format, +0xd mips, +0x10 pixel-data pointer`). Pixel data ≈ **14.6 MB, contiguous in the executable segment at 0x251d20–0x10ff000**. Sizes 31×226 … 2048×2048 (the 2048×2048 and both 1024×2048 ETC2 atlases are the gauge art).
- Lookup API resolved by string xref: `RMworld_get_reference` 0x16bb21, `RMreference_get_texture_by_number` 0x16b74c, `RMtexture_get_bitmap` 0x16262d. Numbering = per-scene `texid`, bounds-checked at lookup.
- **No file-backed texture resources:** zero texture/atlas file paths in strings; zero PNG/JPEG/GIF/BMP/DDS/KTX/PVR/ATF/PKM magics in the whole 48 MB. Absolute-path strings are IPC/sync only (`/dev/MeterCom`, `/dev/screen/0/blt-%d`, `/dev/shmem/platform/*`, `/pps/ppsH`). Fonts are also embedded (Monotype WorldType). No resource files exist next to MIDDraw in the early tree. The single exception is the `navi_imagepath` channel (§4).

## 2. Texture format [V]

Raw pixel arrays, no container, no mipmaps (mips=1): **RGBA8** (8 textures) and **ETC2_RGBA8** block-compressed (17 textures; block-padded `(⌈w/4⌉·⌈h/4⌉)·16 B`, verified on the 31×226 outlier = 7,296 B). The format descriptor table (@0x2cbf440) defines 10 formats incl. ETC2_RGB8 and 16-bit variants, but only ids 0 (RGBA8) and 0x12 (ETC2_RGBA8) are used. Upload: `glTexImage2D` for raw, `glCompressedTexImage2D` for ETC2.

## 3. Patchability: early.ifs rebuild is the reskin path [V/I]

A texture replacement physically lands inside MIDDraw → inside `early.ifs` → inside the QRFS qnx6 image.

1. **MIDDraw → early.ifs:** `early.ifs` (inode #31 of the QRFS, contiguous) is a **compressed IFS image** (LZO/UCL body) — no in-place byte patch; it must be rebuilt: decompress → patch MIDDraw → recompress UCL/LZO → fix the header checksum. The decompressor side is proven (the full tree was extracted); an mkifs-compatible recompressor is the one tooling [GAP] — a tooling question, not a verification gate.
2. **IFS header checksum — solved [V]:** the field at header+0x2c makes the additive 32-bit sum of header bytes 0x0..0x104 exactly zero (verified arithmetically on the shipped image; the compressed body sums to zero too). Trivial to recompute after any patch. Whether `mount_ifs` even enforces it: its binary contains only signature/decompression diagnostics, no checksum error string → likely not enforced [I].
3. **early.ifs → QRFS qnx6:** a rebuilt early.ifs of ≤ the original block count is written over the same dev blocks — dirent/inode unchanged, so the qnx6 superblock checksum is not even on this path. **Correction (kept visible):** an earlier note in this investigation claimed the qnx6 superblock checksum was unresolved and "not consulted on the read-only mount" — both wrong: it is verified on every mount including ro, and the algorithm is now solved (CRC-32 poly 0x04C11DB7, init 0, sb[8..0x200]) — see `docs/architecture/2026-12-17-qnx6-raw-patch-and-superblock-checksum.md`.
4. **QRFS → update package:** covered by the package-level HASHLISTEX CRC-32, already reproduced (see `docs/updater/2026-12-17-us-tg1cmm-v14-updater-gate-parity.md`); rootfs images carry no signature.

Net [I]: every integrity gate on the texture-patch chain is regenerable (CRC-32, IFS sum-to-zero) or not engaged; the only hard blocker is the early.ifs recompressor equivalence (tooling). For reskinning, same-size ETC2_RGBA8/RGBA8 replacements need no structure change — overwrite the pixel bytes in MIDDraw's rodata (or repoint the descriptors' `+0x10` data pointers), then rebuild the IFS.

## 4. Cluster content path — three channels, so the route answer is "both" [V]

- **(a) MeterCom data channel (sanctioned):** MeterAppSvc → `DISPLIB_Met_Send(id, data, cnt, hitCount)` → `/dev/MeterCom` (driver `devc-metermid`) → MIDDraw read thread (0x5000-B buffer, retry backoff 30 ms×3 → 100 ms → 1 s). The vehicle-data channel (~80 SEND_* ids in the MeterAppSvc catalog).
- **(b) PPS field channel (sanctioned):** MIDDraw opens `/pps/ppsH` (override `-p` in getopt) and maps ~200 field names to state buffers — telltales `tt_*`, EyeSight `eye_*`, `dms_*`, `speed_limit*`, audio metadata, and the AA/CarPlay guidance structures `aa_navi_guide_*` / `cp_navi_guide_*` (status, icon flag, distance/unit, road name, connection state).
- **(c) `navi_imagepath` file channel — the file-backed texture exception:** the PPS string field `navi_imagepath` names an image *file*; on change, MIDDraw takes the target texture slot's fixed width/height from the embedded bitmap, then `access(path,F_OK)` → `img_lib_attach` → `img_load_file` (probe) → `img_load_resize_file` (decode + resize to the slot, forced RGBA32) → `glTexSubImage2D` on the next frame. **Any QNX-libimg-decodable image (BMP/GIF/JPEG/PNG…) at an arbitrary filesystem path** lands in a cluster texture slot (observed call sites feed texid 1/2/3 of TBT/TOP-class scenes [I]). This is the stock, unauthenticated mechanism the HU itself uses for navi maneuver icons.

**Capability + defect-class note:** channel (c) trusts the filesystem path blindly — no signature, no path whitelist. Any process able to write a file and a PPS attribute can put imagery on the safety-relevant cluster display. Documenting as a platform defect class, not an exploit guide; using it requires code execution on the QNX side in the first place.

## 5. Consequences for the customization doc's open items

- **§2 GAP closed [V]:** the RM textures are embedded in the binary, patchable via early.ifs rebuild — not file-replaceable as shipped.
- **Route decision input (P5-class):** for owner content on the cluster, channel (c) is zero-patch and should be tried first on a bench unit (write an image file + set `navi_imagepath` / `aa_navi_guide_*`); channels (a)/(b) cover data-driven content; the §3 texture-bank patch is only needed for true gauge reskinning.
- **Suggested bench experiments [GAP]:** rebuild early.ifs with an mkifs-equivalent UCL/LZO recompressor and confirm `mount_ifs` accepts it (settles the last tooling gap and the header-enforcement inference); on a bench unit, exercise channel (c) end-to-end.

Cross-references: `2026-12-16-hu-customization-aa-cluster-wallpapers.md` (parent doc), `docs/architecture/2026-12-17-qnx6-raw-patch-and-superblock-checksum.md` (qnx6 gates), `docs/updater/2026-12-17-qnx-boot-verification.md` (no QNX-side signature gates).
