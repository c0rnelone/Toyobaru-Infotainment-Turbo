# Cluster scene control — what PPS can drive (+ AUDIO scene recipe)

**Status:** consolidated 2026-12-23 from VM bench sessions. Marks: **[V]** verified, **[I]** inferred,
**[GAP]** open. Companion to [cluster drawing surfaces](2026-12-18-cluster-drawing-surfaces.md) (field
vocabulary, scenes, writer chain) and the [cluster README](README.md).

The instrument cluster (`MIDDraw`) is fed through the PPS surface `/pps/pps_meter`. This note records
what that surface can and cannot drive — so the scene-control wall is not re-derived — plus the
verified recipe for the AUDIO (now-playing) scene.

## PPS drives directly [V]

- **Screen power:** `powermode_type` — handled by `MeterCore` (on/off). [V]
- **Data fields inside the active scene:** audio metadata (`tracktitle*`/`artistname*` per source),
  speed, temps, TPMS, … — `MIDDraw` reads ~200 PPS fields and paints them. [V]
- **Strings use `::`, not `:s:`:** `tracktitleandroidauto::Hotel California`. The `:s:` form is
  ignored by the PPS library (title/artist render empty). [V — 2026-12-23]

## PPS does NOT drive: scene/mode selection (the wall) [V observation, I mechanism]

Choosing which scene shows (`base_type`, `map_mode`, `simple_mode`) is **not** a reliable raw-PPS
mechanism, even though `MeterCore` — the sole writer of `/pps/pps_meter` — does include `base_type`
in its 517-field table (corrected 2026-12-24: `MeterCore` is not limited to `powermode_type`; see
[MeterCore PPS writer + handler ids](2026-12-24-metercore-pps-writer-and-handler-ids.md)). Injecting
`base_type` raw into `/pps/pps_meter` did **not** switch the scene across repeated tests (the cluster
stayed on the OPENING splash) [V — 2026-12-23]: the value MeterCore actually uses for `base_type` is
set from the `MeterService`→`MeterCore` service-bus hand-off, so a raw PPS write races against (and
loses to) that path, rather than there being a missing PPS field.

The writer of `map_mode`/`simple_mode` is **confirmed absent from the entire carved firmware
corpus** [V negative, 2026-12-24] — not merely unattributed. `MeterService` cannot write PPS at all
(no `libpps` dependency); there is no `viewmanager` binary anywhere in the firmware. See the
2026-12-24 note for the corpus-wide sweep and the leading hypotheses (runtime-constructed field
name in an un-carved agent, or a currently-undriven/vestigial field).

Consequence: verifying individual cluster scenes (TBT / shift indicator / temps / nav) in the emulator
needs the service layer to select the scene — realistic vehicle data (bench/unit) or service-layer RE
— not raw PPS injection. [I]

## AUDIO (now-playing) scene recipe [V values — rendered once 2026-12-23]

The scene confirmed to render in the VM (screendump-verified). Set scene + source + metadata together,
written to `/pps/pps_meter` (semicolon-separated fields):

| Field | Value | Meaning |
|---|---|---|
| `base_type` | `n:8` | AUDIO scene (6 = BASIC, 7 = TBT1, 8 = AUDIO) |
| `audiosource` | `n:16419` | AA (16420 = CarPlay, 16405 = FM) |
| `androidautoconnectstate` | `n:3` | connected |
| `androidautotitlenamevalid`, `androidautoartistnamevalid` | `n:1` | name fields valid |
| `tracktitleandroidauto` | `::Hotel California` | string via `::` |
| `artistnameandroidauto` | `::Eagles` | string via `::` |

Rendered "Hotel California / Eagles" with the AA icon. CarPlay wants `cpaastatus:n:2`. [V]

**Reproducibility caveat:** the field values above are verified, but on-demand scene switching hit the
service-layer wall — one session rendered AUDIO with `base_type:8`, while repeated raw-PPS attempts did
not reliably re-select it. Treat "these values render AUDIO" as [V] and "PPS can switch scenes on
demand" as [GAP].

## Cross-references

- [cluster drawing surfaces](2026-12-18-cluster-drawing-surfaces.md) — field vocabulary, 13 scenes, writer chain
- [met-data-id-vocabulary](2026-12-18-met-data-id-vocabulary.md) — MET data-id → `SEND_*` table
- [nav-guidance-to-cluster](2026-12-18-nav-guidance-to-cluster.md) — AA/CP/stock nav → cluster chains
- [MeterCore PPS writer + handler ids](2026-12-24-metercore-pps-writer-and-handler-ids.md) — corrected writer chain, `base_type` in MeterCore's PPS table, `map_mode`/`simple_mode` absence proof