# US-source partition-copy tooling

The builder uses a fixed TG7CMM target and directory layout. Its source comparison uses the US TG1CMM v14 image. This combination is an offline research configuration. Compatibility and updater side effects on a physical unit remain unverified.

`hmvup_v8.sh` records the disk prefix and visible partition nodes. `COPY_OK=1` means the inventory command and the attempted copies succeeded. Completeness, a consistent snapshot and recoverability require independent source inventory, byte counts, readback and a verified restore. The hook cannot certify those conditions and keeps the legacy `DUMP_OK` flag at zero. It finishes after collecting the files. Existing flash markers have no effect.

Each run creates its own output directory exclusively. A reused process ID that collides with an existing backup aborts that run. The hook starts chunks within a ten-hour budget with a forty-minute start margin. Actual disk capacity, throughput, filesystem state and watchdog behavior are bench questions. FAT32 limits each chunk to 3,900 MiB.

## Offline validation

Run the validator against the actual output path and the corresponding original ZIP and metadata. Its result covers the package comparison.

```sh
python validate_pkg_v2.py --pkg /path/to/output.pkg --zip /path/to/original.zip --meta /path/to/v14_meta.json --hmvup hmvup_v8.sh
sh safeguards_test.sh
```

The shell suite uses file-backed source nodes. The exact-chunk case scales the chunk size down to 1 MiB. Details about the estimates are in the [budget note](../../../docs/updater/2026-12-17-dump-budget-sizing.md).
