# Documentation model

This repository documents the GR86/BRZ head unit (Denso CP1 platform) **per section of the radio**, not per discovery.

- **Living docs** — `docs/<section>/README.md`: the current state of one section — what is verified `[V]`, what is inferred `[I]`, what is open `[GAP]`, which tools exist, and the evidence log. Start reading (and writing) here.
- **Evidence notes** — dated files `docs/<section>/YYYY-MM-DD-<topic>.md`: long-form reports and session records backing the living docs. They are the audit trail; the living docs are the knowledge.
- **Roadmap** — [2026-12-17-roadmap.md](2026-12-17-roadmap.md): per-feature work plan (done vs missing + concrete next steps).
- **Tools** — `tools/`: every script the project generates lives here with a short README, so any collaborator can run it and verify the findings independently. A finding whose script is not in the repo is half-reported.

## Sections

| Section | Living doc | Covers |
|---|---|---|
| Architecture & platform | [architecture/](architecture/README.md) | Dual OS, boot chain, service bus, control planes, VM emulation |
| Update & install path | [updater/](updater/README.md) | USB updater gates, package format, dump package, version ladder, cross-flash |
| Hardware & interfaces | [hardware/](hardware/README.md) | iAP2/USB behaviour, observed units, access posture |
| CAN & vehicle data | [can/](can/README.md) | CAN map, vehicle signals, RPM/gear feasibility |
| Wireless Android Auto | [wireless-aa/](wireless-aa/README.md) | CP1.5 stack, port plan, AP-mode risk |
| Personalization | [personalization/](personalization/README.md) | Wallpapers, cluster drawing, texture bank, themes |
| Cluster (MET) | [cluster/](cluster/README.md) | MET data_id vocabulary, dispatch mechanics, HU→cluster chain |
| Apps | [apps/](apps/README.md) | AIR toolchain, install routes, appdoor design + installer HMI, engine-data app |
| Firmware catalog | [catalog/](catalog/README.md) | A11–A14 official ZIP forensics |
| Access routes | [access/](access/README.md) | Root SSH access routes: external source mapping, bench gating, what access unlocks |

Rules for updating these docs are in [CONTRIBUTING.md](../CONTRIBUTING.md) §4.
