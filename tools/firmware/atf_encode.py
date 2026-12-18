#!/usr/bin/env python3
"""atf_encode.py — build a GR86 HMI .atf (Adobe Texture Format) texture from a PNG.

Companion of atf_decode.py. Implements the reverse path of the empirical header
found in the HU's hmi_contents/resource/design/*.atf files:

    'ATF\\0' | ver u16LE | 0xff | 0x03 | datalen u32BE | fmt u8 | log2w | log2h | mips
    payload = raw BC3 (DXT5) blocks of the base mip level (fmt=5)

The BC3 blocks are written with the exact bit layout atf_decode.py expects
(alpha: 48-bit big-endian indices at offset +2, colour: 32-bit big-endian
indices at offset +12, both MSB-first).

Usage:
    python3 atf_encode.py input.png output.atf [--ref reference.atf] [--mips N]

--ref copies ver/b6/b7 and the trailing bytes (mip tail) from a stock file so
the output matches the stock container byte-for-byte outside the pixel data.
Requires numpy + Pillow.
"""
import struct
import sys

import numpy as np
from PIL import Image


def rgb565_pack(r, g, b):
    """Quantize 8-bit RGB to RGB565 words (vectorized, uint16)."""
    r = np.asarray(r, dtype=np.uint32)
    g = np.asarray(g, dtype=np.uint32)
    b = np.asarray(b, dtype=np.uint32)
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def rgb565_unpack(c):
    """Expand RGB565 words the same way atf_decode.py does."""
    c = np.asarray(c, dtype=np.uint32)
    r = ((c >> 11) & 31) * 8
    g = ((c >> 5) & 63) * 4
    b = (c & 31) * 8
    return r, g, b


