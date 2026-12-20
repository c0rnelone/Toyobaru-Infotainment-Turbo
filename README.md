# Toyobaru Infotainment Turbo

Collaborative project to study and modify the firmware of the Toyota GR86 / Subaru BRZ radio (head unit).

> ⚠️ Experimental work. Modifying the firmware can brick the radio. Do it at your own responsibility and always keep a dump of the original.

## Structure

Documentation is organized **per section of the radio**, not per discovery: each `docs/<section>/` has a **living doc** (`README.md`) with the current consolidated state (verified `[V]` / inferred `[I]` / open `[GAP]`), and dated notes inside act as the evidence log. See [docs/README.md](docs/README.md) for the model and the section map, and [CONTRIBUTING.md](CONTRIBUTING.md) §4–§5 for the rules (living docs + every script goes to the repo).

| Folder    | Content |
|------------|-----------|
| `docs/`    | Notes: hardware, partitions, access points (UART, USB, JTAG), findings — organized per feature (see below) |
| `docs/can/` | CAN bus research: decoded RX/TX map, registration model, vehicle signals (RPM, gear) |
| `docs/wireless-aa/` | Wireless Android Auto: the CP1.5 stack and the port plan |
| `docs/personalization/` | Wallpapers, themes, cluster customization |
| `docs/updater/` | Official zips analysis, updater gates, dump package |
| `docs/architecture/` | HU architecture map (binaries, exports), firmware RE guides |
| `docs/apps/` | App development and installation |
| `docs/hardware/` | iAP2/USB interface behavior, observed software versions |
| `docs/catalog/` | A11–A14 firmware catalog |
| `docs/access/` | Root SSH access routes: external source mapping, bench gating |
| `tools/`   | Scripts to extract, unpack and repack the firmware |
| `patches/` | Modifications over the original firmware |
| `dumps/`   | Firmware dumps. **Not uploaded to git** (they are large and copyrighted); shared separately |

## Project status

- **Recovery.** The project requires a verified full backup of the individual unit before flashing. The [partition-copy hook](tools/firmware/dump-pkg/README.md) records the first MiB and visible partitions. A recoverable physical-unit backup and a restore demonstration are outstanding. The hook cannot authorize flashing.
- **CAN.** The US v14 static table confirms 21 receive IDs. Three transmit IDs are documented. Semantic decodes have individual confidence levels. Mask semantics are characterized offline. AppID attribution and real delivery timing remain open.
- **Wireless Android Auto.** The inspected GR86 image lacks the stock CP1.5 AP driver path. The hardware’s other operating modes remain unverified.
- **Wallpapers.** The US v14 home atlas stores ETC2 RGBA. An offline decoder and reference-layout encoder are available. HMI acceptance remains open.
- **Cluster.** The dispatch table has 110 entries plus four IDs handled elsewhere. Ten table entries lack names. Turn-by-turn arrows were observed on the EU unit. Full-map presentation remains unverified.
- **Updater.** Static package inspection, a non-media VM response and physical media detection are distinct milestones. A completed cross-market installation and recovery remain unverified.

The [roadmap](docs/2026-12-17-roadmap.md) gives the per-feature evidence and remaining questions.

## Sources

All information comes from public sources or the reference unit itself — see [SOURCES.md](SOURCES.md).

## How to collaborate

Read [CONTRIBUTING.md](CONTRIBUTING.md). Summary:

1. Create a branch: `git switch -c your-name/topic`.
2. Push your changes and open a Pull Request.
3. Note in `docs/` the model, firmware version and region of your radio.
