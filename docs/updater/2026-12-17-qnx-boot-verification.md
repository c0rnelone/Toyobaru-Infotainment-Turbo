# QNX-side boot verification and key revocation — closures (U17, U18)

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** US v14 package `TG1CMM160-980` · **Region:** US
**Date:** 2026-12-17
**Sources:** static RE of the extracted QNX-side trees of the official US v14 update package (`early`, `basefs`, `FHI-sd`, `hv` — 1,020 files): `qnx_soft_vup`, `libQMVUPServicesvcontainer.so`, `libMirrorServicesvcontainer.so`, `hv_soft_vup`, `PFS`, `libFactoryDataResetsvcontainer.so`, `procnto-smp-instr`, hv `scripts/guestos-setup.sh` / `guestos-reboot.sh`.
**Method:** offline disassembly (capstone + pyelftools), import-table audits, whole-tree byte sweeps. Nothing booted, flashed, or modified.
**Convention:** **[V]** verified directly · **[I]** inference · **[GAP]** no evidence yet.

Closes two questions the architecture docs had left open: whether anything QNX-side verifies images beyond CRC (`rprc`/`verifyCRC`/FactoryDataReset were undisassembled), and whether `key_revo_info` has a QNX/hv component. Companion: `docs/architecture/2026-12-17-qnx6-raw-patch-and-superblock-checksum.md` (fs + package gates, same RE pass), `2026-12-17-us-tg1cmm-v14-updater-gate-parity.md` (Linux-updater gates).

## 1. U17 — nothing on the QNX side verifies QNX images beyond CRC-32 [V]

- **`verifyCRC` is PFS persistency integrity, not image verification.** `early/usr/bin/PFS` exports `HCUPF::PFSFileUtility::verifyCRC` + `appendCRC` — CRC appended to and verified on HCU persistency (settings) files, alongside `PFSFileWithBackup`/`PFSFileSynchronizeDecorator`.
- **`FactoryDataReset` wipes user data; it does not verify.** `libFactoryDataResetsvcontainer.so` implements a service-container `FactoryDataResetService` (ops `StartInitialize`, `CompleteAplInitialize`, properties `PiiStatus`, `NotifyInitStatusPii2Met`/`Met2Pii`) — a cross-app PII/user-data reset coordinator (Pii = personal data, Met = meter cluster). No crypto imports.
- **`rprc` does not exist QNX-side.** Byte sweep of all 1,020 extracted files: the only `rprc` hit is a false positive inside `libiconv.so.1` jump-table data. RPRC flashing is Linux-side (`soft_vup`), as previously assessed.
- **`qnx_soft_vup` is a CRC-only dispatcher.** QMVUP message-queue state matrix mapping device kinds to `VERIFY`/`UPDATE`/`START_UPDATE`/`FINISH_UPDATE`/`GET_VERSION`; the protocol's integrity payload is a JSON field literally named `"crc32"` (`json_object_set_new(obj,"crc32",…)` in `libQMVUPServicesvcontainer.so`).
- **Import-table audit:** no EVP/SHA/RSA/x509/AES import in `qnx_soft_vup`, `libQMVUPServicesvcontainer.so`, `libMirrorServicesvcontainer.so`, or `hv_soft_vup` (the last has no crypto imports at all). The only integrity primitive anywhere in the QNX-side update path is CRC-32.
- **`hv_soft_vup` flash-time `.hash` = 4-byte big-endian zlib CRC-32** (reflected loop, poly 0xEDB88320, init 0xFFFFFFFF, final NOT) over the hv staging set only (`bzImage`, `linux.config_1..6`, setup scripts, `hvImage_abl_emmc.img`) — not over the QRFS, which the QNX-side mirror path writes.
- **Boot-time QNX kernel:** `procnto-smp-instr` contains zero signature/hash/verify machinery strings; IFS images carry only the standard startup-header integrity checksum (trivially recomputed — an integrity field, not authenticity).

