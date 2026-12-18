# qnx6 raw-patch mechanics and the fs-qnx6 superblock checksum (solved)

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** US v14 package `TG1CMM160-980` · **Region:** US
**Date:** 2026-12-17
**Sources:** `fs-qnx6.so` (267,150 B, QNX SDP 7.0.0) disassembly from the extracted FHI-sd tree of the official US v14 update package; `NAVIQRFS/QNX_rfs.img` (600 MiB) carved from the same package; hv `scripts/qnxapp-start.sh` (debug-hook consumer).
**Method:** offline static RE (capstone + pyelftools); checksum validated by recompute against both superblock copies of the carved image. Nothing flashed or modified.
**Convention:** **[V]** verified directly · **[I]** inference · **[GAP]** no evidence yet.

Companion docs: `2026-12-17-fhi-sd-engineering-image.md` (the QRFS this targets), `docs/updater/2026-12-17-us-tg1cmm-v14-updater-gate-parity.md` (package-level gates), `docs/updater/2026-12-17-qnx-boot-verification.md` (flash/boot gates, same RE pass).

## 1. fs-qnx6 superblock checksum — SOLVED and validated [V]

Table-driven MSB-first CRC-32: **poly 0x04C11DB7, init 0x00000000, no reflection, no final XOR**, computed over superblock bytes **8..0x200** (504 B — everything after the magic+checksum fields). This is CRC-32/MPEG-2's polynomial and direction with a zero init, a parametrization absent from the 60 black-box CRC variants previously ruled out against the stored value.

Disassembly evidence (`fs-qnx6.so`, function `q6_superblock_load` spanning 0x22a90–0x22fc5):

- Checksum invocation @0x22c05–0x22c19: `lea rdi,[rdx+8]`, `mov esi,0x1f8`, `call 0x22460` → input = sb+8, length 0x1f8 (504 B).
- Verify @0x22c2b: stored checksum @sb+4 must equal the computed value; a mismatch marks that copy invalid.
- **The primary copy is mandatory:** "no valid sblk field" error path if it fails; when both copies are valid they are cross-compared ("mismatched sblk fields").
- Checksum function @0x22460: `crc = (crc<<8) ^ table[((crc>>24)^byte)&0xff]`, init 0; table @0x33580 with `table[1] = 0x04C11DB7`.

Validation on `NAVIQRFS/QNX_rfs.img` (magic scan + recompute):

| Copy | Location | Stored CRC | Computed | Match |
|---|---|---|---|---|
| Primary superblock | img 0x2000 | 0xe99cf012 | 0xe99cf012 | yes |
| Alternate superblock | img 0x257ff000 (block 153,599 = num_blocks+3) | 0x4a150367 | 0x4a150367 | yes |

The copies differ only in the serial field @sb+8 (3 vs 2), consistent with qnx6's alternating active-superblock scheme.

**Correction (kept visible):** an earlier offline assessment of this same image claimed the read-only mount read path "never consults the bitmap, free counts, or superblock checksum." The disassembly shows the superblock checksum **is** verified on every mount, read-only included — `q6_superblock_load` is the only load path and the primary copy must validate or the mount fails. The raw-patch plan in §2 is unaffected in substance: step 6 now recomputes the CRC with the known algorithm instead of an empirical guess.

**Dormant domain-hash feature [I]:** this QNX 7.1 fs-qnx6 build also carries a separate cryptographic metadata-integrity path (mount-reachable; slogf strings "fs-qnx6: on-disk hash does not match calculated hash", gated by metadata-block byte[0x1ff]==2). The carved QRFS has sb[0x1ff]=0x00, so the path is not engaged for it; the hash algorithm was not identified (not needed — dormant).

## 2. Raw-patch mechanics: planting `qnx_debug_base.sh` (3 + 3 writes) [V layout]

Hook recap [V]: hv `scripts/qnxapp-start.sh` runs at boot as root on the QNX/hv host and executes `QNXDBG_FILE1=/mnt2/qnx_debug_early.sh` and `QNXDBG_FILE2=/mnt2/qnx_debug_base.sh`, each under `if [ -e … ]` "For module debug". `/mnt2` is the QRFS mounted read-only (`mount -tqnx6 -r /dev/hda6 /mnt2`); the Linux guest has no qnx6fs driver, so planting the hook means a raw-sector patch of the qnx6 image.

Mapped layout of `NAVIQRFS/QNX_rfs.img` (all offsets verified by a full fs walk):

