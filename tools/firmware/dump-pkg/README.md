# Dump package (v8) — build your own update stick for a full flash backup

These are the **tools to build the USB update stick** that takes a full eMMC backup of a head unit via the unit's own USB update flow, plus the hook script that runs on the unit. Three external design reviews (2026-12-17) went into this version — do not ship an older `hmvup` revision to a real unit.

> ⚠️ **This is the project's critical next step.** Everything else is analysis; the whole roadmap is blocked on **one bench session with a real unit** (see the checklist in `docs/updater/2026-12-17-crossflash-us-eu-preflight.md`). If you own a GR86/BRZ (ZN8/ZD8) unit and can put it on a bench (12 V supply), you unblock A, B, C, D and F of the roadmap in one session.

## What's here

| File | Role |
|---|---|
| `hmvup_v8.sh` | The hook that replaces `hmvup.sh` inside the package's `NAVIHVOS` group. Runs on the unit (QNX `pdksh`). Dumps the eMMC (`/dev/hda1..31`) **in chunks** to a second USB volume, then launches the stock flasher **only** if `FLASH_ARMED` exists on the update media AND this session's dump validated AND the one-shot marker is unused. Default is **backup-only**. |
| `build_pkg_v2.py` | Builds a custom 2-group package (`NAVIHVOS`+`NAVILRFS`, version `TG7CMM132-980` so the version gate reads it as an upgrade) by streaming the original package inside a **stock update ZIP** and swapping only `hmvup.sh` + recomputing `HASHLISTEX.DAT`. |
| `validate_pkg_v2.py` | Offline validator of the built package (CRCs, sizes, md5 of payloads). **Run it after every build.** |

## Prerequisites (not in this repo — see CONTRIBUTING §3)

- A stock official update ZIP for your unit family (e.g. `gr86_rb_update_2025_GR86_HU_A_14.zip`). **Never redistributed here.**
- The matching `REPRO_MNG.csv` manifest (the stock one from the ZIP is reused as-is).
- Python 3 on your build host.

## Build

```sh
python3 build_pkg_v2.py \
  --zip /path/to/gr86_rb_update_2025_GR86_HU_A_14.zip \
  --entry "MSOC/TG1CMM/ALLUPD-NAVI.pkg" \
  --hmvup hmvup_v8.sh \
  --repro /path/to/REPRO_MNG.csv \
  --out-stick /path/to/stick-root
python3 validate_pkg_v2.py --hmvup hmvup_v8.sh  # must print RESULTADO: PASS
```

Stick layout (what the unit sees):

```
stick-root/
├── REPRO_MNG.csv                    # stock manifest (passes the ASSY gate)
└── MSOC/TG7CMM/ALLUPD-NAVI.pkg      # built package (hmvup_v8 inside)
```

Destination volume (the backup target):

```
dest-root/
└── DUMP_TARGET.txt                  # empty marker file, FAT32 formatted
```

## Do I need a Raspberry Pi, or do two plain USB sticks work?

**Two plain USB sticks work.** The Pi (dual-LUN USB gadget, `pi_gadget_dual_lun.sh` in the private workspace) is the *verified* path and is nicer for control/monitoring, but the mechanism has no dependency on it:

- **Update stick**: any FAT32 pendrive with the layout above — this is the same medium a normal owner update uses, and the unit's updater reads it identically.
- **Destination stick**: any **FAT32** volume (the hook mounts with `mount -tdos`, no exFAT/NTFS) carrying `DUMP_TARGET.txt`, **sized ≥ the unit's eMMC** (assume 32–64 GB; chunk files are capped at 3900 MiB precisely to stay under FAT32's 4 GiB file limit). Beware fake-capacity pendrives — the checklist says to measure real throughput first.
- The first **backup-only** session (no `FLASH_ARMED`) is safe on plain sticks: the hook only ever **reads** the eMMC and **writes** the destination. The Pi only becomes valuable again for the flash session, where remote power control and watching the update screen matter.

## Session order (non-negotiable)

1. **First session: backup-only.** Both sticks in, no `FLASH_ARMED`. Read `HMVUP_DUMP/run_<pid>/RESULT.txt` in place, then **copy everything off the bench and verify** (checksums, loop-mount the images) before anything else. Never reuse a destination volume that holds an unarchived good backup.
2. **The flash session is separate and armed on purpose** (`FLASH_ARMED` marker on the update stick), never on the same sitting as the first verification, and **never** before a full restore has been rehearsed on a sacrificial unit.
3. After any flash failure: **pull the destination stick before re-powering the unit** — a re-entry of the update would overwrite the only backup.

## Safeguards test (issue #44)

```sh
sh safeguards_test.sh          # 7 cases; exits non-zero on any failure
```

Offline fixtures proving the rejection paths of `hmvup_v8.sh` on a plain Linux host (no root, no QNX, no real device): backup target absent (no dump, medium untouched), unknown device variant (clean no-op), corrupt input (truncated eMMC → `parttable BAD`, `DUMP_OK=0`, never armed), destination sentinel lost mid-dump (`DEST_LOST`, no RESULT/log written to the destination), `FLASH_ARMED` without a working updater (no flash, no one-shot marker), and one-shot marker reuse (session does not arm). Each case builds a throwaway sandbox — file-backed block devices read by the real `dd`, plus stubs for the QNX-flavoured `mount`/`umount`/`waitfor`/`fdisk` — and asserts the documented outcome. Set `RUN_DEBUG=1` to keep `sh -x` traces, `CASES="t5_sentinel_lost"` to run a single case.


Full bench checklist (what to record, which QNX utilities to verify on-target): `docs/updater/2026-12-17-crossflash-us-eu-preflight.md`, last section.