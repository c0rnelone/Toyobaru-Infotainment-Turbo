# rebuild-pkg — ALLUPD-NAVI.pkg rebuild pipeline

> **Status: theoretical — offline research only.** This material has never been executed or verified against a physical unit; treat every hardware-facing step as unproven.

Regenerates the package-rebuild pipeline documented in
[HU software modification guide](../../../docs/architecture/2026-12-12-hu-software-modification-guide-denso-cp1.md)
§3–§5 (the original scratch copies were pruned; these scripts are the
regeneration, format constants mirrored from the proven parser in
`../dump-pkg/build_pkg_v2.py`).

**What it does:** repacks an official `ALLUPD-NAVI.pkg` with per-entry
modifications — keep the TIFF header and table order, replace entry payloads,
re-pack `size`/`offset` fields, regenerate each group's `HASHLISTEX.DAT`
(CRC-32 integrity only, **not** authentication), no KEY_REVOKE.

## Files

| File | Role |
|---|---|
| `pkgfmt.py` | Shared format primitives: offsets, counted strings, header/group/entry parsing, HASHLISTEX parse + CRC-patched rebuild, HU parse gates (§6.2), KEY_REVOKE name matcher (§5). |
| `analyze_pkg.py` | Structure + HU gates + `.sign` map + per-group HASHLISTEX records; `--crc` streams every entry and compares real CRC-32 (OK / SENTINEL / MISMATCH / NO_RECORD); `--json` writes `pkg_analysis.json`-compatible output. Structure mode reads only the header region — fast on multi-GB packages. |
| `rebuild_pkg.py` | The rebuild: `--mod NAME=FILE` (repeatable, `--group` to disambiguate) and `--version STR` (rewrite each group's version field — the string the HU update gate reads). Refuses `bzImage` / `*.sign` / `linux.config_*` (cannot be re-signed) and `HASHLISTEX.DAT` (regenerated automatically). Preserves trailing bytes if any. |
| `verify_pkg.py` | Offline validation: gates, TIFF tag, bounds/overlap, HASHLISTEX format, `--crc` CRC comparison, `--orig` / `--orig-json` structural diff. Exit 1 on any hard failure. |
| `neg_test_gates.py` | Negative controls: the HU's three parse rejections on `header_size` (§6.2: `== 0`, `< 116`, `>= file size`) + KEY_REVOKE matcher cases. Fully offline. |
| `fixture.py` | Synthetic multi-group package builder (deterministic payloads, real CRCs, one sentinel record, one orphan record, one group without HASHLISTEX) — the tests need no firmware corpus. |
| `test_rebuild_pipeline.py` | End-to-end suite (analyze → rebuild → verify → refusals → no-op → negative gates) via the real CLIs. **Runs in CI** (`.github/workflows/offline-tests.yml`). |

## Usage

```sh
# 1. Analyze the original (structure; add --crc for the full CRC pass)
python3 analyze_pkg.py --pkg ALLUPD-NAVI.pkg --json analysis.json

# 2. Rebuild with modifications
python3 rebuild_pkg.py --pkg ALLUPD-NAVI.pkg --out rebuilt.pkg \
    --mod hmvup.sh=my_hmvup.sh

# 2b. Set the package version (the string the HU update gate compares against
#     the unit's installed version) — e.g. for a custom appdoor build.
#     Rewrites every group's version field in place; --group narrows to one.
python3 rebuild_pkg.py --pkg ALLUPD-NAVI.pkg --out rebuilt.pkg \
    --version TG7CMM140-680

# 3. Verify (CRCs + diff vs the original analysis)
python3 verify_pkg.py --pkg rebuilt.pkg --orig-json analysis.json --crc

# Negative controls + full offline suite
python3 neg_test_gates.py
python3 test_rebuild_pipeline.py
```

## Recipe (what is kept vs modified — guide §4)

1. **Byte-identical:** `bzImage`, `bzImage.sign`, `linux.config_N` (+ `.sign`) —
   RSA-signed, cannot be re-signed without the private key. The rebuild
   **refuses** them as modification targets.
2. **Modified:** entry payloads via `--mod` (in practice the rootfs images —
   mount ext4/qnx6, change, repack).
3. **Recalculated:** HASHLISTEX CRC-32 of modified entries only; every other
   record (including the `0xffffffff` bzImage sentinel and orphan names) keeps
   its original value.
4. **KEY_REVOKE:** never added; an original one is preserved as-is (absence is
   tolerated — §5).
5. **Preserved:** TIFF header fields, group descriptors, table order, trailing
   bytes (if any).

> **Version field (`--version`):** each group descriptor carries a version
> counted-string — the string the HU update gate compares against the unit's
> installed version. `--version STR` rewrites it in place for every group (or
> one with `--group`); the slot is a fixed 32-byte region, so the header size
> and all entry offsets are unchanged. This sets the *package* version the gate
> reads. The on-unit `msoc_ver` file inside the rootfs (`/usr/etc/version/linux/
> msoc_ver`) is a separate matter and is **not** touched by this tool.

## Real-package trial (corpus lives outside git — CONTRIBUTING §3)

The official ZIPs are not redistributable. With a stock ZIP on hand:

```sh
unzip -p gr86_rb_update_2025_GR86_HU_A_14.zip MSOC/TG1CMM/ALLUPD-NAVI.pkg > trial.pkg
python3 analyze_pkg.py --pkg trial.pkg --json trial-analysis.json
python3 rebuild_pkg.py --pkg trial.pkg --out trial-rebuilt.pkg --mod hmvup.sh=patched.sh
python3 verify_pkg.py --pkg trial-rebuilt.pkg --orig-json trial-analysis.json --crc
```

Expected on the GR86 v14 packages: 3 groups, 23 entries, per-package CRC tally
19 OK / 1 SENTINEL / 3 NO_RECORD (the HASHLISTEX files themselves), 0 MISMATCH
(official-zips analysis §5). The CP1.5 prototype trial (guide §4): rebuild
8.8 s, output = original + 31 B, verify PASS with 19/20 CRC registers intact
and one deliberately modified entry.

## Safety

- CRC-32 in HASHLISTEX is **integrity, not authentication** — a rebuilt package
  passes the CRC gates but is not signature-valid for anything RSA-signed.
- Before flashing anything on a real unit: full verified dump of that unit
  first (CONTRIBUTING §7 / `../dump-pkg/README.md`). Do not flash a patch that
  nobody else has reviewed.