# Toyobaru Infotainment Turbo

Open technical documentation and tooling for the Toyota GR86 / Subaru BRZ head unit (Denso CP1).
The goal: that anyone can **understand the radio and modify it as they please** — platform,
updater, bus, app system, HMI — and build new functionality on top of it.

> ⚠️ Experimental work. Modifying the firmware can brick the radio. Do it at your own
> responsibility and always keep a verified dump of the original. Never flash a patch that
> nobody else has reviewed (CONTRIBUTING §7).

## Ecosystem

This repository is the documentation pillar of a community ecosystem:

| Pillar | What it is | Where |
|---|---|---|
| **Documentation** | Platform reference per section of the radio: architecture, updater, CAN, apps, HMI, cluster, hardware | this repo — `docs/` |
| **Apps** | Custom HMI apps (Adobe AIR/SWF): guides, zero-dependency template, worked examples | [Toyobaru-HU-Custom-Apps](https://github.com/c0rnelone/Toyobaru-HU-Custom-Apps) · `tools/air-template/` · `apps/` |
| **Environment** | Reproducible development and bench environment without a car: QEMU/KVM emulation of the HU, service-bus mocks, mockup renderers | `tools/vm-emulation/` · `docs/architecture/` |

MIT-licensed — **fork it, modify it, build on it.** Issues and PRs are open to everyone (see
[CONTRIBUTING.md](CONTRIBUTING.md)).

## Structure

Documentation is organized **per section of the radio**, not per discovery: each `docs/<section>/` has a **living doc** (`README.md`) with the current consolidated state (verified `[V]` / inferred `[I]` / open `[GAP]`), and dated notes inside act as the evidence log. See [docs/README.md](docs/README.md) for the model and the section map, and [CONTRIBUTING.md](CONTRIBUTING.md) §4–§5 for the rules (living docs + every script goes to the repo).

| Folder    | Content |
|------------|-----------|
| `docs/`    | Technical reference per feature: hardware, partitions, buses, update path, findings |
| `docs/can/` | CAN bus research: decoded RX/TX map, registration model, vehicle signals (RPM, gear) |
| `docs/wireless-aa/` | Wireless Android Auto: the CP1.5 stack and the port plan |
| `docs/personalization/` | Wallpapers, themes, cluster customization |
| `docs/updater/` | Official zips analysis, updater gates, package format, dump tooling |
| `docs/architecture/` | HU architecture map (binaries, exports), firmware RE guides, VM emulation |
| `docs/apps/` | App development and installation |
| `docs/hardware/` | iAP2/USB interface behaviour, observed software versions |
| `docs/catalog/` | A11–A14 firmware catalog |
| `docs/access/` | Linux storage map, debug-access-door mechanics, update resilience |
| `tools/`   | Extraction, unpacking, repacking, emulation and build scripts |
| `patches/` | Modifications over the original firmware |
| `dumps/`   | Firmware dumps. **Not uploaded to git** (they are large and copyrighted); shared separately |

## Project status

- **Recovery.** The project requires a verified full backup of the individual unit before flashing. The [partition-copy hook](tools/firmware/dump-pkg/README.md) records the first MiB and visible partitions. A recoverable physical-unit backup and a restore demonstration are outstanding. The hook cannot authorize flashing.
- **CAN.** The US v14 static table confirms 21 receive IDs. Three transmit IDs are documented. Semantic decodes have individual confidence levels. Mask semantics are characterized offline. AppID attribution and real delivery timing remain open.
- **Wireless Android Auto.** The inspected GR86 image lacks the stock CP1.5 AP driver path. The hardware’s other operating modes remain unverified.
- **Wallpapers.** The US v14 home atlas stores ETC2 RGBA. An offline decoder and reference-layout encoder are available. HMI acceptance remains open.
- **Cluster.** The dispatch table has 110 entries plus four IDs handled elsewhere. Ten table entries lack names. Turn-by-turn arrows were observed on the EU unit. Full-map presentation remains unverified.
- **Updater.** Static package inspection, a non-media VM response and physical media detection are distinct milestones. A completed cross-market installation and recovery remain unverified.

Per-feature evidence and remaining questions live in the section living docs and the issue tracker.

## Sources

All information comes from public sources or the reference unit itself — see [SOURCES.md](SOURCES.md).

## Acknowledgments

This repository was built collaboratively — thanks to everyone who contributed research,
testing, documentation and tools:

`@raph` (Raph) · `@ValeraYurchenko` (Valerii Yurchenko) · `@daskey` · `@ChTosar` · `@damahou` ·
`@MikeEckels` · `@jshabun` (Joshua Shabun) · `@pgalinanes` · `@Name777021` · `@WestonP22` ·
`@EthanBezz` (Ethan Bezzina) · `@hp3721` · `@ryeex-git` (ryeex) · `@Conti93` · `@NukeSkull` ·
`@akinagr86` · `@Kikao86` · `@BRZoboy` · `@rmroller` (Michael Roller)

Maintainer: `@c0rnelone`. Contributed and not listed? Open an issue and it will be fixed.

## License

MIT — see [LICENSE](LICENSE). Forks and modifications are welcome; keep contributions
license-clean (no proprietary firmware material — CONTRIBUTING §3 and §9).

## How to collaborate

Read [CONTRIBUTING.md](CONTRIBUTING.md). Summary:

1. Fork the repo and create a branch: `git switch -c your-name/topic`.
2. Push your changes and open a Pull Request (the template guides the description).
3. Note in `docs/` the model, firmware version and region of your radio.
4. The maintainer reviews and merges (squash); issues are open to everyone.

## Support

I build and share projects for free. If something I made was useful to you, or you
just want to support what I do, consider buying me a coffee. No pressure, every cup
is appreciated.

[![Buy Me a Coffee](https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png)](https://buymeacoffee.com/c0rnel)
