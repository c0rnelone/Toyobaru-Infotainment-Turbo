# HU software version matrix (community registry)

Living registry of the head-unit software versions actually seen on project
units — as opposed to the public TSB ladder. The hardware living doc links
here; add your unit with a PR (rules below).

## Row states
- `observed` — version read off the unit (System Information menu, photo, or DLT).
- `bench-tested` — the unit has been on a bench (dump / flash / verification session).
- `community-confirmed` — 2+ independent reads agree on the same configuration.

## Matrix

| State | Unit / year | Region | HU software | Nav · Audio | Tested by (date) | Evidence & notes |
|---|---|---|---|---|---|---|
| observed | GR86 2023 (reference unit) | Europe | `TG7CMM130-680` | NAVI · CLARION | project (2026-12-10) | System Information menu + DLT `/0/1/2/HCUSoft/DENSO/MSOC/TG7CMM130-680` |
| observed | GR86 (collaborator A) | unknown (Spanish UI) | `T41CMM121-870` (v10) | ? · ? | collaborator A (2026-12-15) | Photo of «Información del sistema» (System Information menu). Open: model year, country, nav presence |

## How to add a row (PR rules)
1. **What counts as evidence**: the exact software string from
   Navigation > Settings > Position and software version > software version
   (or the DLT path). Photos go into a GitHub issue/discussion and get linked
   from the row — this repo does not accept binaries (CONTRIBUTING §3).
2. **Privacy**: no VIN, no unit serials, no personal data (§3). Model/year and
   country-level information is fine.
3. **Bench results**: state what you tested and what happened, including if it
   went wrong (§6). Upgrade the row state (`observed` → `bench-tested`),
   do not duplicate rows.
4. One row per unit configuration; if two readers agree, mark
   `community-confirmed` and cite both.

## Why this matters
- The official USB ladder (T-SB-0110-24 Rev1, USA market) applies per market
  and per generation: the registry tells us which update applies to which real
  unit, and which unit is the best live test of the detection/flash path (e.g.
  the most update-behind unit known so far).
- Real assy/STC values from the field validate the cross-flash gate simulation
  (CSV matching, version gate) that so far only ran against the catalog corpus.

Related: [observed HU software versions](2026-12-15-observed-hu-software-versions.md)
(TSB mapping detail) · [hardware living doc](README.md).