def bc3_encode_blocks(img):
    """Encode an (H,W,4) uint8 RGBA image into BC3 blocks.

    Returns (B, 16) uint8 — 16 bytes per 4x4 block, ready to concatenate.
    """
    h, w, _ = img.shape
    assert h % 4 == 0 and w % 4 == 0, "dimensions must be multiples of 4"
    hb, wb = h // 4, w // 4
    b = hb * wb

    # (hb,4,wb,4,4) -> (B,16,4)
    px = img.reshape(hb, 4, wb, 4, 4).transpose(0, 2, 1, 3, 4).reshape(b, 16, 4)
    rgb = px[..., :3].astype(np.int32)
    alpha = px[..., 3].astype(np.int32)

    # ---- colour endpoints: darkest / brightest pixel by luma, RGB565 ------
    lum = rgb @ np.array([299, 587, 114], dtype=np.int32) // 1000
    imin = np.argmin(lum, axis=1)
    imax = np.argmax(lum, axis=1)
    rows = np.arange(b)
    c1rgb = rgb[rows, imin]          # dark endpoint
    c0rgb = rgb[rows, imax]          # bright endpoint
    c0w = rgb565_pack(c0rgb[:, 0], c0rgb[:, 1], c0rgb[:, 2])
    c1w = rgb565_pack(c1rgb[:, 0], c1rgb[:, 1], c1rgb[:, 2])

    # DXT5 4-colour mode requires c0 > c1 (as RGB565 words); swap when needed
    swap = c0w <= c1w
    c0w, c1w = np.where(swap, c1w, c0w), np.where(swap, c0w, c1w)

    # palette: [c0, c1, (2*c0+c1)/3, (c0+2*c1)/3] in quantized 8-bit space
    r0, g0, b0 = rgb565_unpack(c0w)
    r1, g1, b1 = rgb565_unpack(c1w)
    cols = np.stack([
        np.stack([r0, g0, b0], axis=1),
        np.stack([r1, g1, b1], axis=1),
        (2 * np.stack([r0, g0, b0], axis=1) + np.stack([r1, g1, b1], axis=1)) // 3,
        (np.stack([r0, g0, b0], axis=1) + 2 * np.stack([r1, g1, b1], axis=1)) // 3,
    ], axis=1)                                   # (B, 4, 3)

    dist = ((rgb[:, :, None, :] - cols[:, None, :, :]) ** 2).sum(-1)   # (B,16,4)
    ci = np.argmin(dist, axis=2).astype(np.uint64)                     # (B,16)
    idx = np.arange(16)
    shifts = np.uint64(32) - 2 * (idx.astype(np.uint64) + 1)
    cbits = (ci << shifts).sum(axis=1, dtype=np.uint64)  # (B,) MSB-first

    # ---- alpha endpoints: max / min, 8-level (a0>a1) or 6-level+0/255 -----
    a0 = alpha.max(axis=1)
    a1 = alpha.min(axis=1)
    hi = a0 > a1
    tab_hi = np.stack(
        [a0, a1] + [((6 - i) * a0 + (i + 1) * a1) // 7 for i in range(6)], axis=1
    ).astype(np.int32)                                   # (B,8)
    tab_lo = np.stack(
        [a0, a1] + [((4 - i) * a0 + (i + 1) * a1) // 5 for i in range(4)]
        + [np.zeros(b, dtype=np.int32), np.full(b, 255, dtype=np.int32)], axis=1
    ).astype(np.int32)                                   # (B,8)
    atab = np.where(hi[:, None], tab_hi, tab_lo)         # (B,8)

    ai = np.argmin(np.abs(alpha[:, :, None] - atab[:, None, :]), axis=2).astype(np.uint64)
    shifts_a = np.uint64(48) - 3 * (idx.astype(np.uint64) + 1)
    abits48 = (ai << shifts_a).sum(axis=1, dtype=np.uint64)  # (B,)

    # ---- assemble 16-byte blocks ------------------------------------------
    out = np.zeros((b, 16), dtype=np.uint8)
    out[:, 0] = a0.astype(np.uint8)
    out[:, 1] = a1.astype(np.uint8)
    ab = (abits48 << np.uint64(16)).astype(">u8")        # 48-bit payload at +2, BE
    out[:, 2:10] = ab.view(np.uint8).reshape(b, 8)
    cb = np.zeros((b, 8), dtype=np.uint8)
    cw = c0w.astype("<u2"), c1w.astype("<u2")
    cb[:, 0:2] = cw[0].view(np.uint8).reshape(b, 2)
    cb[:, 2:4] = cw[1].view(np.uint8).reshape(b, 2)
    cbv = (cbits & np.uint64(0xFFFFFFFF)).astype("<u4").view(np.uint8).reshape(b, 4)
    cb[:, 4:8] = cbv
    out[:, 8:16] = cb
    return out


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        print(__doc__)
        print("usage: atf_encode.py input.png output.atf [--ref reference.atf] [--mips N]")
        return 2
    png, out_path = a[0], a[1]
    ref = a[a.index("--ref") + 1] if "--ref" in a else None
    mips = int(a[a.index("--mips") + 1]) if "--mips" in a else 1

    img = np.asarray(Image.open(png).convert("RGBA"))
    h, w, _ = img.shape
    assert (h & (h - 1)) == 0 and (w & (w - 1)) == 0, \
        f"dimensions must be powers of two (got {w}x{h}); pad the PNG first"
    blocks = bc3_encode_blocks(img)
    payload = blocks.tobytes()

    ver, b6, b7, tail = 0x0200, 0xFF, 0x03, b""
    if ref:
        rd = open(ref, "rb").read()
        ver = struct.unpack_from("<H", rd, 4)[0]
        b6, b7 = rd[6], rd[7]
        base = (h // 4) * (w // 4) * 16
        tail = rd[16 + base:]                    # mip tail of the stock file
        print(f"ref: ver={ver} b6={b6:02x} b7={b7:02x} tail={len(tail)} B")

    datalen = len(payload) + len(tail)
    hdr = b"ATF\x00" + struct.pack("<HBB", ver, b6, b7) + struct.pack(">I", datalen) \
        + bytes([5, (w.bit_length() - 1), (h.bit_length() - 1), mips])
    open(out_path, "wb").write(hdr + payload + tail)
    print(f"{out_path}: {w}x{h} fmt=5 mips={mips} blocks={len(blocks)} "
          f"payload={len(payload)} tail={len(tail)} total={len(hdr) + datalen} B")
    return 0


if __name__ == "__main__":
    sys.exit(main())
