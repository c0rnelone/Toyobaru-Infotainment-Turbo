# appdoor — persistent app-install daemon (install, uninstall, resources)

Userspace daemon for the HU Linux guest that installs `VIEW_MODE` SWF apps
from a USB stick into the `/data/apps` store, with consent-gated commits,
anti-bootloop safe mode, and flock single-instance. It also handles consented
uninstall and publishes a resources snapshot (RAM, CPU, store space) for the
HMI. Static C, zero runtime dependencies (the stock rootfs has no jq etc.).

The compiled binary is not committed — build from source (below).

## Build & test

```sh
make          # gcc -static -O2 -w -o appdoor appdoor.c
make test     # bash test_host.sh  (sandbox /tmp/ad-test, 45 checks)
```

`test_host.sh` honours `$AD` (binary path) and `$SB` (sandbox root) overrides.

## Store layout (`/data/apps/`, uid/gid 7000 = ivilinux)

| Dir | Role |
|---|---|
| `inbox/<pkg>/` | copy from stick (unverified); purged at boot |
| `staging/<pkg>/` | verified, awaiting consent; purged at boot |
| `active/<app-id>/<version-sha8>/` | committed releases (immutable) |
| `requests/` | consent requests (mode 777) |
| `state/` | manifest + dedupe state |
| `log/` | `appdoor.log` |

## Pipeline

Stick `APPDOOR/apps/<pkg>/` → validation (package-folder charset, id charset,
relative-path traversal, per-file sha256, entry presence, size quotas) → stage
+ `.appdoor-meta` → consent request → commit: `active/<id>/<version><sha8>/`
+ atomic manifest rewrite + fsync. Boot GC purges inbox/staging and reclaims
unreferenced releases. Version guard via `strverscmp`: same or older version
than the active one → skip.

## Uninstall

The HMI writes `requests/<app-id>.uninstall` whose body is the release the user
saw (release-bound consent). The daemon removes the app only if that release is
still the active one: manifest rewrite + atomic rename first, then the release
directory. A crash in between leaves an unreferenced release, which boot GC
reclaims. The request is one-shot (consumed whether applied or rejected). A
stick that is still plugged offers the package again as staged; installing it
needs a new consent.

## Resources snapshot

Each pass writes `state/resources.json` (RAM from `/proc/meminfo`, CPU busy %
from `/proc/stat` since the previous pass, space on the store's filesystem from
`statvfs`; `-1` = unreadable). The HMI sandbox cannot read `/proc` itself, and
ignores a snapshot older than two minutes.

## Safety

- **Package folder names are charset-validated before any shell use.** The
  folder name from the stick is interpolated into the openssl verify command;
  a name containing a quote or other shell metacharacter is rejected up front
  (`valid_pkgname`), so it can never break out of the quoted command.
- `SAFE_MODE`: `DISABLE_ALL` marker → quarantine + log (anti-bootloop).
- `flock` single instance; a second instance is refused.
- Dedupe table: staged packages are not re-copied after restart.
- Signature (optional in dev): presence check of `install.json.sig`; `--require-sig`
  enforces it. When `/usr/bin/openssl` is present in the image, ingest-time
  verification runs against the owner public key (ECDSA P-256); override the
  pubkey path with `--pubkey FILE` for host/VM testing. Where openssl is
  absent, verification is deferred to bake time. Unsigned packages are
  accepted by default in the dev posture (`--require-sig` to enforce).
  The private signing key never goes into the image or the repo.

## CLI flags

`--store DIR` `--stick-root DIR` `--once` `--dev-consent` `--require-sig`
`--store-cap-mb N` `--reserve-mb N` `--max-pkg-mb N` `--max-file-mb N`
`--interval-min-ms N` `--interval-max-ms N` `--no-boot-purge`

## systemd unit

`appdoor.service` (baked variant): `User=ivilinux`, `Restart=on-failure`,
`Nice=19`, `IOSchedulingClass=idle`, after `local-fs.target`. Inert in VMs
that boot with `init=/bin/sh`.