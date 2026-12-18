# Appdoor bake recipe — building the door-baked custom package

> **Status: procedure validated end-to-end; installer HMI + bench flash still pending.**
> The repack mechanics (`--mod` rootfs swap + `--version` + `verify_pkg --crc`) were validated
> end-to-end on a real multi-GB package using a door-baked rootfs (**RESULT: PASS**). The
> installer HMI and the Director patch are still pending, and the bench flash is gated on a
> verified dump (golden rule). This note is the reproducible procedure for roadmap **§J step 2**
> ("LRFS bake recipe"). Markers: **[V]** verified, **[I]** inference, **[GAP]** open.

## What "bake" means

The persistent-install door ("appdoor", design v2) has two halves:

1. **System half — baked into the firmware:** the `appdoor` daemon (small static C binary) + its
   systemd unit + the owner **public** key, injected into the Linux rootfs (LRFS). This is what
   makes the door survive and start on every boot.
2. **Store half — runtime, data partition:** `/data/apps/...` lives on the writable data partition
   (`vdd`), which the updater does **not** rewrite [V]. The daemon creates/uses it at runtime. It
   is **not** part of the rootfs image.

The bake produces a custom `ALLUPD-NAVI.pkg` (version `TG7CMM140-680`) that flashes through the
stock MSC/updater flow and leaves the door installed. After that, the door installs further apps
from a stick (WiFi later) — **no further flashing**. That is the two-stage picture in roadmap §J:
the FW-mod bakes the door; the door then installs more apps.

## Proven vs pending

| Component | State |
|---|---|
| Daemon (static C, ~1 MB) + host tests | **Proven [V]** — 26/26 host tests; VM E2E (consent / reject / upgrade / SAFE_MODE / power-cut persistence / hot-unplug / flock) |
| Rootfs surgery (inject daemon + unit + key) | **Proven [V]** — phase 2 produced a door-baked rootfs that VM-boots; `debugfs` confirms the baked files |
| `rebuild-pkg --mod` (replace the rootfs entry) | **Proven [V]** — CI suite + real-package trials |
| `rebuild-pkg --version` (set the package version) | **Proven [V]** — CI suite + real-header proof (`TG7CMM132-980` → `TG7CMM140-680`) |
| End-to-end repack (`--mod` + `--version` + `verify --crc`) on a real package | **Proven [V]** — RESULT: PASS on a real multi-GB package (local corpus): door-baked rootfs swapped in, version rewritten in every group, CRC tally clean |
| Installer HMI (`VIEW_MODE_APPDOOR.swf`) | **Pending [GAP]** — design only |
| Director patch (mode registration + menu anchor) | **Pending [GAP]** — Plan U re-validation on the v14 Director (Q15) |
| Bench flash + E2E | **Pending [GAP]** — gated on a verified dump of the bench unit |

Until the installer HMI + Director patch land, the bake yields a **headless door**: the daemon
installs apps from a stick with file-based consent (`/data/apps/requests/<pkg>.approve`), with no
on-screen installer.

## Inputs

- **Base package:** official GR86 v14. The US `TG1CMM` payload via cross-flash is the build base
  (the EU family `468700481*/485*/489*/490*` has no public payload; the one-field CSV edit
  `TG7CMM`→`TG1CMM` is the machinery, see `docs/updater/README.md`). Or the extracted LRFS rootfs
  image directly.
- **Door artifacts:** the `appdoor` static binary, `appdoor.service`, `owner.pub`. The owner
  **private** key never enters the image, the stick, or the repo.
- **Target version:** `TG7CMM140-680` — above the unit's installed `130-680` so the update gate
  accepts it, below every published version so the TSB path stays open (design §G).

## Procedure

### 1. Rootfs surgery (system half)

Work on a **copy** of the base LRFS rootfs image — never the corpus original:

```sh
cp <corpus>/v14_Linux_rfs.img work/rootfs.img
mount -o loop work/rootfs.img /mnt/rootfs

# daemon + unit + key  (system files -> LRFS)
install -m 755 -o 0 -g 0 <artifacts>/appdoor         /mnt/rootfs/usr/bin/appdoor
install -m 644 -o 0 -g 0 <artifacts>/appdoor.service /mnt/rootfs/etc/systemd/system/appdoor.service
ln -sf ../appdoor.service \
      /mnt/rootfs/etc/systemd/system/multi-user.target.wants/appdoor.service
mkdir -p /mnt/rootfs/etc/appdoor
install -m 644 -o 0 -g 0 <artifacts>/owner.pub       /mnt/rootfs/etc/appdoor/owner.pub

sync
umount /mnt/rootfs
```

