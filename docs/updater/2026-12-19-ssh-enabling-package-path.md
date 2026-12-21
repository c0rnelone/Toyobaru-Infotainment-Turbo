# SSH-enabling offline update package — path, build, and the "unsuccessful" failure

**2026-12-19.** Distilled from four internal research reports (private, not versioned per CONTRIBUTING). The goal is a
minimal, offline-built partial USB update that enables private key-only SSH on the Linux guest, built
from verified official inputs and validated against the project's offline gates. Nothing here was
flashed to the physical unit; every hardware step is gated. Legend: `[V]` verified (cited artifact /
gate output) · `[I]` inference · `[GAP]` no hardware evidence.

> **Verification status (2026-12-21) — how far this has gone:** this is a **theoretical / offline path**.
> The package was built and validated against the project's offline gates only (container format, CRC,
> gate simulations, regression controls); **nothing was ever successfully flashed**. One hardware attempt
> was made with the superseded v1 stick: the unit detected it and then rejected it pre-flash ("unsuccessful",
> analysed below). The corrected v2 build carries the canonical fixes but **has not been hardware-tested**.
> In-car verification is pending: 9-digit ASSY read, detection-only test with DLT capture, verified backup +
> rehearsed restore, and the hardware-gated open items at the bottom of this note.
## The path and the rootfs diff

All files that gate `eth_debug`/SSH live in the Linux rootfs (`NAVILRFS/Linux_rfs.img`). A NAVILRFS-only
single-group package is rejected — the updater integrity check requires at least NAVIHVOS + NAVILRFS —
so the minimal accepted shape is a **2-group NAVIHVOS + NAVILRFS package (≈3.71 GB, fits FAT32)** with
every NAVIHVOS entry (including the stock 34-byte `hmvup.sh`) byte-identical to the official package.
The only modified payload is the one ext4 image, with five small edits: [V]

1. `usr/bin/judge_kenpro.sh`: final line `exit ${KENPRO_BIT}` → `exit 1` (gate always passes).
2. `etc/ssh/sshd_config`: `PermitEmptyPasswords no`, add `PasswordAuthentication no`, keep
   `PermitRootLogin no`.
3. `etc/shadow`: `adit-service` field `::` → `:*:` (set to `*`, **never** `!` — this OpenSSH 7.3p1
   refuses all login, including pubkey, for `!`-locked accounts).
4. new `home/adit-service/.ssh/authorized_keys` (owner key; dir 700 / file 600, uid/gid 6498).
5. `usr/etc/version/linux/msoc_ver`: version bump.

The `/etc/shells` concern is settled offline: the shipped `sshd` never consults `/etc/shells` and
`/bin/bash` exists and is executable, so an unlisted shell does not block login. HASHLISTEX is CRC-32
integrity only (not authentication); only `bzImage` + `linux.config_*` + `.sign` are RSA-verified and
stay byte-identical, so recomputing CRCs for the modified rootfs is sufficient — no key needed. Post
update, any USB-Ethernet dongle is renamed `eth_debug` = `192.168.3.55/24`; the laptop takes a free
`192.168.3.x` and connects `ssh -p 5657 adit-service@192.168.3.55` with the owner key, multiplexed over
one ControlMaster connection to defeat the 1/min SYN limit. The mod persists (rw ext4, no verity, hv
never checks the rootfs). Remaining blockers are hardware-procedural: unit ASSY read, detection-only
bench test, and a verified backup + restore rehearsal (the SOP's hard gate, currently unproven). [V]

## Current build — corrected package

The current build regenerates from the official package, targeting `TG1CMM160-980` (not a synthetic
version bump). [V]

- Final package `ALLUPD-NAVI-ssh-TG1CMM160-980.pkg`, 3,710,090,770 B, SHA-256 `a5f5eca5…4f6c6f3f`.
- Exactly two groups in canonical order `NAVIHVOS, NAVILRFS`, offsets `0x64,0xbf8`, header size `0xd74`,
  no stale offset word or gap, contiguous payload to EOF. [V]
- Every NAVIHVOS descriptor/payload/signature/HASHLISTEX byte and the stock `hmvup.sh` are byte-identical
  to the official package; only the NAVILRFS `Linux_rfs.img` payload and its self-excluding HASHLISTEX
  CRC record changed. Rootfs diff is exactly the five functional edits; baseline and post-edit
  `e2fsck -fn` both clean. [V]
- Offline validation: `validate_pkg.py` PASS; `gate_sim.py` ALL GATES PASS for installed
  `TG1CMM160-770` with both candidate ASSYs; regression suite 8/8 (all negative controls reject);
  read-only Toyobaru verifier `18 OK / 1 SENTINEL / 0 MISMATCH / 2 NO_RECORD` → PASS. [V]
- `[GAP]` offline validation cannot prove the real unit will accept, install, boot, or expose SSH; no
  hardware test was performed.

## v1 record — superseded

The v1 build (`ALLUPD-NAVI-ssh-TG1CMM161-980.pkg`, 3,710,090,774 B) applied the same five-edit diff but
used a **synthetic `TG1CMM161-980`** version and was derived from a v1 image. **Superseded by v2**,
which regenerates from the official package and keeps the official `TG1CMM160-980` target; v1 is
retained as the prior record only. v1 passed the gate simulations it was checked against but carries
the noncanonical container traits localized below. [V]

## Why the hardware attempt failed "unsuccessful"

On the one hardware attempt the final stick was detected; after OK the UI showed **"unsuccessful"
immediately**, with no percentage and no reboot. The timing rules out failure during the 3.67 GB write,
slot switch, or reboot — the failure is in the post-OK, pre-flash path (candidate/version aggregation,
`PGVERCHK.DAT`, AUDIO DSP prep, or early signature setup). [V/I] Key findings:

- Two concrete noncanonical container divergences in the v1 package that `gate_sim.py` does not test:
  groups ordered `NAVILRFS, NAVIHVOS` (Toyobaru's builder/validator require `NAVIHVOS, NAVILRFS`), and a
  stale third-group offset word `0x00000360` left between the two-entry offset table and the first
  descriptor. Detection proves the initial parser tolerated these bytes; nothing proves every post-OK
  consumer does. [V]
- The synthetic `TG1CMM161-980` target was unnecessary — official `TG1CMM160-980` already upgrades
  installed `TG1CMM160-770`. [V]
- The MSOC-only stick was not detected; adding byte-identical `AUDIO/02` (same-version DSP `02.27.09`)
  made the prompt appear — pointing at MSOC routing/acceptance rather than a mandatory AUDIO folder. [I]
- Ranked corrections before any re-attempt: rebuild canonical (`NAVIHVOS, NAVILRFS`, offsets
  `0x64/0xbf8`, header `0xd74`, no stale word), use official `TG1CMM160-980`, stage MSOC + official CSV
  only, and **do not re-attempt without DLT/log capture** — the current artifacts cannot distinguish
  routing, AUDIO, integrated-version, and signature-setup failures. The v2 build above implements the
  canonical/official-version corrections. [V]

## Hardware-gated open items

Unit 9-digit ASSY read; detection-only test (expect "update detected / Press OK" + DLT
`package_version:TG1CMM160-980`, do not press OK); verified eMMC backup + rehearsed restore (no
automatic slot rollback exists above the ABL); post-OK chain (PGVERCHK, sign_verify, RPRC flash, slot
switch) never observed on hardware; DLT capture readiness. All `[GAP]`.
