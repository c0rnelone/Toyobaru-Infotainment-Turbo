# Wallpaper mod: pure-Python ATF round-trip (no wine, no AIR SDK needed)

| Unit | GR86 HU (TG7CMM130-680) |
| Firmware | v14 EU (`hmi_contents` atlases) |
| Region | EU |
| Date | 2026-12-18 |
| Sources | `Design_Home.atf` (2048x2048, BC3, stock) + round-trip outputs |
| Method | Decode (atf_decode.py) -> re-encode (atf_encode.py, numpy BC3) -> decode -> PSNR comparison |

The HU's HMI textures (`hmi_contents/resource/design/**/*.atf`) use an empirical
container, reverse-engineered and verified [V] against `Design_Home.atf`:

```
'ATF\x00' | ver u16LE | 0xff | 0x03 | datalen u32BE | fmt u8 | log2w | log2h | mips
payload    = raw BC3 (DXT5) blocks of the base mip level (fmt=5)
```

`Design_Home.atf`: 2048×2048, fmt=5, `mips=12`, payload 4194304 B (512×512 blocks × 16 B)
+ a 192-byte mip tail.

## Tools (this repo)

- `tools/firmware/atf_decode.py` — parses the container and decodes BC3 → RGBA/PNG [V].
- `tools/firmware/atf_encode.py` — vectorized numpy BC3 encoder + container writer
  (1.2 s for a 2048×2048 atlas). The Adobe `png2atf.exe` from the AIR SDK produces the
  *standard* ATF container, **not** this empirical one — with `atf_encode.py` neither
  wine nor the SDK is needed.

## Recipe (verified round-trip [V])

```sh
# 1. decode the stock atlas to PNG
python3 tools/firmware/atf_decode.py /usr/etc/hmi_contents/resource/design/home/Design_Home.atf

# 2. edit the PNG (keep power-of-two dimensions, RGBA)

# 3. re-encode — header ver/b6/b7 and the mip tail are copied from the stock file
python3 tools/firmware/atf_encode.py edited.png wallpaper.atf \
    --ref /usr/etc/hmi_contents/resource/design/home/Design_Home.atf --mips 12

# 4. validate with the stock decoder (parses, dims/format match)
python3 tools/firmware/atf_decode.py wallpaper.atf

# 5. drop `wallpaper.atf` into hmi_contents/resource/design/home/ on a test stick
#    (VM first if the HMI runtime is available there, bench afterwards)
```

## Round-trip fidelity (measured 2026-12-18 [V])

On `Design_Home.atf` (2048×2048): encode → decode → compare against the stock decode:

| Metric | Value |
|---|---|
| container size | 4194512 B — byte-identical to the stock file |
| header | identical (ver=512, b6=ff, b7=03, datalen, fmt=5, log2=11x11, mips=12) |
| mean absolute error | 6.74 / 255 |
| PSNR | 31.6 dB |

31.6 dB is what a single-pass min/max-endpoint BC3 encoder gives; good enough for a
wallpaper/theming asset where the goal is structural validity on the HMI loader, and the
encoder can be improved later (block-wise clustering) without touching the container.

## Status

- [V] Container layout, encoder bit layout (alpha 48-bit BE indices @+2, colour 32-bit
  BE indices @+12, both MSB-first), round-trip fidelity, stock-container byte parity.
- [GAP] The HMI runtime load test (does the AIR player accept a re-encoded atlas on
  device) — the VM cannot run the Stage3D HMI, so this lands on the bench session.
