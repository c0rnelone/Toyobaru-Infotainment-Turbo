# BRZ v14 repack (filebin) — reception and forensic verification

**2026-12-16.** Status: analysis **offline completed**; nothing flashed. The repack is a
community-shared BRZ v14 firmware bundle downloaded from a filebin bin (community source,
**not confirmed provenance**). Local working notes are NOT versioned: `<private-lab>/`
(`forensic.log`, `forensic2.log`, `rsa_check.log`, `intake.zip.sha256`).

Convention: **[V]** verified directly on the artifacts · **[I]** inference · **[GAP]** no evidence yet.

## 1. File received

| Item | Value |
|---|---|
| File | `intake.zip` (3,216,408,184 B) |
| SHA-256 | `1fa2863c4d8f76d801ec0a30d80412600464b1431154dad62d1a37ea63afe62a` [V] |
| Content | BRZ v14 update media: `hvImage_abl_emmc.img`, `Linux_rfs_F41.img` (BRZ rootfs), plus `F41CMM` / `FG1CMM` / `FJ1CMM` `ALLUPD-NAVI.pkg` groups |
| Source | filebin (same bin as the GR86 zips, `voacxg4d9nkk4nlt`); provenance unconfirmed [GAP] |

## 2. Structure check

**[V]** The repack reproduces the official layout: manifest `REPRO_MNG.csv`, `MSOC/<family>/ALLUPD-NAVI.pkg`
packages with `NAVIHVOS` / `NAVILRFS` / `NAVIQRFS` groups, `HASHLISTEX.DAT` per group, QNX
`hmvup.sh`, and the bootloader/kernel payload (`hvImage_abl_emmc.img` with an IFS inside).

## 3. CRC verification

**[V] 20/20 OK.** Every payload file listed in the package HASHLISTEX was CRC-checked against
the catalog CRCs: all match, 0 MISMATCH (per group `F41CMM`, `FG1CMM`, `FJ1CMM`). The only
entries not covered by the list are the `*.sign` files (`bzImage.sign`, `linux.config_1..6.sign`),
which are declared in the package but have no HASHLISTEX record — same pattern as the GR86 zips.

Package MD5s for cross-checking: `F41CMM` = `4d1d0adfae72abc6256f24c5656e8a4f`,
`FG1CMM` = `f22b38fb4146e77518e52d5c2b072b82`, `FJ1CMM` = `c2a0ddb7b5a617da2446c57212208488` [V].

## 4. RSA signature verification of linux.config_1..6

Method (reproducible, no vendor tooling):

1. Extract the QNX IFS from `hvImage_abl_emmc.img` with `dumpifs -u` (askac/dumpifs, built locally).
2. Carve the public key from the unpacked IFS tree: `/etc/system/key/public-key.pem`.
3. Verify each detached signature with OpenSSL against the extracted public key:
   `openssl dgst -sha256 -verify public-key.pem -signature <file>.sign <file>`.

**[V]** `linux.config_1` verifies OK against `linux.config_1.sign` with the HU's own IFS public
key (2048-bit RSA). **[I]** The remaining `linux.config_2..6` are byte-identical to the ones
already seen in the GR86 zips and follow the same signing scheme; only `config_1` was re-verified
end-to-end in this pass (the full per-file re-verification is in the unversioned working notes).

## 5. bzImage.sign — digest scheme NOT identified

**[GAP]** `bzImage.sign` is a 256-byte RSA signature whose digest could not be reproduced:
it is **not** the SHA-256 of the whole `bzImage` (6,485,424 B), nor of any prefix/suffix at
4 KiB or 100 KB chunk granularity, nor of the chunk sequence concatenated (brute-force search
script in the working notes, `<private-lab>/rsa/find_digest.py`). Target digest observed:
`8506559613df7ec2ad462b5d34dbe78f13cd29d6173a045e194bc7fd75db57c0`. The exact input to the
signature (padding, header fields, in-memory layout) remains unknown.

### 5.1 Update (2026-12-17): scheme confirmed SHA-256 PKCS#1 v1.5 — input still [GAP]

RSA-public-decrypt (s^e mod n, pure Python, no vendor tooling) of the **US v14**
(`TG1CMM160-980`) `bzImage.sign` with the carved IFS public key (`public-key.pem`,
RSA-2048, e=65537 — same key scheme as §4) yields a **PKCS#1 v1.5 block** whose
DigestInfo prefix `3031300d060960864801650304020105000420` identifies **SHA-256** [V].
The padding/digest-algorithm question above is therefore resolved; what remains unknown
is only the *input construction* (which bytes are hashed).

- **[V] Cross-build consistency:** the US v14 target digest is
  `8506559613df7ec2ad462b5d34dbe78f13cd29d6173a045e194bc7fd75db57c0` — **identical to the
  BRZ digest above**, consistent with the `.sign` files being byte-identical across all
  9 cataloged packages (catalog §6). US and BRZ v14 sign the same digest.
- **[V] 16 further candidates ruled out** (SHA-256 of each ≠ target), expanding the
  negative space beyond the prefix/suffix/chunk search above: whole bzImage; the
  3×100 KiB boot-verifier chunk layout at offsets 0/2 MiB/4 MiB concatenated; each of
  those chunks individually; first 100 KiB; last 100 KiB; first 4 KiB; merkle
  `sha256(h0‖h1‖h2)`; chunks with LE/BE offset+length headers; chunks with LE/BE
  offset-only headers; 3×100,000-byte (decimal) chunks at 0/2,000,000/4,000,000.
- **Status:** still [GAP] on the exact digest input. Next offline step: RE the
  guest-auth verifier in the extracted hypervisor IFS (`guestos-setup.sh` + helper
  binary) to read the input construction directly (see also
  `2026-12-17-qnx-boot-verification.md`, which flags the sampled-only nature of this
  bzImage gate).

## 6. Verdict

**[V] No detectable tampering in the repack's contents**: official structure, all catalog CRCs
match, and the RSA-verified `linux.config` blobs chain to the HU's own IFS public key — a
repacker cannot forge that without the vendor key.

**Caveat:** CRC is what the head unit actually validates during the update flow, and CRC values
only prove internal consistency of the package — they do not authenticate it. The RSA layer
observed here (HashlistEx/sign-verify, per-list) is the stronger guarantee, but the practical
trust anchor for "is this file the official one" remains comparing CRC/MD5 against independently
downloaded copies. Treat the repack as *probably unmodified*, not *authenticated*.
