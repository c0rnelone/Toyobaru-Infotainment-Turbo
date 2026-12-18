# Appdoor — persistent app-install channel (design v2)

| | |
|---|---|
| Unit | TG7CMM130-680 (EU reference HU) |
| Base firmware | official v14 (package groups declare `T41CMM162-480`) |
| Date | 2026-12-18 |
| Status | **DESIGN (phase 1)** — nothing built or flashed yet |
| Sources | official v14 ZIP parse, F41/v14 LRFS image probes, QEMU VM, `soft_vup` RE, toolchain notes |
| Related | `docs/updater/README.md` (package format, version ladder, gates) · `docs/wireless-aa/README.md` (P2 track) · `docs/architecture/README.md` (VM) · issue #43 (app isolation) |

## 1. Goal and scope

- A persistent channel to install/uninstall HMI apps (AIR SWF views) **without reflashing**, after a first custom flash bakes the door into LRFS.
- **P1 = door only** (low risk, validates the channel). **P2 = door + wireless AA** (separate bench gate; see `docs/wireless-aa/`).
- Delivery channels: USB stick (MVP) → WiFi softAP from a companion gadget (phase 4) → iAP2/EAP on hold (no write sink; see `docs/hardware/README.md` §iAP2).
- The first custom flash rides the official MSC/updater flow from a PC or companion gadget (USB-gadget MSC verified on this HU); the door itself is part of that flash's LRFS payload.
- Safety precondition (owner rule, non-negotiable): **verified full dump of the unit before any flash**. Execution scheduled for phase 3 (bench); deferred by owner decision on 2026-12-18.

## 2. Verified platform facts (probes 2026-12-18)

- **Version gate**: each package group carries a 13-char version counted-string (charset `[-0-9A-Z]` without I/O/Q); the updater compares chars 6..12; package ≤ current → silent `NO_UPDATE` (anti-rollback); `ZZZZ…Z` forces an update but rejects resume. [V — RE `soft_vup` + pkg parse]
- **Official v14 GR86 package declares `T41CMM162-480` in all 3 groups** (NAVIVRFS-class QRFS/LRFS/HVOS). [V — parse of official ZIP, 2026-12-18]
- **Version files inside LRFS**: `usr/etc/version/linux/{msoc_ver, linux_ver, pver, .linux_ver_factory}`. In the v14 BRZ image `msoc_ver` = `F41CMM162-480`. Consumers of `msoc_ver`: `soft_vup`, `sinf_linux`, `cleanup_coredump.sh`. [V — grep]
- **Manifest pipeline**: `usr/etc/component_manifests/manifests_db_update.sh` regenerates `Manifests.bin` (`prcm_manifest_db_writer -c <manifest dir>`) and `StartupFile.bin` (`-s component_launcher_static_startup_accon.xml`), remounting `/` rw around it. The writer is an x86-64 Linux binary (runs on host/VM). A new component (e.g. `telwifi` for P2) = XML + regenerate offline. [V]
- **USB sticks**: udev rule `20-auto-mnt-usb.rules` → `mount_chk.sh` mounts `/media/usb-*` with vfat options `defaults,relatime,utf8=yes,gid=7000,umask=000` → readable/writable by group ivilinux (uid/gid 7000). `automounter.conf` blacklists `sd*`/`vd*`/`mmcblk*` → USB media only via the udev path. [V]
- **/data**: separate vdd ext4, **not rewritten by the updater**; `blockmount_data.sh` ends with a `chmod 757` fallback → writable by ivilinux. `/data/tel` is wiped every boot (the store must live elsewhere). /data is shared with factory services (PDM, tel, swupdate staging) — filling it breaks native functions. [V]
- **Archive tools in LRFS**: unzip, zip, tar, busybox, lz4, xz, cpio. busybox ships **no jq** → the daemon is planned as a small static C binary. [V]
- **`adobeair.service`**: User/Group=ivilinux, WatchdogSec=120, Restart=always, NotifyAccess=all. **No StartLimit\* in the unit** → system defaults apply (burst 5 / interval 10 s): 5 immediate crashes = service failed, HMI dead until the next power cycle. The watchdog protects hangs, not boot crashes → defensive manifest parsing in the launcher is primary. [V]
- **OpenSSL 1.0.2l present in LRFS** (`usr/bin/openssl` + `libssl/libcrypto.so.1.0.2`): ECDSA/RSA verification possible in-image; **Ed25519 not available** (needs 1.1.1+; only via a static library). [V]
- **EU-disabled feature views present in the image**: `VIEW_MODE_AUDIO_SXM`, `VIEW_MODE_SXMTRAVELLINK` (swf + app.xml). SXMTRAVELLINK is a registered mode with a factory tile (TravelLink button in the apps menu) → candidate door entry point. No CarLife/WeLink third-party swf in the image. [V]
- **PRCM startup plans already reference `telwifi`** (`component_launcher_static_startup_{accon,kenpro,emergency}.xml` + `StartupFile.bin` + `reset_exclusion.list`) — the wireless AA port misses only manifest + units + libs. [V]
- **v11 official ZIP (2022)** ships `MSOC/T41CMM/` + `MSOC/TG1CMM/` payloads only (no `TG7CMM` EU folder). [V — zip meta]
- **Version-ladder published numbers** (chars 6..12): `121-870` (v10) · `132-180`/`130-680` (v11) · `152-380`/`150-880` (v13) · `162-480`/`160-980`/`040-480` (v14). Unit current: `130-680`. [V — public ladders + unit menu/DLT]
- Toolchain: `amxmlc` (AIR SDK 32) compiles SWF v21 format-identical to the HU's; FFDec available for Director inspection. [V — see `2026-12-13-app-development-and-installation.md`]

