# Cross-flash US→EU pre-flight (US v14 package on a `TG7CMM130-680` unit)

**Context:** the next scheduled bench test is the full flash dump of the reference EU unit (`TG7CMM130-680`, v11-generation), and the plan after that is to flash US-market firmware (`TG1CMM`, v14) onto it. This note answers, before touching hardware: **does the stock US package pass the updater gates on the EU unit?** Gate logic per the RE of `soft_vup` v13 (`docs/updater/2026-12-16-updater-gates-and-dump-pkg.md` §1).

## Gate simulation [V, 2026-12-17]

Unit ASSY: `TG7CMM130-680`. Package: `gr86_rb_update_2025_GR86_HU_A_14.zip` (`Version14(RC2404)_Tx1CMM16x-x8x_r1`, `REPRO_MNG.csv`, 115 rows).

| Gate | Result |
|---|---|
| **ASSY match** (§1.1: wildcard `*`, prefix match, field ≥ assy length) | **REJECTED — 0 matches.** No row of the US CSV covers `TG7CMM*`. Stock package = clean rejection (`"MNG.csv file assy id not exist"`). **(Premise wrong — corrected in the note below.)** |
| **Version / anti-rollback** (§1.3: compare offsets 6..12 = last 7 chars, prefix irrelevant) | **PASSES.** `160-980` (US v14) > `130-680` (EU unit) → accepted as an upgrade. |
| **Package presence** (§1.2: `ALLUPD-NAVI.pkg` inside the folder the matched row points to) | N/A until a row matches — but we control the CSV, so this gate is ours. |

