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

## Bench protocol (order matters)

1. **Full dump first** (the scheduled test) — this is the restore path; nothing flashes without it.
2. Build the custom cross-flash package (CSV row + US payload), validate gates in the updater RE harness.
3. Flash on the bench, capture boot DLT, compare registration map + services against the EU baseline.
4. Restore path verified (re-flash original dump image) before anything goes near the car.