## 3. Architecture (design proposal — not built)

### 3.1 Store layout (`/data/apps/`)

```
/data/apps/
  inbox/<pkg-id>/                # copy from stick/wifi (unverified); PURGED at boot
  staging/<pkg-id>/              # verified, awaiting consent; PURGED at boot
  active/<app-id>/<release-id>/  # immutable release: release-id = <version>-<sha8>
  requests/                      # launcher approvals (daemon is the only reader)
  state/                         # loading sentinel, lrfs_version, SAFE_MODE
  manifest.json                  # SINGLE source of truth (schema_version, apps[], status, crash_count)
  log/                           # rotated
```

Stick layout (root): `APPDOOR/index.json` + `APPDOOR/apps/<pkg-id>/{view.swf, install.json, install.json.sig}`. v1 = loose files; v2 = .zip (zip-slip + size limits enforced). `install.json`: `{id, name, version, entry, files:[{path, sha256}], director_build}`.

### 3.2 Install pipeline and commit protocol

Single commit point = the `manifest.json` rename:

1. Copy in a subprocess with timeout (stick removal → EIO/D-state must not hang the daemon); sha256 **always over the inbox copy** (never over `/media`: TOCTOU); → staging.
2. fsync all files + the staging directory.
3. `rename(staging/<pkg>, active/<app-id>/<release-id>)` + fsync(`active/<app-id>`).
4. `manifest.tmp` (pointing at the release-id) → fsync(fd) → rename → fsync(`/data/apps`).
5. Delete the previous release (upgrade).

Power cut at any step: either the manifest is intact or the new release is active; boot GC resolves. Boot behavior: purge `inbox/` and `staging/` entirely (pending packages are re-offered from the stick); GC unreferenced `active/` dirs; entries with missing files → `status=broken`. **Never** "resync the manifest by scanning active/" (that would resurrect uninstalled apps).

### 3.3 Daemon (`appdoor`)

