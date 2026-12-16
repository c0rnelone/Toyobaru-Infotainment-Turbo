#!/usr/bin/env python3
"""Decode a GR86 HMI .atf (Adobe Texture Format) file and extract the atlas to PNG.
Empirical header: ATF\\0 | ver u16 | ff 03 | len u32BE | fmt u8 | log2W | log2H | mips | data...
fmt=5 -> DXT5/BC3 (as in Design_Home.atf). Decodes BC3->RGBA with Pillow when texture2ddecoder is available."""
import struct, sys, zlib

def parse_atf(path):
    d = open(path, 'rb').read()
    assert d[:4] == b'ATF\x00', 'no es ATF'
    ver = struct.unpack_from('<H', d, 4)[0]
    f6, f7 = d[6], d[7]
    datalen = struct.unpack_from('>I', d, 8)[0]
    fmt, log2w, log2h, mips = d[12], d[13], d[14], d[15]
    print(f'{path}: ver={ver} b6={f6:02x} b7={f7:02x} datalen={datalen} (0x{datalen:x}) fmt={fmt} log2={log2w}x{log2h} mips={mips}')
    print(f'  dims={1<<log2w}x{1<<log2h}  restantes tras header16={len(d)-16} (datalen+?={datalen})')
    return d, fmt, 1 << log2w, 1 << log2h, mips

def bc3_decode(data, w, h):
    """Decodifica BC3 (DXT5) a RGBA bytes. data debe ser w*h bytes (8 bytes/bloque4x4 + 8)."""
    import numpy as np
    nbx, nby = (w + 3) // 4, (h + 3) // 4
    need = nbx * nby * 16
    if len(data) < need:
        print(f'  aviso: datos {len(data)} < esperados {need}')
        data = data + b'\x00' * (need - len(data))
    img = np.zeros((h, w, 4), dtype=np.uint8)
    for by in range(nby):
        for bx in range(nbx):
            off = (by * nbx + bx) * 16
            a0, a1 = data[off], data[off+1]
            abits = struct.unpack_from('>Q', data, off+2)[0] >> 16  # 48 bits alpha indices
            # alpha table
            atab = [a0, a1] + ([0]*6)
            if a0 > a1:
                for i in range(6):
                    atab[2+i] = ((6-i)*a0 + (i+1)*a1)//7
            else:
                for i in range(4):
                    atab[2+i] = ((4-i)*a0 + (i+1)*a1)//5
                atab[6], atab[7] = 0, 255
            c0 = struct.unpack_from('<H', data, off+8)[0]
            c1 = struct.unpack_from('<H', data, off+10)[0]
            def rgb565(c):
                return ((c>>11&31)*8, (c>>5&63)*4, (c&31)*8)
            r0, g0, b0 = rgb565(c0); r1, g1, b1 = rgb565(c1)
            cols = [(r0,g0,b0), (r1,g1,b1)]
            if c0 > c1:
                for i in range(4):
                    cols.append((((4-i)*r0+i*r1)//4, ((4-i)*g0+i*g1)//4, ((4-i)*b0+i*b1)//4))
            else:
                for i in range(3):
                    cols.append((((3-i)*r0+i*r1)//3, ((3-i)*g0+i*g1)//3, ((3-i)*b0+i*b1)//3))
                cols.append((0,0,0))
            cbits = struct.unpack_from('>I', data, off+12)[0]
            for py in range(4):
                for px in range(4):
                    x = bx*4+px; y = by*4+py
                    if x >= w or y >= h: continue
                    i = py*4+px
                    ai = (abits >> (48 - (i+1)*3)) & 7  # 3 bits per index, MSB first
                    ci = (cbits >> (32 - (i+1)*2)) & 3
                    r, g, b = cols[ci]
                    img[y, x] = (r, g, b, atab[ai])
    return img

if __name__ == '__main__':
    path = sys.argv[1] if len(sys.argv) > 1 else '/mnt/g86v14/usr/etc/hmi_contents/resource/design/home/Design_Home.atf'
    d, fmt, w, h, mips = parse_atf(path)
    payload = d[16:]
    print(f'  payload={len(payload)} bytes; primer bloque: {payload[:16].hex(" ")}')
    if fmt == 5:
        img = bc3_decode(payload, w, h)
        out = '/tmp/atlas_home.png'
        try:
            from PIL import Image
            Image.fromarray(img).save(out)
            print(f'  -> PNG {w}x{h} en {out} ({__import__("os").path.getsize(out)} bytes)')
        except ImportError:
            import numpy as np
            np.save('/tmp/atlas_home.raw.npy', img)
            print('  Pillow no disponible; RGBA crudo en /tmp/atlas_home.raw.npy')
    else:
        print(f'  formato {fmt} distinto de 5 (DXT5); sin decodificar (revisar)')