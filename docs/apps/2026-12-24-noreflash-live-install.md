# appdoor — no-reflash live install (VM verification)

2026-12-24 (test run 2026-12-23) · VM with the factory multi-disk disk set · no bench.

## What this verifies [V]
The appdoor installer can place an app into the **live** Linux rootfs and the install **survives a
power cycle** — no reflash required. Verified end-to-end in the VM: install → power-cycle → app still
present and the daemon autostarts.

## Route [V]
1. Boot the HU Linux guest from a factory-layout disk set whose rootfs is **pre-install** (no
   appdoor). The clean base was confirmed: `/usr/bin/appdoor`, `/etc/appdoor`, and the
   `VIEW_MODE_APPDOOR` HMI files all absent.
2. Obtain a root shell on the guest through the debug door (see the [storage map & live
   door](../access/2026-12-20-linux-storage-map-and-live-door.md)).
3. Install appdoor into the live rootfs: daemon binary + `appdoor.service` (plus its enable
   symlink), the `VIEW_MODE_APPDOOR` SWF + descriptor into `hmi_contents`, and the 30 AllWords locale
   XML under `resource/allWords/Appdoor/`.
4. `sync`, then power-cycle the guest.

## Result after power-cycle [V]
- `/usr/bin/appdoor`, `/etc/appdoor/owner.pub`, `appdoor.service` and its
  `multi-user.target.wants` symlink: present.
- `VIEW_MODE_APPDOOR.swf` (19075 B) + `VIEW_MODE_APPDOOR-app.xml`: present. AllWords: 30 XML present.
- `systemctl is-enabled appdoor.service` → `enabled`; `is-active` → `active` (daemon autostarts).
- The debug-door changes (gate + `authorized_keys`) also persisted across the cycle.

## What this does NOT prove [GAP]
- **Real EU unit** (`TG7CMM130-680`): everything here is the VM corpus. The EU-specific root path and
  on-device behaviour are untested.
- An actual **SSH login** over the door was not exercised in this run (the VM boots without a network
  device); persistence of the door files was verified, not the login itself.
- The **on-screen render** of the installed view in this VM (the view was installed, not visually
  confirmed in this run).

## Relation to other install routes
This is the **live-install** route (write into the running rootfs). It is distinct from the
door-baked package route ([bake recipe](2026-12-18-appdoor-bake-recipe.md)) and the updater-package
route. See the [appdoor persistent-install design](2026-12-18-appdoor-persistent-install-design.md)
and [worked example](2026-12-23-appdoor-worked-example.md); the door mechanism is documented in the
[storage map & live door](../access/2026-12-20-linux-storage-map-and-live-door.md) note.