- Small static C binary (busybox has no jq). **Plain systemd unit, NOT PRCM**: factory PRCM policies could escalate a daemon failure into a unit reset (`reset_exclusion.list` suggests component failures can trigger resets) [I]. Unit: `Restart=on-failure`, `Nice=19`, `IOSchedulingClass=idle`, `MemoryMax` if supported; outside the critical boot path.
- `flock /data/apps/.lock`; serialized queue (one job at a time); **daemon = sole writer** of `active/` and `manifest.json`; the launcher only writes `requests/`.
- Poll dedupe: in-memory state `(mount_point, pkg_id, sha256(install.json))` → {staged|installed|dismissed|rejected}; a plugged stick is never re-ingested; poll with backoff (not a fixed 2 s; inotify if busybox provides it).
- Quota: `statvfs(/data)`: free ≥ 2× package size + max(256 MB, 10%); total store cap (~200 MB); log rotation. /data is factory-shared (§2).
- Input sanitization: id regex `^[a-z0-9][a-z0-9_-]{1,31}$`; `entry` must be inside `files[]` and end in `.swf`; no `..`/absolute paths/symlinks in `files[].path`; zip v2: zip-slip + decompressed-size limit.

### 3.4 Load path (option A primary, B fallback)

- **A (no root)**: the baked door is a minimal launcher view at a registered ID (reuse SXMTRAVELLINK pending Q1, or a new ID). The launcher lists `manifest.json` and loads apps via `FileStream` → ByteArray → `Loader.loadBytes(ctx)` with `ctx = {applicationDomain: child of currentDomain, allowCodeImport: true}`. Direct `Loader.load(URLRequest("/data/..."))` is expected to fall into the non-application sandbox (SecurityError, no AIR APIs) [I — AIR 2015 semantics; **Q2 in the VM tests both variants: hard gate before freezing A**].
- `loader.uncaughtErrorEvents` → unload the app and mark it; the launcher must never crash (defensive manifest parsing — StartLimit defaults, §2).
- App contract `IAppdoorModule {init(ctx); dispose()}`: the launcher passes context; apps do not touch Director directly; **one app loaded at a time**; `dispose()` before unload (FP 11.8 leaks: stage listeners/singletons keep the app alive; `unloadAndStop(true)` does not guarantee release).
- Mandatory namespace `appdoor.<id>.*` (parent-first classloader delegation: a same-named parent class wins silently); installation-time rejection of checkable collisions with Director classes.
- `meta.json` declares `director_build`; the daemon stores the LRFS version + Director20FHI hash each boot; mismatch → disable the app + reconciliation screen (prevents crash loops after a base update).
- **Never auto-launch apps at boot or on door open**: the launcher always shows its list first.
- **B (bind-mount over LRFS paths) fallback only if**: (1) Q2 shows neither load nor loadBytes works; (2) deliberate replacement of a specific factory view; (3) bench shortcut — bind-mount the launcher over the SXMTRAVELLINK swf to validate the channel before touching Director. B adds a root helper, fixed per-app slots, boot ordering, and EBUSY on uninstall.

### 3.5 Recovery / safe mode (anti-bootloop)

- Per-app launch sentinel: write `state/loading=<id>@<sha>` (fsync) before `loadBytes`; clear after ~10 s stable or clean unload; if present at boot → crash counter; after N=1..2 crashes → automatic quarantine (`status=disabled` + notice in the door view).
- Daemon global watchdog: adobeair restarts (systemctl NRestarts [?] or launcher heartbeats) ≥3 in 3 min → create `state/SAFE_MODE` → the launcher loads nothing. Exit = explicit action in the door view.
- Stick sentinel: `APPDOOR/DISABLE_ALL` → the daemon disables all apps before the HMI loads anything (no consent; executes no code).
- Last resort without stick: hold the door title 5 s → disable everything [requires the HMI to paint].
- Factory units are not modified (StartLimit defaults stand; change only if necessary).

### 3.6 Security and trust model