## 2. The one signature gate: the hv Linux-guest boot check — and it is sampled [V]

`hv/scripts/guestos-setup.sh` (and `guestos-reboot.sh` identically) authenticate the Linux guest before launch with RSA-2048/SHA-256 (`openssl dgst -sha256 -verify /etc/system/key/public-key.pem`):

```
dd if=bzImage bs=102400 skip=0  count=1  >  /tmp/bzImage_cut   # byte offset 0
dd if=bzImage bs=102400 skip=20 count=1 >> /tmp/bzImage_cut    # offset 2,048,000
dd if=bzImage bs=102400 skip=40 count=1 >> /tmp/bzImage_cut    # offset 4,096,000
openssl dgst -sha256 -verify $PUBLICKEY -signature bzImage.sign      /tmp/bzImage_cut
openssl dgst -sha256 -verify $PUBLICKEY -signature linux.config.sign linux.config   # whole file
```

- **bzImage verification is sampled:** 3 × 102,400-byte blocks ≈ 4.7% of the 6,485,424-byte kernel; `linux.config` is verified whole.
- On any failure: `touch /dev/shmem/platform/guestos_auth_failed` and the `qvm @…/linux.config` launch is skipped — **the Linux guest never boots.** These two scripts are the only consumers of `public-key.pem` in the trees (byte sweep).
- Nothing here or anywhere else signature-verifies the QRFS, the IFS images, or `hvImage_abl_emmc.img` at boot, flash, or mount time.

**Weakness worth flagging [V for mechanism]:** ~95% of the kernel image is unauthenticated at boot. A modified bzImage that keeps the three sampled 100 KiB blocks intact passes the gate; the signature also does not bind the kernel to the rootfs it boots. Combined with §1 (CRC-32 everywhere QNX-side), the guest kernel is the only signature-protected component in the whole QNX/hv boot chain, and only partially.

## 3. U18 — key revocation has no QNX/hv component; the mechanism is Linux-updater-local and dormant [V / GAP]

- **Byte sweep of all 1,020 extracted QNX-side files** for `key_revo*` / `KEY_REVOKE` / `revoke`: zero revocation-mechanism hits. Every `revoke*` hit is OpenSSL CRL library code (`libcrypto.so.2`, `openssl`, `ssh-keygen`, `ntpd`) or DRM (`libdrm.so.1`). **No QNX-side or hv-side consumer of a key-revocation list exists.** [V]
- The complete mechanism as shipped is Linux-guest-side (`soft_vup` RE, per the gate-parity doc): `mvup_fileope_check_key_revocation_file` @0x4c6b10 is a pure name matcher (name length 0x16, `strncmp(name,"KEY_REVOKE",10)`, `strncmp(name+0x12,".DAT",4)`); official packages never ship such an entry, so the install path for it is skipped. [V prior]
- The update-package header carries `rsa_key_idx` @0x44 (== 0 in the official container) — consistent with a key-index revocation *design*, but whatever would consume an installed `KEY_REVOKE*.DAT` at the next update was not identified and, per the sweep, cannot be QNX/hv-side. [I]; the Linux-side enforcement half remains [GAP].
- Consequence: the revocation mechanism is **dormant** — official packages never trigger it and nothing outside the Linux updater can check it.

## Conclusions

1. **U17 closed:** no hidden signature/hash boot verification on the QNX side — CRC-32 everywhere, plus one hv-side RSA gate covering only the Linux guest (kernel sampled, config whole).
2. **U18 closed (negative result):** `key_revo_info` has no QNX/hv component; it is Linux-updater-local and dormant. The earlier "key_revo_info unexplored" note is superseded by: Linux-updater-local, dormant, no QNX/hv consumer (offline sweep, 1,020 files).
3. Residual [GAP]: the Linux-side enforcement half of KEY_REVOKE (who reads an installed revocation file at the next update) — Linux-guest RE, outside this QNX-side pass.
