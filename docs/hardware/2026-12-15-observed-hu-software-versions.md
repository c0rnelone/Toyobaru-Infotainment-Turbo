# Head unit software versions observed on project units

**2026-12-15.** Registry of HU software versions actually read off units in the project
(collaborator photos / menus), as opposed to the public TSB ladder. Reference for deciding
which official Toyota update applies to which unit.

## Units known

| Unit | Market / region | HU software version | Toyota Multimedia version | How it was read | Date |
|------|-----------------|---------------------|---------------------------|-----------------|------|
| GR86 (reference unit) | Europe | `TG7CMM130-680` | v11-generation part (TG7 prefix) | HU "System Information" menu + confirmed in DLT (`/0/1/2/HCUSoft/DENSO/MSOC/TG7CMM130-680`) | 2026-12-10 |
| GR86 (collaborator unit A) | unknown (Spanish-language UI) | `T41CMM121-870` | **v10** | Photo of HU "Información del sistema" menu | 2026-12-15 |
| GR86 (project unit, owner) | USA (2023 MY) | `TG1CMM160-770` | **v14** | Physical-unit diagnostic export (System Information + DLT), 2026-12-19 | 2026-12-19 |

## Project unit — full identity read (2026-12-19)

The owner's own 2023 GR86 head unit was read directly from its diagnostic export (System
Information screen plus DLT members). This is the first installed-version reading from the
project's physical unit and closes the long-standing installed-version `[GAP]`. Source:
`.agents/reviews/CP1CCU-DREC-2026-12-19-review.md` (distilled from the `CP1CCU_DREC/20261219094211`
export; the raw DLT logs and coredumps are sensitive and are not committed).

| Field reported by the unit | Value |
|------|-------|
| System Information / MSOC software | `TG1CMM160-770` [V] |
| Package / Linux component | `TG1CMP160-770` / `TG1CML160-740` [V] |
| QNX / hypervisor component | `TG1CMX140-002` / `TG1CMH140-701` [V] |
| MSOC boot / vehicle CPU | `F11GMA072-281` / `F41CHV081-280` [V] |
| Center information display / touch config | `F41CHC060-580` / `0006` [V] |
| Audio DSP / radio software | `02.27.09` / `06.00.15` [V] |
| SXM | `0B.2E.00` [V] |
| Denso product number | `86201CC660` [V] |
| Ten-digit assembly number | `4687004785` [V] |
| HMI profile | grade **2** / destination **1** / car type **8** [V] |

**v14, but not the USB build.** Toyota T-SB-0110-24 Rev1 lists the OTA transition v13 (`TG1CMM150-770`)
→ v14 (`TG1CMM160-770`) in Table 2, and the USB v14 build as `TG1CMM160-980` in Table 1. The
installed `TG1CMM160-770` matches the OTA target, not the USB package; the export does not establish
how the unit received it. [I]

**Relationship to the `-980` analysis (preserve, do not overwrite).** The git docs analyse the
official USB package `TG1CMM160-980` (updater gates, image forensics, Ethernet interfaces). The
physical unit runs `TG1CMM160-770`. These are different builds of the same v14 family, not a
contradiction: `-980` is the USB package the project holds and dissects; `-770` is what is installed
on the owner's unit. Any package built for this unit must gate against installed `TG1CMM160-770`
while the `-980` package analysis stays valid as the source of the base image.

**HMI profile vs the VM fixture.** The physical unit reports grade 2 / dest 1 / car type 8; the VM
emulator fixture used grade 3 / dest 1 / car type 7. Both car types select the Director four-column
home layout, but the numeric grade/car type are firmware identifiers whose retail trim names are not
given by the logs.

## Mapping against T-SB-0110-24 Rev1 (USA market, MY2022–2025)

Thresholds in the bulletin (Table 1, USB → v14; Table 2, OTA ladder):

- MY2022 row: USB update applies when software `< T41CMM162-480`
- MY2023–2024 row: `< TG1CMM160-980`
- MY2025 row: `< TJ1CMM040-480`
- OTA to v14 requires the unit to be already on v13.

| Unit | Below the v14 USB threshold? | Notes |
|------|------------------------------|-------|
| `TG7CMM130-680` (reference, EU) | Yes — `< TG1CMM160-980` | EU market unit: the USA bulletin does not apply as-is, and the HU offers no update over OTA. Same software generation as the USA `TG1CMM130-680` (v11, 2023MY). |
| `T41CMM121-870` (collaborator A) | Yes — `< T41CMM162-480` | This is the exact **v10 → v12 OTA** pair for 2022MY in Table 2, so a v10 unit at the current OTA level. Any version can go to v14 by USB per the Rev1 introduction, so this is the most update-behind unit we know of. |

## Open questions for collaborator A

1. Model year and country of registration (the `T41` prefix matches the USA/2022MY part family
   used by the bulletin; a EU-registered car is not covered by this TSB even if the number matches).
2. Whether the unit has navigation (the reference EU unit is NAVI + CLARION).

## Why this matters

The bottleneck for custom firmware is still obtaining an official GR86 base package. A unit that
accepts the official USB update is the only vector that has ever delivered a real package onto a
GR86 HU: capturing what the dealer/USB path writes would give us the base binary. A v10 unit is
also the best live test of the v13/v14 detection path (anti-rollback and vendor checks observed in
DLT were evaluated on a v11 unit).