- **Signature from day 1**: `install.json` signed offline; public key baked into LRFS (`/etc/appdoor/owner.pub`); ECDSA P-256/RSA with the in-image OpenSSL 1.0.2l, or ed25519 via a static library. Unsigned packages are rejected (or a "developer mode" activable from the door view that switches itself off). For the WiFi phase the signature is **mandatory** (anyone controlling the gateway could serve packages).
- **Approval bound to the content hash**: the consent action writes an approval file in `requests/` containing the approved sha256; the daemon re-verifies that hash at commit time (closes the TOCTOU window between verify and commit — any ivilinux process, including an installed app, could otherwise mutate staging).
- Consent UX shows the signer fingerprint or "signed: yes/no", not a raw 64-char hash.
- Residual risk (documented): an installed SWF runs as ivilinux with `CommandExecution.ane` (`system()`) available → trust model = whoever has physical access to the stick/device. Deep app isolation remains open (issue #43). Optional hardening (non-MVP): a dedicated `appdoor` user owning `/data/apps` (755), launcher writing only `requests/`.
- Install/uninstall **only while stationary**; apps receive a driving-state contract (factory views respect driving restrictions [I] — the launcher/apps do not inherit them).

### 3.7 Director integration strategy

- **Prefer an ABC bytecode patch** at the two touch points (door mode registration + menu tile in a free apps-menu slot, y=271) over a full FFDec recompile: decompile/recompile loses information (closures, typing, ASC metadata/optimizations). Full recompilation only with a regression pass over **all** factory modes.
- Menu tile entry depends on Q1 (TravelLink tile visibility in EU).
- **Deep dive (2026-12-18): [installer-app HMI design](2026-12-18-appdoor-installer-app-design.md)** — stock-app skeleton replication, Plan U registration re-verified against the v14 Director (size mismatch → redo), anchor options A1–A3 (apps-menu button recommended), daemon IPC over localhost HTTP, questions Q10–Q16.

## 4. Versioning and update path

- **Decision (owner, 2026-12-18): the custom package declares `TG7CMM140-680` in all 3 groups** (QRFS/LRFS/HVOS alike — the gate may read any of them). Above the unit's current `130-680` (installs), below every published number (`150-880`/`152-380`/`160-980`/`162-480` → the official TSB path stays open). Prefix `TG7CMM` = EU style; the gate compares chars 6..12 only.
- Why `140-680` and not the pipeline's current `132-980`: zero collision with published numbers + iteration headroom (`141-xxx`..`149-xxx`) for P1→P2. Any value in (`130-680`, `150-880`) satisfies the constraints.
- **Rejected alternative**: declaring above published (base+ε, e.g. `162-481`) — it protects against dealer campaigns and same-base reflashes, but could silently reject a plausible EU TSB (`160-980` < `162-481`); the owner priority is TSB uptake ("if a TSB ships tomorrow, it must install").
- **Accepted cost**: an official/campaign flash above the declared version rewrites LRFS → the door disappears; /data apps survive; reopen by reflashing a custom re-based on the new official (pipeline parameterized by base; v11–v14 ZIPs on hand). `ZZZZ…Z` = emergency only (rejects resume; unverified in this updater build).
- **Decoupling hypothesis [I] (open — RE item)**: the gate string (pkg group header) and the LRFS version files (`msoc_ver` etc.) are separate artifacts, and `soft_vup` reads `msoc_ver` from LRFS (§2). A custom LRFS controls its own version files → the package could declare `140-680` for the gate while the in-image files keep the unit's current string (display continuity, and possibly the gate's "current" source). The exact coupling — what `ver_before` reads, whether the install flow rewrites `msoc_ver`, what `PGVERCHK.DAT` records (`before@0x30`/`after@0x54`) — is **[GAP]**: RE `soft_vup` + PGVERCHK trace + bench (Q6/Q7/Q9).
- Pipeline actions: add a `--version` override to `rebuild-pkg` (all 3 groups); parameterize `build_pkg_v2` `TARGET_VERSION` (currently `132-980`; decision value `140-680`). The rebuild pipeline was proven on a real 4,339,236,930-byte v14 trial (structure/CRC verify pass).
- Verification before baking: strcmp-vs-numeric semantics of the chars 6..12 comparison; other consumers of the version string (grep LRFS/QRFS); per-group comparison expectations.

