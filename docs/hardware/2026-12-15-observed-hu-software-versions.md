# Head unit software versions observed on project units

**2026-12-15.** Registry of HU software versions actually read off units in the project
(collaborator photos / menus), as opposed to the public TSB ladder. Reference for deciding
which official Toyota update applies to which unit.

## Units known

| Unit | Market / region | HU software version | Toyota Multimedia version | How it was read | Date |
|------|-----------------|---------------------|---------------------------|-----------------|------|
| GR86 (reference unit) | Europe | `TG7CMM130-680` | v11-generation part (TG7 prefix) | HU "System Information" menu + confirmed in DLT (`/0/1/2/HCUSoft/DENSO/MSOC/TG7CMM130-680`) | 2026-12-10 |
| GR86 (collaborator unit A) | unknown (Spanish-language UI) | `T41CMM121-870` | **v10** | Photo of HU "Información del sistema" menu | 2026-12-15 |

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
