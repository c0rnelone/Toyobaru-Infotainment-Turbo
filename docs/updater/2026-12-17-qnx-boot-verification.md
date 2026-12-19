# QNX-side boot verification and key revocation in the US v14 package

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** US v14 package `TG1CMM160-980` · **Region:** US
**Date:** 2026-12-17
**Sources:** static RE of the extracted QNX-side trees of the official US v14 update package (`early`, `basefs`, `FHI-sd`, `hv` — 1,020 files): `qnx_soft_vup`, `libQMVUPServicesvcontainer.so`, `libMirrorServicesvcontainer.so`, `hv_soft_vup`, `PFS`, `libFactoryDataResetsvcontainer.so`, `procnto-smp-instr`, hv `scripts/guestos-setup.sh` / `guestos-reboot.sh`.
**Method:** offline disassembly (capstone + pyelftools), import-table audits, whole-tree byte sweeps. Nothing booted, flashed, or modified.
**Convention:** **[V]** verified directly · **[I]** inference · **[GAP]** no evidence yet.

This study examines two questions within the archived US v14 trees: the integrity checks visible in QNX update components and references to revocation files. Boot stages outside the archive remain unexamined.

## 1. CRC and import evidence from the examined QNX update components

- **`verifyCRC` is PFS persistency integrity, not image verification.** `early/usr/bin/PFS` exports `HCUPF::PFSFileUtility::verifyCRC` + `appendCRC` — CRC appended to and verified on HCU persistency (settings) files, alongside `PFSFileWithBackup`/`PFSFileSynchronizeDecorator`.
- **`FactoryDataReset` wipes user data; it does not verify.** `libFactoryDataResetsvcontainer.so` implements a service-container `FactoryDataResetService` (ops `StartInitialize`, `CompleteAplInitialize`, properties `PiiStatus`, `NotifyInitStatusPii2Met`/`Met2Pii`) — a cross-app PII/user-data reset coordinator (Pii = personal data, Met = meter cluster). No crypto imports.
- **No `rprc` component was identified in these trees.** Byte sweep of all 1,020 extracted files: the only `rprc` hit is a false positive inside `libiconv.so.1` jump-table data. RPRC flashing is Linux-side (`soft_vup`), as previously assessed.
- **`qnx_soft_vup` is a CRC-only dispatcher.** QMVUP message-queue state matrix mapping device kinds to `VERIFY`/`UPDATE`/`START_UPDATE`/`FINISH_UPDATE`/`GET_VERSION`; the protocol's integrity payload is a JSON field literally named `"crc32"` (`json_object_set_new(obj,"crc32",…)` in `libQMVUPServicesvcontainer.so`).
- **Import-table audit:** no EVP/SHA/RSA/x509/AES import in `qnx_soft_vup`, `libQMVUPServicesvcontainer.so`, `libMirrorServicesvcontainer.so`, or `hv_soft_vup` (the last has no crypto imports at all). CRC-32 is the integrity primitive identified in these components.
- **`hv_soft_vup` flash-time `.hash` = 4-byte big-endian zlib CRC-32** (reflected loop, poly 0xEDB88320, init 0xFFFFFFFF, final NOT) over the hv staging set only (`bzImage`, `linux.config_1..6`, setup scripts, `hvImage_abl_emmc.img`) — not over the QRFS, which the QNX-side mirror path writes.
- **Boot-time QNX kernel:** `procnto-smp-instr` contains zero signature/hash/verify machinery strings; IFS images carry only the standard startup-header integrity checksum (trivially recomputed — an integrity field, not authenticity).

## 2. The sampled hypervisor Linux-guest boot check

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
- No additional image verifier was identified in the examined files. Earlier stages and code outside the corpus remain unverified.

**Scope [V/I]:** the analyzed routine samples kernel data. End-to-end boot integrity depends on other stages and cannot be determined from this routine alone.

## 3. Revocation evidence in the extracted package

- **Byte sweep of all 1,020 extracted QNX-side files** for `key_revo*` / `KEY_REVOKE` / `revoke`: zero revocation-mechanism hits. Every `revoke*` hit is OpenSSL CRL library code (`libcrypto.so.2`, `openssl`, `ssh-keygen`, `ntpd`) or DRM (`libdrm.so.1`). The search identified no revocation-list consumer in these files. [V]
- The identified filename check is Linux-guest-side (`soft_vup` RE, per the gate-parity doc): `mvup_fileope_check_key_revocation_file` @0x4c6b10 is a pure name matcher (name length 0x16, `strncmp(name,"KEY_REVOKE",10)`, `strncmp(name+0x12,".DAT",4)`); official packages never ship such an entry, so the install path for it is skipped. [V prior]
- The update-package header carries `rsa_key_idx` @0x44 (== 0 in the official container) — consistent with a key-index revocation *design*, but whatever would consume an installed `KEY_REVOKE*.DAT` at the next update was not identified in the inspected trees. [I]; the Linux-side enforcement half remains [GAP].
- The inspected sample did not demonstrate runtime revocation. Other implementations and enforcement points remain unverified.

## Conclusions

1. The studied QNX components use CRCs and the examined hypervisor includes guest signature checks. Complete platform boot policy remains open.
2. The offline sweep identified no additional revocation consumer among the 1,020 extracted files. This is a corpus-scoped negative result.
3. Residual [GAP]: the Linux-side enforcement half of KEY_REVOKE (who reads an installed revocation file at the next update) — Linux-guest RE, outside this QNX-side pass.
