# Toyobaru Infotainment Turbo

Collaborative project to study and modify the firmware of the Toyota GR86 / Subaru BRZ radio (head unit).

> ⚠️ Experimental work. Modifying the firmware can brick the radio. Do it at your own responsibility and always keep a dump of the original.

## Structure

| Folder    | Content |
|------------|-----------|
| `docs/`    | Notes: hardware, partitions, access points (UART, USB, JTAG), findings |
| `tools/`   | Scripts to extract, unpack and repack the firmware |
| `patches/` | Modifications over the original firmware |
| `dumps/`   | Firmware dumps. **Not uploaded to git** (they are large and copyrighted); shared separately |

## Sources

All information comes from public sources or the reference unit itself — see [SOURCES.md](SOURCES.md).

## How to collaborate

Read [CONTRIBUTING.md](CONTRIBUTING.md). Summary:

1. Create a branch: `git switch -c your-name/topic`.
2. Push your changes and open a Pull Request.
3. Note in `docs/` the model, firmware version and region of your radio.
