# GR86 official update ZIPs v11–v14 — independent CRC verification and catalog corrections

**2026-12-16.** Status: analysis **offline completed**; nothing flashed. Companion to
`2026-12-16-gr86-hu-a11-a14-catalog.md` (855ac63, Christian): this is an **independent
re-verification** of the same four ZIPs plus **corrections** to that catalog. Working notes are
NOT versioned: `<private-lab>/` (`gr86_rb_update_*.zip.sha256`, `phase1.log`, `phase2.log`,
`phase2b.log`, `gr86_phase1.py`…`gr86_phase2b.py`).

Convention: **[V]** verified directly · **[I]** inference · **[GAP]** no evidence yet.

## 1. Files analyzed

| v | ZIP | SHA-256 |
|---|---|---|
| v11 | `rb_update_2022_GR86_HU_A_11.zip` | `41704ecb6c53a9db4c62d051a3dd930b063dd9a6af1229d4d4948c3ebda568c6` |
| v12 | `rb_update_2023_GR86_HU_A_12.zip` | `7cfd16d7af7e872416cc31323b55056126153929c317337ff64acf2b0d34fe5a` |
| v13 | `rb_update_2024_GR86_HU_A_13.zip` | `c7ad97c5cad33b7dffd84ad0d7607a1fa1eddcfd8077665b87148323d5738f15` |
| v14 | `rb_update_2025_GR86_HU_A_14.zip` | `bc4ddee1bff7a37d3a8d1c6ce2fb754bb2eea20ad7e15ffc59f5bcf32a3058aa` |

Source: filebin bin `voacxg4d9nkk4nlt` (same as the catalog). **[V]** All four SHA-256s match.

## 2. CRC verification — catalog CONFIRMED

**[V] 171 OK / 0 MISMATCH**, in **both** analyses (the catalog's 855ac63 run and this
independent scan). The independent pass checked every member of every `ALLUPD-NAVI.pkg`
group (`NAVIHVOS`, `NAVILRFS`, `NAVIQRFS`) against the catalog CRCs across all 9 packages:
no discrepancy was found. The 9 `bzImage` entries with `ffffffff` sentinel CRC and the
27 self-referencing `HASHLISTEX.DAT` exclusions match the catalog's accounting exactly.

**Verdict:** the catalog's CRC layer is trustworthy and can be used as a reference set.

## 3. Corrections to the catalog (855ac63)

1. **Reference unit of the project.** The catalog lists the user's reference unit as
   `T47CMM122-080` (GR86 2022, v10 per the USA TSB). That is **not** this project's reference
   unit. The project reference unit is a **GR86 (Europe), HU software `TG7CMM130-680`**, read
   from the HU "System Information" menu and confirmed in DLT on 2026-12-10 — see
   `docs/hardware/2026-12-15-observed-hu-software-versions.md`. `T47CMM122-080` belongs to a different
   (2022MY, USA family) unit, not the one we build against.
2. **Cross-model identity of key payloads.** The BRZ v14 repack analyzed the same day
   (`docs/updater/2026-12-16-v14-brz-repack-forensics.md`) shares with the GR86 zips:
   - **[V]** `bzImage` MD5 identical **v13 = v14 = `62ca64da…`** — the kernel is frozen from
     v13 onward across both model lines.
   - **[V]** The CSV (`REPRO_MNG.csv`) is byte-identical **GR86 ↔ BRZ at v14**.
   - **[V]** `LOADING_ADP.KWI` (AUDIO/02) identical in **v11–v14 and BRZ**: MD5 `302093b1…`,
     SHA-256 `fc01945b611a7b09db7872deb4c5f1297f29467a6b7f51cc020704d6afac6aef`
     (186,404 B, `YAMAH` magic at +4). The catalog already noted it is identical across the 4
     GR86 zips; here it is extended to BRZ v14.
3. **CSV declares families without payloads.** **[V]** The CSV declares row `468700490*` →
   `MSOC = TG7CMM` with `AUDIO = 02` (matching the reference unit's assy), yet **no zip contains
   an `MSOC/TG7CMM/` folder** (nor `T47CMM`, as the catalog already flagged). The CSV↔payload
   mismatch is therefore not a v11-only quirk: it is structural — several assy rows point at
   families the media does not ship.

## 4. Impact

The corrected reference unit (`TG7CMM130-680`, v11) is below the v14 USB threshold
(`TG1CMM160-980`) and is the assy our packages must match (`468700490*`). No shipped zip
carries a `TG7CMM` payload folder, which keeps the "obtain a matching official base package"
problem open — see the closing note of `2026-12-15-observed-hu-software-versions.md`.
