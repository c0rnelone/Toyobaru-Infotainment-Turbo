# Full-image acquisition evidence for the US v14 head unit

| Scope | Value |
|---|---|
| Unit and region | Toyota GR86 head unit, US firmware. The reference EU unit runs a different build. |
| Firmware | Official GR86 HU A v14 archive. Detailed service-screen trace on `TG1CMM160-980`. Package comparisons include `T41CMM`, `TG1CMM` and `TJ1CMM`. |
| Review date and repository revision | 2026-12-18, `ddec91e` |
| Method | Offline package hashing, filesystem inventory, content comparison, service-screen decompilation and inspection of selected native components. |

**[GAP] A full image of a running stock unit remains unverified.** The inspected service-screen USB export handles diagnostic logs. The separate factory/service image is the strongest lead for reading the installed eMMC in a service session [I]. Its inventory establishes the presence of storage drivers and a block copier [V]. No physical capture or applicable Toyota/Denso acquisition procedure was available in the reviewed material.

## Where the apparent backup paths lead

| Candidate | Evidence and scope |
|---|---|
| Service screen USB export | **[V]** In `VIEW_MODE_SERVICE_DIAG.swf`, the “Export Data to USB” handler belongs to `DIAG_DIAGNOSTICSRECORDER_001Presenter` and opens the recorder export confirmation. Both the Linux and QNX `DiagRecorder` binaries identify DLT log files as export objects. The Linux recorder also identifies archive compression. |
| HMI and persistent-data backup | **[V]** The `Backup.ane` catalog exposes `BackupData`, `DataNameList` and `StorageType`. Its native library reads and writes named, typed PDM records. The QNX `libPDMDBackup.so` exposes PDM initialization and finalization operations. |
| Linux backup-data volume | **[V]** `NAVIHVOS/linux.config_1` gives the Linux guest individual virtual block devices for backup data, application data, logs and root filesystems. It also assigns the USB controller to Linux. **[GAP]** Access to the backup-data volume does not establish guest access to the entire physical eMMC. |
| QNX eMMC patrol | **[V]** The base filesystem's `etc/mdp_config.cfg` names the whole eMMC and specifies a refresh size and patrol interval. `libmdp_emmc.so` contains the refresh operation. The associated file-copy script copies management records into the log partition. **[GAP]** No external disk-image output was identified for this component. |
| Mirror and recovery services | **[V]** The mirror service exposes an updater mirror operation. The recovery client has a process-restart table and restart actions. An external backup is outside the scope of those observed operations. |
| Factory/service image | **[V]** `FHI-sd.ifs` in all three packages contains a block copier, an eMMC driver, a USB mass-storage driver and a FAT filesystem driver. The production hypervisor inventory includes the copier and eMMC driver. The stock guest configuration places the USB controller on the Linux side. **[GAP]** A supported service session for this exact unit, capture coverage and a verified restore remain open. |
| Powered-down storage acquisition | **[I]** External eMMC acquisition is a separate recovery possibility for a qualified lab. **[GAP]** No board-specific physical capture or successful restore was available for this review. This would address the powered-down unit. |

**[V] Search hits with unrelated meanings.** The two literal “eMMC dump” hits in the TG1CMM Linux `magic.mgc` identify Nintendo 3DS image formats. “Raw disk image” strings in the MIME database describe file types. The MIB STD2 toolbox entry in the repository points to another infotainment platform. [Sources list](../../SOURCES.md)

## What the project hook captures

**[V]** The branch hook copies the first MiB of the disk, then walks visible partition nodes starting at partition 1. In a file-backed fixture containing both partitions 0 and 1, the hook returned `COPY_OK=1` and created no partition-0 image. The US hypervisor updater references both numbered nodes. A successful visible-partition copy therefore leaves whole-device coverage unresolved. [Hook source](../../tools/firmware/dump-pkg/hmvup_v8.sh)

**[V] Previously prepared packages differ from the branch.** The provisional US package and three VM staging copies examined in this review embedded the same older hook, which retains a conditional flasher launch. Three other experimental packages shared a different 99-byte hook. A staged package's filename or version label cannot establish which hook it contains. [Current tool behavior](../../tools/firmware/dump-pkg/README.md)

**[V/GAP] Live inventory and timing.** The corrected hook requires a successful `fdisk` inventory for `COPY_OK=1`. No `fdisk` executable was identified in the four extracted TG1CMM QNX trees. The hook logs a start timestamp and lacks a completion timestamp. The current planning rate comes from a diagnostic-log export on the EU unit. Actual partition-copy throughput requires a known byte count and an independently timed transfer. [Budget estimates](2026-12-17-dump-budget-sizing.md)

## Search coverage

- **[V]** The repository revision contained 138 tracked files. The official ZIP was 3,252,581,307 bytes, SHA-256 `bc4ddee1bff7a37d3a8d1c6ce2fb754bb2eea20ad7e15ffc59f5bcf32a3058aa`. It carried three MSOC packages, an audio payload and checksum file, and a release-management CSV. [Release catalog](../catalog/README.md)
- **[V]** Each MSOC package contained 23 entries. The Linux, QNX and hypervisor images and their three group checksum files differed across the families. The other 17 entries matched the TG1CMM reference byte-for-byte.
- **[V]** The TG1CMM Linux inventory had 19,406 entries. The search covered its 2,437,815,265-byte logical file stream, all 65 stock view SWFs and the Director. Nonempty Linux entries were compared across families and changed content was searched. The detailed service-screen trace applies to TG1CMM.
- **[V]** The QNX review covered the TG1CMM QNX6 outer filesystem and 1,020 extracted files across the early, base, hypervisor and engineering images. Corresponding filesystems were expanded and searched for both other families. Eight separately stored or staged package paths were inspected for their embedded hook.

**[GAP] Evidence needed for a full-image claim.** For the factory/service lead, the next evidence is an applicable manufacturer procedure or a physical capture reconciled to independently established device geometry. A full eMMC user-area image accounts for gaps and disk metadata. Boot hardware regions and device-bound protected storage require separate accounting. Snapshot consistency while filesystems are active, restore success, EU behavior and features in factory tools outside the archive remain unverified.