| Structure | Location | Details |
|---|---|---|
| Superblock | img 0x2000 | magic 0x68191122; checksum @0x2004; num_inodes 19,200; free_inodes 19,169; num_blocks 153,596; free_blocks 125,553 |
| Block bitmap | img 0x3000 | 1 bit/block; fs densely packed: first free block = 28,043 (0x6d8b) → img 0x6d8e000 |
| Inode file | via root node @0x2048 | 19,200 × 128 B slots; slots 1–31 used; **slot 32 (inode #32) first free, img 0x9f80, all-zero** |
| Root directory | inode #1, data block 0x4bc → img 0x4bf000 | 128 × 32 B dirent slots, 13 used, **115 free; first free slot index 13 → img 0x4bf1a0** |
| Template inode | inode #30 (`.qnx_rfs_ver`) @ img 0x9e80 | known-good 128 B small-file inode to clone |

`qnx_debug_base.sh` is 17 chars, within the 27-char inline dirent name limit — no long-filename record needed.

**Minimum for the file to be visible and executable on a read-only mount (3 writes):**

1. **Directory entry** @ img 0x4bf1a0 (32 B): `ino = 0x20`, `de_size = 0x11` (17), name `"qnx_debug_base.sh"` @ +5, rest zero.
2. **Inode #32** @ img 0x9f80 (128 B): clone inode #30 as a template; set size = script length, uid/gid, timestamps, mode 0x81ed (0o100755 — the hook runs the file directly, so it must be executable and start with `#!/bin/sh`), bptr0 = 0x6d8b, levels = 0.
3. **Content** @ img 0x6d8e000: the script text at the start of the first free block.

**For full fs consistency (survives `chkqnx6fs` or an rw remount — 3 more writes):**

4. Bitmap byte @ img 0x3db1 |= 0x08 (block 28,043 → used).
5. free_blocks @0x2040: 125,553 → 125,552; free_inodes @0x2038: 19,169 → 19,168.
6. Superblock checksum @0x2004 recomputed per §1 — in **both** copies (primary img 0x2000, alternate img 0x257ff000).

**Delivery is the real gate, not the format [I]:** the patch must land on the *active* QRFS slot (`/mnt2` defaults to hda6; the Linux guest's `/dev/vdi` is hda7, the inactive slot, flipped by the hv's own repro flow), and guest writes to that device are only sanctioned during updates (`chg_perm_blockdev.sh` grants group-`repro` rw). Realistic carriers: root in the Linux guest writing `/dev/vdi` (takes effect after a QNX-side update flips the active slot), or an update-mediated write — the updater pathway by another name.

## 3. QRFS write-gate table — every gate on a patched `QNX_rfs.img` is CRC-32 [V]

| Gate | Covers QRFS? | Algorithm | Status |
|---|---|---|---|
| Package: HASHLISTEX.DAT CRC (Linux `soft_vup`) | yes | zlib CRC-32 over whole image | reproduced: stored 0xbd781da2 == zlib crc32 of `QNX_rfs.img` [V] |
| Package: RSA `.sign` verify (`soft_vup`) | **no** — `.sign` exists only for bzImage + linux.config_1..6 | RSA-2048/SHA-256 | [V] |
| Flash: QMVUP protocol (`qnx_soft_vup`) | yes | CRC-32 (`"crc32"` JSON field) | [V] |
| Flash: `hv_soft_vup` `.hash` sidecar | no — hv staging set only | 4-byte big-endian zlib CRC-32 | [V] |
| Mount: fs-qnx6 superblock checksum | yes, mandatory on primary copy | §1 (both copies) | [V] |
| Boot: hv guest RSA gate | no — bzImage/linux.config only, and sampled | RSA-2048/SHA-256 | see `docs/updater/2026-12-17-qnx-boot-verification.md` §2 |
| Boot: procnto / IFS images | integrity only (IFS header additive checksum) | — | [V] |

**Bottom line [I]:** a patched `QNX_rfs.img` must satisfy three CRC-32 gates (package HASHLISTEX, QMVUP protocol, fs superblock — the last in both copies, plus bitmap/free-count consistency for chkqnx6fs/rw mounts). All are fully specified and offline-reproducible; **no signature gate covers any QNX image.** Shipping the QRFS byte-identical (or dropping the NAVIQRFS group) avoids all of it and remains the lower-risk option. This documents design completeness only — the project boundary that QNX slots are never written is unchanged.

Cross-references: `docs/updater/2026-12-16-updater-gates-and-dump-pkg.md` (package gates RE), `docs/updater/2026-12-17-crossflash-us-eu-preflight.md` (the dump/cross-flash flow any QRFS write would ride on).
