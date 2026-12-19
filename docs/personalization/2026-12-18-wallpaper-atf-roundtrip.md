# US v14 home atlas and offline round trip

**Source [V]** US TG1CMM160-980 Linux rootfs, `Design_Home.atf`, SHA-256 `29dfe53fbed495cfd4befbc1683abd962906ab2743154d084c337fdecb2b78aa`. The EU reference unit runs a different build.

**Container [V]** Extended ATF v3, format 5, 2048 × 2048, twelve mip directory entries. Each level has four big-endian length-prefixed slots in DXT5, PVRTC, ETC1, ETC2 order. The stock base lengths are 0, 0, 0 and 4,194,304 bytes. ETC2 RGBA data begins at byte 32. The other eleven levels have empty slots. The declared container length is the file size minus twelve. [Independent format implementation](https://github.com/ruffle-rs/ruffle/blob/5269b189c332c66f336f10e6c4dcf40fb4790163/render/src/atf.rs#L143)

**Correction [V]** The initial decoder treated byte 16 as the first BC3 block. Its encoder reproduced the file size while changing the length field. Repeating that earlier comparison yielded RGBA MAE 6.7394 and PSNR 20.04 dB (RGB 18.80 dB). The published 31.6 dB and header-parity claims are withdrawn. Those measurements describe the old tools' interpretation of the pixels.

**Corrected round trip [V]** Decoding the stock ETC2 image, re-encoding it with the stock reference and decoding the result preserved the 16-byte header, the populated slot, the eleven empty levels and the 4,194,512-byte file size. Mean absolute pixel error by channel (R, G, B, A) was 1.336, 1.256, 1.339 and 0.254 on a 0–255 scale.

## Reproduce offline

Install Pillow, texture2ddecoder and etcpak in a Python environment. Supply a stock reference to preserve the platform slots and populated mip levels.

```sh
python tools/firmware/atf_decode.py Design_Home.atf home.png
python tools/firmware/atf_encode.py home.png rebuilt.atf --ref Design_Home.atf
python tools/firmware/atf_decode.py rebuilt.atf rebuilt.png
```

**[GAP]** Acceptance and visual fidelity on the head-unit HMI require a runtime observation.