## 5. VM verification plan (phase 2 — no hardware)

- Bench: QEMU VM boots the v14 HVOS kernel + rootfs image (`init=/bin/sh`; service stack started manually). Two virtual USB sticks are attached as `usb-storage` from host directories → **stick removal is real** (`device_del` via the QEMU monitor → EIO path in the guest). Sticks are edited from the host, never from the guest console.
- **Testable in the VM**:
  - Daemon E2E: pipeline inbox→staging→active→manifest, upgrade v1→v2 (same id), uninstall, reboot persistence, dedupe, quota, sanitization rejections.
  - Fault injection: stick removal mid-copy; `kill -9` of the daemon at each pipeline step; power cut (monitor reset) → boot GC/quarantine/manifest consistency.
  - Quarantine + SAFE_MODE with crasher/infinite-loop/memory-consumer test SWFs; `DISABLE_ALL` sentinel.
  - Boot of a door-baked rootfs copy (surgery offline on the host; the live image is never mounted rw while the VM uses it).
  - Q2 (loadBytes vs load) if AIRPlayer starts headless (the VM video bridge is partial).
- **NOT testable in the VM (bench required)**: the real MSC/USB scan flow (documented negative in the VM: scan tuples unanswered, no `/data/swupdate` activity); the version gate against real unit state (PGVERCHK/`ver_before`); CSR WiFi/BT (no chip in QEMU); real /data permissions and free space; HMI rendering/touch; the gate-3 on-screen confirmation («Se ha detectado una actualización de software. Pulse OK» — "A software update has been detected. Press OK"); A/B slot fallback (vda/vdb).
- Test-package battery: Hello; exception-thrower; infinite-loop; memory-consumer; bad hash; path traversal (`../`); duplicate id; upgrade v1→v2; oversized package.

## 6. Open questions

- **Q1** (FFDec): TravelLink tile visibility in EU; whether Director persists the last mode (boot restore).
- **Q2** (VM): `loadBytes`+`allowCodeImport` vs `load` — hard gate for option A.
- **Q3** (bench): real /data permissions + factory free space; mount options (data=ordered? barriers).
- **Q4** (bench, P2): CSR SoftAP without the BT-kill scripts; wireless AA without BT.
- **Q5**: `prcm_manifest_db_writer` execution on the host (P2 only).
- **Q6** (bench): menu/DLT display after the custom flash — which version string is shown.
- **Q7** (bench): `PGVERCHK.DAT` records; effect on future update logic (deltas, verchk).
- **Q8** (bench): MSC update path with a broken HMI (if the update trigger depends on Director, a bad patch kills stick-based recovery); A/B slot fallback on boot failure.
- **Q9** (RE offline): version-comparison semantics (strcmp vs numeric); version-string consumers; `msoc_ver` coupling (§4).

## 7. Phases

1. **Design** (this note) — done 2026-12-18.
2. **VM prototype** — daemon side **executed 2026-12-18**: static-C daemon MVP (26/26 host tests), door-baked rootfs image, VM scenarios green (consent accept/reject, upgrade, `DISABLE_ALL`→SAFE_MODE, flock, single-instance, hot-unplug survival, power-cut persistence + boot purge/GC, post-reset install E2E). Internal runbook + image (not versioned). Launcher SWF / Q2 (`loadBytes`) still open — no HMI rendering on the lab host.
3. **Bench**: verified dump first (owner rule), golden-image flash via stick MSC, menu/tile check, install E2E, uninstall, persistence.
4. **WiFi channel**: companion-gadget softAP + HTTP poll; signature mandatory. (HU-side station mode unverified — see the [wireless-AA observation](../wireless-aa/README.md).)