# Cross-flash US→EU pre-flight (US v14 package on a `TG7CMM130-680` unit)

> **Review correction.** The v4–v8 session plans are superseded. The current hook only copies visible partitions, creates each session exclusively, ignores arming markers and cannot establish a recoverable backup. Independent coverage, device-side effects and restore remain open. Long filenames require target filesystem support. [Current behavior](../../tools/firmware/dump-pkg/README.md)

**Context:** the next scheduled bench test is the full flash dump of the reference EU unit (`TG7CMM130-680`, v11-generation), and the plan after that is to flash US-market firmware (`TG1CMM`, v14) onto it. This note answers, before touching hardware: **does the stock US package pass the updater gates on the EU unit?** Gate logic per the RE of `soft_vup` v13 (`docs/updater/2026-12-16-updater-gates-and-dump-pkg.md` §1).

## Gate simulation [V, 2026-12-17]

Unit ASSY: `TG7CMM130-680`. Package: `gr86_rb_update_2025_GR86_HU_A_14.zip` (`Version14(RC2404)_Tx1CMM16x-x8x_r1`, `REPRO_MNG.csv`, 115 rows).

| Gate | Result |
|---|---|
| **ASSY match** (§1.1: wildcard `*`, prefix match, field ≥ assy length) | **REJECTED — 0 matches.** No row of the US CSV covers `TG7CMM*`. Stock package = clean rejection (`"MNG.csv file assy id not exist"`). **(Premise wrong — corrected in the note below.)** |
| **Version / anti-rollback** (§1.3: compare offsets 6..12 = last 7 chars, prefix irrelevant) | **PASSES.** `160-980` (US v14) > `130-680` (EU unit) → accepted as an upgrade. |
| **Package presence** (§1.2: `ALLUPD-NAVI.pkg` inside the folder the matched row points to) | N/A until a row matches — but we control the CSV, so this gate is ours. |

**Correction (2026-12-17, CSV re-verified against the US v14 zip) [V]:** the "0 matches" premise above is wrong. The US v14 `REPRO_MNG.csv` (SHA-256 `985bff458ae049b883b4378825cebf8c61c215d73d4958483930983a91d6629e` — same file as the catalog's v14 entry) contains **four rows covering the EU reference unit's assy family**: `468700481*` / `468700485*` / `468700489*` / `468700490*` → `TG7CMM`. The stock package's real blocker is the **missing payload folder**: no zip ships `MSOC/TG7CMM/` (official-zips analysis §3.3), and the updater only looks for `ALLUPD-NAVI.pkg` in the folder the matched row points to (gates doc §1.2 — the folder name is never family-checked). The cross-flash CSV edit is therefore a **one-field change** — the MSOC column of the matching row, `TG7CMM` → `TG1CMM` — not a synthetic added row. The gate outcome is unchanged: a custom package is still required, the gates are still not the blocker, and **everything after install is.**

**Consequence.** The inspected US ZIP omits the EU-family payload directory. The recorded static comparisons do not demonstrate install, first boot or recovery on the EU reference unit.

## Post-install risk checklist (pending the real dump diff)

Once the EU unit is dumped, diff its flash against the US package payloads — these are the cross-market deltas that can break:

- [ ] **Vehicle parameters (STC confirm)**: EU vs US parameter sets; a failed confirm disables services (libcanrcv `CANLIB_cb_vehicle_parameter_confirm` path).
- [ ] **Cluster link (MET)**: `METER DATA` / data_ids 0–15 vocabulary and `MeterEcuSoftwareVersion` handshake — does a US HU talk to the EU cluster?
- [ ] **Tuner/radio**: DAB (EU) vs SXM/HD (US) — band plans, `XM DATA`, antenna config.
- [ ] **Units/language defaults**, TPMS, speed units (mph vs km/h defaults).
- [x] **CAN set — US leg answered (2026-12-17) [V]**: the US v14 `libcanrcv.so` (72,024 B, from US v14 `early.ifs`) static 21-entry CAN-ID table sits at the **same offset 0xaae0** as the published v11 RE (`docs/can/2026-12-16-vehicle-data-app-feasibility.md` §10.3) and is **byte-identical in set and order** (21 u32: `0x040 0x048 0x138 0x139 0x241 0x228 0x321 0x322 0x323 0x325 0x328 0x32b 0x345 0x34a 0x390 0x393 0x3ac 0x6fc 0x39a 0x651 0x68d`) — US v11 ↔ US v14 stable. The EU leg stays open [GAP]: no EU `TG7CMM` payload exists in any public package to diff against (original question below).
  - Original question: does the US firmware register the same 21 RX IDs (the comparison table is from EU `TG7CMM` v11)? A static-table diff of `libcanrcv.so` US vs EU answers this cheaply.




## Historical hook designs and remaining evidence

Versions v4–v8 experimented with a shared copy-and-flash session, arming markers, process-ID output paths and per-chunk time budgets. Those designs supplied simulated control-flow evidence. A successful copy of one visible partition could satisfy the historical success flag. The current hook finishes after collection and creates the output directory exclusively. `ARMED_USED.TXT` exceeds the eight-character basename limit of 8.3 filenames. See the [current partition-copy tool](../../tools/firmware/dump-pkg/README.md).

No hardware run in this study established the actual eMMC partition inventory, completeness of the copied bytes, snapshot consistency, updater side effects, behavior after loss of power or a successful restore. Local package checks and a result file cannot settle those questions.
