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
| `tools/`   | Scripts to extract, unpack and repack the firmware |
| `patches/` | Modifications over the original firmware |
| `dumps/`   | Firmware dumps. **Not uploaded to git** (they are large and copyrighted); shared separately |

## 🚨 Critical next step — safety first

**Nothing gets flashed onto a unit without a prior, verified, full flash backup of *that* unit.** That is the one rule this project treats as non-negotiable, and it makes the backup session the critical next step — not because the rest of the work is blocked (the analysis continues in parallel), but because advancing into any modification without the backup means risking the only unit you own with no way back.

If you own a GR86/BRZ (ZN8/ZD8) head unit and can power it on a bench (12 V supply):

1. **Take the full flash dump first** — the tools to build the update stick are in `tools/firmware/dump-pkg/`, and two plain FAT32 USB sticks are enough (no Raspberry Pi strictly required).
2. Verify the backup off-bench (checksums, loop-mount), archive two copies, and only then consider the flash session (`FLASH_ARMED`), which is separate by design.
3. A **live DLT capture** with verbose CAN logging and a **bench WiFi AP test** of the unit's CSR chip are the other bench wins — they close the mask-semantics/AppID gaps and decide the wireless AA port.

See `docs/2026-12-17-roadmap.md` for the full per-feature work list.

## Project status — December 2026

Full per-feature breakdown (done vs missing, with concrete steps) lives in **[docs/2026-12-17-roadmap.md](docs/2026-12-17-roadmap.md)**. Short version:

- **CAN map** — done [V]: 21 RX + 3 TX IDs decoded and cross-validated; RPM = `0x040` (bytes 2–3 LE, mask `0x3fff`). Open: mask semantics + AppID→service (needs a live DLT capture).
- **Wireless AA port** — stack located in Subaru CP1.5, port plan (~16 files) written. Open: bench test of the CSR chip's AP mode, receiver ABI.
- **Wallpapers** — located and decoded; working decoder (`tools/firmware/atf_decode.py`). Open: re-encode round trip + updater hash acceptance.
- **Updater/USB** — gates understood, custom dump package built. Open: **the real unit flash dump** (current overall blocker).
- **OTA channel** — client identified; injection ruled out (RSA-signed packages); observation only.
- **Cluster** — render pipeline mapped; open: `data_id` vocabulary + route decision.

**Current overall blocker:** all open threads converge on one physical step — the real unit dump + a bench setup.

## Sources

All information comes from public sources or the reference unit itself — see [SOURCES.md](SOURCES.md).

## How to collaborate

Read [CONTRIBUTING.md](CONTRIBUTING.md). Summary:

1. Create a branch: `git switch -c your-name/topic`.
2. Push your changes and open a Pull Request.
3. Note in `docs/` the model, firmware version and region of your radio.