**Correction (2026-12-17, CSV re-verified against the US v14 zip) [V]:** the "0 matches" premise above is wrong. The US v14 `REPRO_MNG.csv` (SHA-256 `985bff458ae049b883b4378825cebf8c61c215d73d4958483930983a91d6629e` — same file as the catalog's v14 entry) contains **four rows covering the EU reference unit's assy family**: `468700481*` / `468700485*` / `468700489*` / `468700490*` → `TG7CMM`. The stock package's real blocker is the **missing payload folder**: no zip ships `MSOC/TG7CMM/` (official-zips analysis §3.3), and the updater only looks for `ALLUPD-NAVI.pkg` in the folder the matched row points to (gates doc §1.2 — the folder name is never family-checked). The cross-flash CSV edit is therefore a **one-field change** — the MSOC column of the matching row, `TG7CMM` → `TG1CMM` — not a synthetic added row. The gate outcome is unchanged: a custom package is still required, the gates are still not the blocker, and **everything after install is.**

**Consequence:** a cross-flash is **not possible with the stock US package** — it requires a **custom package** (add a `TG7CMM130-680*` row to `REPRO_MNG.csv` pointing at the `TG1CMM` payload folder — row mechanism superseded by the Correction above: one-field MSOC edit of the existing `468700490*` row), i.e. exactly the machinery already built for the dump package. The gates are therefore not the blocker; **everything after install is.**

## Post-install risk checklist (pending the real dump diff)

Once the EU unit is dumped, diff its flash against the US package payloads — these are the cross-market deltas that can break:

- [ ] **Vehicle parameters (STC confirm)**: EU vs US parameter sets; a failed confirm disables services (libcanrcv `CANLIB_cb_vehicle_parameter_confirm` path).
- [ ] **Cluster link (MET)**: `METER DATA` / data_ids 0–15 vocabulary and `MeterEcuSoftwareVersion` handshake — does a US HU talk to the EU cluster?
- [ ] **Tuner/radio**: DAB (EU) vs SXM/HD (US) — band plans, `XM DATA`, antenna config.
- [ ] **Units/language defaults**, TPMS, speed units (mph vs km/h defaults).
- [x] **CAN set — US leg answered (2026-12-17) [V]**: the US v14 `libcanrcv.so` (72,024 B, from US v14 `early.ifs`) static 21-entry CAN-ID table sits at the **same offset 0xaae0** as the published v11 RE (`docs/can/2026-12-16-vehicle-data-app-feasibility.md` §10.3) and is **byte-identical in set and order** (21 u32: `0x040 0x048 0x138 0x139 0x241 0x228 0x321 0x322 0x323 0x325 0x328 0x32b 0x345 0x34a 0x390 0x393 0x3ac 0x6fc 0x39a 0x651 0x68d`) — US v11 ↔ US v14 stable. The EU leg stays open [GAP]: no EU `TG7CMM` payload exists in any public package to diff against (original question below).
  - Original question: does the US firmware register the same 21 RX IDs (the comparison table is from EU `TG7CMM` v11)? A static-table diff of `libcanrcv.so` US vs EU answers this cheaply.




## v8 after the third external review (2026-12-17, bench "fable" simulation)

A third reviewer ran a narrative scenario simulation of the whole bench flow against v7. Verdict: **backup-only GO (conditional), flash session NO-GO** — three structural reasons, all fixed in **`hmvup_v8.sh`** (built & packaged, `validate_pkg_v2.py --hmvup hmvup_v8.sh` → 57/57 PASS):

1. **The 3900 MiB cap was a structural flash-blocker** (partitions ≥ cap → SKIP → `DUMP_OK=0` on a tens-of-GB eMMC, tempting to weaken the gate). v8 **dumps big partitions in chunks** (`dd skip=/count=`, files `hdaN.cK.img`, reassembled off-bench) instead of skipping them; `SKIPBIG` no longer exists. Chunk loop ends on a partial (>0 < cap) or empty-after-full chunk; a zero-byte *first* chunk is an ERROR (fail closed). Budget is checked **per chunk**.
2. **The armed session destroyed the verified backup** (same `HMVUP_DUMP/` dir, prior images deleted first). v8 uses a **per-session directory** (`HMVUP_DUMP/run_<pid>`) and never touches previous sessions — the flash session's fresh dump no longer overwrites the off-bench-verified backup.
3. **Arming was read hours before the flash and was persistent.** v8 re-verifies `FLASH_ARMED` **after the dump**, requires a **one-shot marker** (`ARMED_USED.TXT`, 8.3-safe, written on the destination at arm time — one flash per destination volume, reset off-bench), checks the updater binary is executable before launching, and appends an on-disk **CORRECTION** to `RESULT.txt` if the destination `umount` fails after writing (v7 left the file claiming `DUMP_OK=1` while memory said 0). Cosmetic: log banner now matches the version.

**Dry-run note:** a no-destination dry run leaves no evidence (log lives in memory; nothing is written without a destination). The useful inventory run is therefore the *first backup-only session WITH destination and WITHOUT `FLASH_ARMED`* — it yields `dev_list.txt`/`fdisk.txt`/`mount.txt` and the real node names, with zero flash risk.

**Bench checklist from the simulation (script for the first sessions)** — environment: real eMMC/USB node names vs `/dev/hda`+`hdaN`; `mount` output format; `ls -l` size field & >2 GiB LFS; `date +%s`; `sync`/`waitfor`/`fdisk` existence and `sync` rc; `dd` rc under ENOSPC (tiny destination on purpose) and mid-dump unplug; `records in/out` vs real partition sizes. Updater/unit: screen behavior during the hook and after an `exit 0` with no flasher; watchdog/timeout on the hook; whether the unit relaunches the update on its own when rebooted with the stick inserted; other package groups flashing on their own; 4 h power endurance on the bench; whether the automounter takes the destination (the `DEST_EXISTING=1` path, which does not unmount). Sizing: per-partition sizes vs the cap, total vs the budget, sustained read+write throughput. Before any `FLASH_ARMED` exists: backup copied off-bench with hashes and inspected, full restore rehearsed end-to-end on a sacrificial unit, and the first thing to do after any flash failure is **pull the destination stick before re-powering** (a re-entry would overwrite the only backup).

## v7 after two external design reviews (2026-12-17, second round)

Both reviewers re-audited after v6 and returned **NO-GO (very close to GO)** with converging fix lists; all items were applied in **`hmvup_v7.sh`** (built & packaged, `validate_pkg_v2.py --hmvup hmvup_v7.sh` → 57/57 PASS):

1. **The `ARMED`-without-destination hole is closed**: flash requires **`ARMED=1` AND `DUMP_OK=1` in the same session** — the flash session carries the destination USB too and re-dumps before flashing; there is no path that launches the flasher without a validated dump present.
2. **Sentinels are re-verified immediately after each mount/remount and *before* `dir_writable`** (v6 could touch `.hmvup_wtest` on the wrong volume after a re-enumeration).
3. **`RESULT.txt` write is hard-failed**: `echo` rc checked + non-empty (`-s`) + `sync` + `mv` rc checked, no `|| true` on the critical path; any failure forces `DUMP_OK=0`. Decision and Phase-3 action are logged **before** unmounting.
4. **`DEST_LOST` flag**: a mid-dump loss of the destination sentinel stops writing anything further to the target (no orphan files in `/tmp`, no blocked `rmdir`).
5. **Per-run output hygiene**: previous run's `hda*.img` / `dd_*.log` / `RESULT.*` are removed before dumping (no mixed images, no stale-`RESULT.txt` confusion); `mkdir` of the output dir failing aborts instead of falling back to the volume root.
6. **`umount` of the destination is return-code checked** — a failed unmount (deferred write-cache error) zeroes `DUMP_OK` and blocks flashing.
7. **`fsize()` no longer falls back to `wc -c`** (which would re-read a 3.9 GiB file over ~32 min at the measured throughput); `ls -l` failing or overflowing returns empty → treated as ERROR (fail closed).
8. Budget margin raised to 2400 s (2 MB/s decimal → 2045 s worst case per capped partition).

Documented **bench-verifiable uncertainties** (both reviewers flag them; the dry-run settles them): QNX `date +%s` support, `ls -l` field 5 format / >2 GiB LFS, `dd` return codes on short reads, real eMMC node naming (`hda` vs `hd0tNN`), `mount -u -o rw` on `fs-dos`, LFN (8.3) support for the sentinel names, `exit 0` semantics of the update orchestrator, and whether the flasher survives with the media unmounted. Known accepted limits: partitions mounted RW during the dump are captured crash-consistent only; hardware boot partitions (boot0/RPMB) are outside `/dev/hda`; no per-`dd` timeout exists in stock QNX (budget is checked between partitions).

## v6 after external design review (2026-12-17) — NO-GO fixes

An external design review of the v5 hook (generic embedded-update framing) returned **NO-GO** with a minimal fix list. Findings verified against the script on disk, then fixed in **`hmvup_v6.sh`** (built & packaged, `validate_pkg_v2.py --hmvup hmvup_v6.sh` → 57/57 PASS):

1. **v5 launched the flasher with a failed backup** (critical, false positive): `RESULT.txt` was written unconditionally at the end of the dump phase, so a wrong eMMC node name or every `dd` failing still counted as "backup taken". v6: `DUMP_OK` requires partition-table OK **with verified size**, `OK_COUNT > 0`, `ERR_COUNT == 0`, `SKIP(time) == 0`, and `RESULT` written atomically (`RESULT.tmp` → `mv`, no `|| true` on the final write); stale `RESULT.txt` from previous runs is removed first.
2. **v5 dump-or-die never fired when the script mounted the destination itself** (order bug): the cleanup loop unmounted and rmdir'd the destination *before* the Phase-3 check, so `RESULT.txt` was gone when checked. v6: decision is evaluated **before** unmounting; logs written before unmount.
3. **`fsize()` fallback was dead** (`set --` clobbered `$1` → `wc -c` read garbage → returned 0 → truncated file passed the cap check as `OK`). v6: copies `$1` first; empty/zero size is an **ERROR** (fail closed).
4. **Backup and flash are now decoupled**: v6 is **backup-only by default** — the flasher is launched only if a `FLASH_ARMED` sentinel exists on the update media (deliberately placed for the flash session), and if a destination was present in that session the dump must also be `OK`. The backup session ends without flashing (updater screen hangs → power-cycle; unit keeps its firmware).
5. Sentinel files are re-verified after the RW remount and **before each `dd`** (hot-unplug of the destination aborts the dump instead of writing into `/tmp`); each `dd`'s stderr is captured per-partition (`dd_hdaN.log`) to audit short reads.
6. Budget: start margin raised to 2000 s (a capped partition takes ~1950 s at the measured ~2 MB/s); if `date +%s` doesn't work on target, it is **logged** (`TIME=UNKNOWN`) instead of silently disabling the budget.

Bench protocol consequence: **session 2 (backup) ends with the power-cycle and NO flash**; verification + copies happen off-bench; session 3 is the armed flash session. The dry-run abort test (step 1) doubles as validation of the backup-only path.

## The dump mechanism and why this pre-flight changed (2026-12-17, v5)

**Correction of an earlier draft of this note:** the flash dump cannot be a separate session from the cross-flash. The dump rides **on** the update flow: our package replaces `hmvup.sh` (the hook the updater runs before flashing) with `hmvup_v4.sh`/`hmvup_v5.sh` (`~/fw-intake/dump-pkg-v2/`), which probes the USB nodes, mounts the **destination volume** (marked `DUMP_TARGET.txt`), dumps the eMMC (`/dev/hda1..31`, 1 MiB blocks, per-partition cap 3900 MiB) to it, and **then always launched** `/usr/bin/hv_soft_vup &` — the official flasher. The flash of the US v14 payload is part of the same session by design (v2–v4 invariant).

Consequences and the v5 changes (`hmvup_v5.sh`, built & packaged):

- **"US without dump" was a real failure mode**: if the destination volume is not mounted/writable at probe time, v4 logs `dump mode = NONE`, dumps **nothing**, and still flashes. v5 turns this into **dump-or-die**: `hv_soft_vup` is only launched if the dump was taken (`WRITE_DIR` non-empty + `RESULT.txt` written). No dump → **abort before any flash write** → the unit keeps its original firmware; the updater screen hangs (power-cycle out; update mode is a manually-invoked screen, nothing is pending).
- **Dump budget was unrealistic**: v4 allowed 600 s for **all** partitions together. Measured USB throughput on this unit is ~2 MB/s (DLT export ≈ 1.2 GB ≈ 10 min), so 600 s covers ~1.2 GB total and would skip most of the eMMC. v5: **14400 s (4 h)** global, plus a 60 s start margin per partition (no `dd` left half-done by an exhausted budget).
- **Abort semantics** (what the owner asked): the abort point is **before** the flasher runs — zero partition writes. Open questions to close on the bench: (a) what the updater screen does with `exit 0` and no flasher (hang vs "completed" — either harmless), (b) whether the updater pre-writes anything persistent before the hook (not expected — flasher runs after). The **dry-run abort test** below settles both.

## Bench protocol (order matters)

1. **Dry-run of the abort** (no destination volume connected): v5 aborts → observe screen hang → power-cycle → normal boot → update screen re-enterable → unit still reports its original version. Validates dump-or-die end to end at zero risk.
2. **Real dump session**: destination volume connected (and pre-verified writable, with `DUMP_TARGET.txt`, sized ≥ the partitions to take — check the cap: partitions > 3900 MiB are skipped). After the session: read `RESULT.txt`/`hmvup.log` **in hot**, then checksum + loop-mount the dump images before calling it good. Two copies, off the bench machine.
   - The dump completes **before** `hv_soft_vup` starts, so a flash failure does not destroy the dump — but note the flash to US v14 happens in this same session.
3. Validate the gates of the cross-flash package in the updater RE harness (§1 above).
4. Restore path verified before anything goes near the car; keep CONTRIBUTING's rule: never accept an install on the car with anything but a verified official GR86 package.