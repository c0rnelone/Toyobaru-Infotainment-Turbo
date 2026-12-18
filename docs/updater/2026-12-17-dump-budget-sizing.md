# Dump-budget sizing (`DUMP_BUDGET_SECONDS`) and package/media format quantification

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** US v14 package `TG1CMM160-980` · **Region:** US
**Date:** 2026-12-17
**Sources:** budget worksheet behind the US dump package's `hmvup_v8.sh` change; throughput measured on the reference EU unit (~2 MB/s DLT export over the USB 2.0 port, fs-dos, `dd bs=1MiB`); package builds per `2026-12-17-crossflash-us-eu-preflight.md` (v8).
**Method:** arithmetic on the measured/assumed rates; no hardware run yet — **PROVISIONAL-pending-unit-read** (real capacity from session 1's `fdisk.txt`, real rate from `hmvup.log` timestamps).
**Convention:** **[V]** verified directly · **[I]** inference · **[GAP]** no evidence yet.

## 1. The capacity × throughput envelope

Dumped bytes ≈ full eMMC capacity: a 1 MiB partition-table image plus every `/dev/hda1..hda31` partition, chunked at 3900 MiB/file. Capacity unknown; assume 32–64 GB (16 GB included as a lower bound). Throughput: ~2 MB/s reported on the EU unit; 1 MB/s conservative, 4 MB/s optimistic.

Time-to-dump (hours = capacity_MB / rate / 3600, 1 GB = 1000 MB):

| eMMC capacity | 1 MB/s | 2 MB/s | 4 MB/s |
|---|---|---|---|
| 16 GB | 4.4 h | 2.2 h | 1.1 h |
| 32 GB | 8.9 h | 4.4 h | 2.2 h |
| 64 GB | 17.8 h | 8.9 h | 4.4 h |

## 2. Why the 14,400 s default is undersized [V arithmetic]

Margin logic (v8): a chunk is not started when less than `BUDGET_MARGIN_SECONDS` (2,400 s) remains, so the effective dump window = budget − 2,400 s; a skipped chunk sets `skiptime>0` → `DUMP_OK=0` (fail-closed).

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
- **Bench-power endurance:** a session can run up to 10 h; a vehicle battery cannot safely sustain that. A regulated 12 V bench supply rated for the unit's draw, verified for 10+ h continuous operation, is required. Power loss mid-dump is harmless to the eMMC (read-only) but yields `DUMP_OK=0`/no RESULT. [I]
- **Watchdog risk [GAP]:** whether the updater/HMI watchdog tolerates a multi-hour `hmvup.sh` hook is unvalidated (crossflash preflight bench checklist). A larger budget makes a watchdog reset *more* likely to be hit, not less. If session 1 shows a reset before completion, the budget is irrelevant and the procedure needs re-review; the fail-closed design ensures no flash and no eMMC write in that case.
- **Throughput must be measured, not assumed:** the destination stick must be full-capacity write+readback tested on-host first (fake-capacity sticks invalidate the backup silently); session 1's `hmvup.log` timestamps give the real on-unit rate. If it is materially below 2 MB/s, recompute before session 2.

**Re-validation trigger:** after session 1, replace the capacity assumption with the real `fdisk.txt` total, the throughput assumption with the measured `hmvup.log` rate, and confirm `skiptime=0` in `RESULT.txt`. `skiptime>0` with a ≤32 GB eMMC means the throughput assumption was wrong.

## 4. Package/media format quantification — why the 2-group shape is mandatory, not convenient [V]

- The full **3-group** package is **4,339,236,930 B — over the FAT32 4 GiB single-file limit** (hence the bulletin procedure's NTFS requirement).
- The **2-group** (HVOS+LRFS) shape is **3,710,106,776 B < 4 GiB → fits FAT32**. The dump hook's 3900 MiB chunk cap exists for the same reason; per-session output lands in `HMVUP_DUMP/run_<pid>/`.
- FAT32 media notes: >32 GB FAT32 needs a third-party formatter (Windows' format dialog won't offer it); QNX fs-dos mounts such volumes fine in the verified flow. The dump destination must be FAT32 (`mount -tdos` — no exFAT/NTFS), real capacity ≥64 GB, full-capacity tested.
- Gate-sim note (from the US rebuild work): the 2-group FAT32 shape passes the full offline updater-gate simulation (3.71 GB < 4 GiB); a mono-group negative control fails exactly at the integrated-version check — see `2026-12-17-us-tg1cmm-v14-updater-gate-parity.md`.

Cross-references: `2026-12-17-crossflash-us-eu-preflight.md` (v8 hook behavior, bench protocol), `2026-12-16-updater-gates-and-dump-pkg.md` (dump-pkg design), `docs/architecture/2026-12-17-qnx6-raw-patch-and-superblock-checksum.md` (what the dumped QRFS contains).