Notes:
- The unit is a **normal** systemd unit, **not** PRCM (design I4: a factory PRCM policy could turn
  a daemon failure into a unit reset). `Restart=on-failure`, low priority, off the boot critical
  path.
- `/data/apps/...` is **not** created here. At runtime it lives on the data partition (`vdd`); the
  daemon creates/uses it (stock `blockmount_data.sh` leaves `/data` writable by `ivilinux`). The
  phase-2 VM pre-created it inside the rootfs only because that VM's `/data` was a rootfs
  directory — a documented fidelity gap (Q3), **not** the target layout.
- The daemon must be a small **static** binary: the rootfs has no `jq`, only busybox.
- If the base rootfs journal is dirty (e.g. after a previous rw surgery), mount rw to let the
  journal recover, or inspect with `debugfs` (read-only) before/after.
- **The source image must be stable during the bake.** If a running VM/QEMU still has the rootfs
  image attached as its disk, it writes to it concurrently → non-deterministic reads → the rebuilt
  entry's CRC will not match at verify time. Stop the VM (or bake from a frozen copy) first.
  **[V]** A leftover phase-2 VM doing exactly this produced spurious CRC mismatches until it was
  stopped; with the image frozen the same bake verifies PASS.

### 2. (Pending) Installer HMI + Director patch

The full bake also injects `VIEW_MODE_APPDOOR.swf` + `-app.xml` into `hmi_contents/` and the
Director patch (mode registration in `ModeStateFactory` + a menu anchor). Both are pending (the
installer is design-only; Plan U must be re-validated on the v14 Director, Q15 — it is 8 bytes
larger than the one originally patched). See
[2026-12-18-appdoor-installer-app-design](2026-12-18-appdoor-installer-app-design.md).

### 3. Repack with the new rootfs + version

```sh
python3 tools/firmware/rebuild-pkg/rebuild_pkg.py \
    --pkg   <base>/ALLUPD-NAVI.pkg \
    --out   work/door-baked.pkg \
    --mod   Linux_rfs.img=work/rootfs.img \
    --version TG7CMM140-680
```

- `--mod Linux_rfs.img=...` replaces the LRFS rootfs entry with the baked image (re-packs the
  entry `size`/`offset`, recomputes that entry's HASHLISTEX CRC-32).
- `--version TG7CMM140-680` rewrites **every group's** version field — the counted-string the
  update gate compares against the unit's installed version. The version slot is a fixed 32-byte
  region, so the header size and all entry offsets are unchanged. `--group` narrows to one group.
- `bzImage` / `*.sign` / `linux.config_*` stay byte-identical (the tool refuses them — they are
  RSA-signed); an original KEY_REVOKE (if any) is preserved; absence is tolerated.

### 4. Verify (offline)

```sh
python3 tools/firmware/rebuild-pkg/verify_pkg.py --pkg work/door-baked.pkg --crc
```

Expect: HU parse gates pass, TIFF tag intact, no bounds/overlap errors, CRC tally with the
modified `Linux_rfs.img` register updated and every other record (including the `0xffffffff`
bzImage sentinel) unchanged. Cross-check the version by re-reading the header:

```sh
python3 - <<'PY'
import sys; sys.path.insert(0, "tools/firmware/rebuild-pkg")
from pkgfmt import parse_header_region
with open("work/door-baked.pkg", "rb") as f:
    hdr = f.read(4 * 1024 * 1024)
hs, groups = parse_header_region(hdr)
print("header_size", hs)
for g in groups:
    print(" ", g.name, g.version)   # every group must read TG7CMM140-680
PY
```

### 5. Bench (after a verified dump — golden rule)

Flash `door-baked.pkg` through the stock MSC/updater flow on a **bench** unit whose original has a
verified dump + tested restore. Then E2E: insert a stick with a signed app package → consent →
installed → persists across a power-cycle → uninstall. **Do not flash a real unit without a prior
verified dump of that unit** (CONTRIBUTING §7 / roadmap §G).

## Safety

- CRC-32 in HASHLISTEX is **integrity, not authentication** — the rebuilt package passes the CRC
  gates but is not signature-valid for anything RSA-signed (bzImage / configs stay byte-identical).
- The owner **private** key never enters the image, the stick, or the repo; only `owner.pub` is
  baked. Package signing uses `openssl dgst -sha256 -sign owner.priv -out install.json.sig
  install.json` offline.
- Golden rule: no flash on a real unit without a prior verified dump of that unit.
