# Dump-budget sizing (`DUMP_BUDGET_SECONDS`) and package/media format quantification

> **Status: theoretical — offline research only.** This material has never been executed or verified against a physical unit; treat every hardware-facing step as unproven.

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** US v14 package `TG1CMM160-980` · **Region:** US
**Date:** 2026-12-17
**Sources:** budget worksheet behind the US dump package's `hmvup_v8.sh` change; throughput measured on the reference EU unit (~2 MB/s DLT export over the USB 2.0 port, fs-dos, `dd bs=1MiB`); package builds per `2026-12-17-crossflash-us-eu-preflight.md` (v8).
**Method.** Offline transfer-time arithmetic using the EU log-export rate as a planning assumption. Physical source capacity and sustained partition-copy throughput remain unverified. [Full-image acquisition evidence](2026-12-18-us-v14-full-image-search.md)
**Convention:** **[V]** verified directly · **[I]** inference · **[GAP]** no evidence yet.

## 1. The capacity × throughput envelope

The worksheet uses total eMMC capacity as an upper estimate. The hook copies the first MiB and visible partition nodes. Observed coverage and sustained partition-copy throughput are unknown. The EU DLT export rate is a planning assumption for this estimate.

Time-to-dump (hours = capacity_MB / rate / 3600, 1 GB = 1000 MB):

| eMMC capacity | 1 MB/s | 2 MB/s | 4 MB/s |
|---|---|---|---|
| 16 GB | 4.4 h | 2.2 h | 1.1 h |
| 32 GB | 8.9 h | 4.4 h | 2.2 h |
| 64 GB | 17.8 h | 8.9 h | 4.4 h |

## 2. Comparison with the old 14,400 s default [V arithmetic]

Margin logic (v8): a chunk is not started when less than `BUDGET_MARGIN_SECONDS` (2,400 s) remains, so the effective dump window = budget − 2,400 s; a skipped chunk sets `skiptime>0` → `COPY_OK=0` (fail-closed).

- Default 14,400 s → window 12,000 s → **~24 GB at 2 MB/s** (~29 GB if the margin is consumed mid-chunk) — does not cover even a 32 GB eMMC.
- Selected **36,000 s (10 h)** → window 33,600 s:

| Throughput | Bytes in window | Covers 16 GB | Covers 32 GB | Covers 64 GB |
|---|---|---|---|---|
| 1 MB/s | 33.6 GB | yes | yes | **no** |
| 2 MB/s | 67.2 GB | yes | yes | yes |
| 4 MB/s | 134 GB | yes | yes | yes |

At the reported ~2 MB/s the 36,000 s budget covers the full 32–64 GB design envelope (64 GB needs 32,000 s of the 33,600 s window).

## 3. Residual risks and bench trade-offs (accepted, documented)

- **64 GB at 1 MB/s is not coverable by any plausible budget** (17.8 h + margin). If session 1 shows a 64 GB eMMC at ~1 MB/s, the dump must be split (per-partition sessions with a raised budget) under a new review — do not simply raise the budget past bench-power/watchdog limits. [I]
- **Bench-power endurance.** The timing estimate assumes uninterrupted power. Persistent state after a physical power interruption and the integrity of a partial copy are unverified.
- **Watchdog behavior [GAP].** A reset could interrupt a long copy. The hook does not start the flasher. Persistent state after a reset during the enclosing updater session remains unverified.
- **Throughput measurement.** Check the destination stick's usable capacity and readback on the host. On the unit, divide bytes copied by independently recorded elapsed time. The current hook logs a start time and lacks a completion timestamp.

**Recalculate after a physical run.** Use independently established source geometry and the observed transfer rate. Check `skiptime` in `RESULT.txt` for chunks skipped at the time cutoff. A zero count leaves source coverage and restore success open.

## 4. Package/media format quantification — why the 2-group shape is mandatory, not convenient [V]

- The full **3-group** package is **4,339,236,930 B — over the FAT32 4 GiB single-file limit** (hence the bulletin procedure's NTFS requirement).
- The **2-group** (HVOS+LRFS) shape is **3,710,106,776 B < 4 GiB → fits FAT32**. The dump hook's 3900 MiB chunk cap exists for the same reason; per-session output lands in `HMVUP_DUMP/run_<pid>/`.
- FAT32 media notes: >32 GB FAT32 needs a third-party formatter (Windows' format dialog won't offer it); QNX fs-dos mounts such volumes fine in the verified flow. The dump destination must be FAT32 (`mount -tdos` — no exFAT/NTFS), real capacity ≥64 GB, full-capacity tested.
- Gate-sim note (from the US rebuild work): the 2-group FAT32 shape passes the full offline updater-gate simulation (3.71 GB < 4 GiB); a mono-group negative control fails exactly at the integrated-version check — see `2026-12-17-us-tg1cmm-v14-updater-gate-parity.md`.

Cross-references: `2026-12-17-crossflash-us-eu-preflight.md` (v8 hook behavior, bench protocol), `2026-12-16-updater-gates-and-dump-pkg.md` (dump-pkg design), `docs/architecture/2026-12-17-qnx6-raw-patch-and-superblock-checksum.md` (what the dumped QRFS contains).
