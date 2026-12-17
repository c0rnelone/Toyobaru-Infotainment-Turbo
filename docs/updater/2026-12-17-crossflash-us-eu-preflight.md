# Cross-flash US→EU pre-flight (US v14 package on a `TG7CMM130-680` unit)

**Context:** the next scheduled bench test is the full flash dump of the reference EU unit (`TG7CMM130-680`, v11-generation), and the plan after that is to flash US-market firmware (`TG1CMM`, v14) onto it. This note answers, before touching hardware: **does the stock US package pass the updater gates on the EU unit?** Gate logic per the RE of `soft_vup` v13 (`docs/updater/2026-12-16-updater-gates-and-dump-pkg.md` §1).

## Gate simulation [V, 2026-12-17]

Unit ASSY: `TG7CMM130-680`. Package: `gr86_rb_update_2025_GR86_HU_A_14.zip` (`Version14(RC2404)_Tx1CMM16x-x8x_r1`, `REPRO_MNG.csv`, 115 rows).

| Gate | Result |
|---|---|
| **ASSY match** (§1.1: wildcard `*`, prefix match, field ≥ assy length) | **REJECTED — 0 matches.** No row of the US CSV covers `TG7CMM*`. Stock package = clean rejection (`"MNG.csv file assy id not exist"`). |
| **Version / anti-rollback** (§1.3: compare offsets 6..12 = last 7 chars, prefix irrelevant) | **PASSES.** `160-980` (US v14) > `130-680` (EU unit) → accepted as an upgrade. |
| **Package presence** (§1.2: `ALLUPD-NAVI.pkg` inside the folder the matched row points to) | N/A until a row matches — but we control the CSV, so this gate is ours. |

**Consequence:** a cross-flash is **not possible with the stock US package** — it requires a **custom package** (add a `TG7CMM130-680*` row to `REPRO_MNG.csv` pointing at the `TG1CMM` payload folder), i.e. exactly the machinery already built for the dump package. The gates are therefore not the blocker; **everything after install is.**

## Post-install risk checklist (pending the real dump diff)

Once the EU unit is dumped, diff its flash against the US package payloads — these are the cross-market deltas that can break:

- [ ] **Vehicle parameters (STC confirm)**: EU vs US parameter sets; a failed confirm disables services (libcanrcv `CANLIB_cb_vehicle_parameter_confirm` path).
- [ ] **Cluster link (MET)**: `METER DATA` / data_ids 0–15 vocabulary and `MeterEcuSoftwareVersion` handshake — does a US HU talk to the EU cluster?
- [ ] **Tuner/radio**: DAB (EU) vs SXM/HD (US) — band plans, `XM DATA`, antenna config.
- [ ] **Units/language defaults**, TPMS, speed units (mph vs km/h defaults).
- [ ] **CAN set**: does the US firmware register the same 21 RX IDs (our table is from EU `TG7CMM` v11)? A static-table diff of `libcanrcv.so` US vs EU answers this cheaply.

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