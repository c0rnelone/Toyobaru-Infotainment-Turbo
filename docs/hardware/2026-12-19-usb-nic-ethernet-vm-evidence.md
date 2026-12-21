# USB-NIC / Ethernet VM evidence vs the SSH-over-USB claim

**2026-12-19.** Distilled from internal research reports (private, not versioned per CONTRIBUTING). Companion to
[2026-12-18-us-v14-ethernet-interfaces.md](2026-12-18-us-v14-ethernet-interfaces.md), which maps the
three named interfaces (`eth_inter`, `eth_exter`, `eth_debug`) from the shipped image. This note
records what the live VM experiments actually demonstrated about a USB-Ethernet adapter and an SSH
session, and where the earlier "persistent SSH read/write over USB Ethernet" claim exceeds the
evidence. Packet captures and large binaries from the experiment folders are not committed.
Legend: `[V]` verified from cited artifacts · `[I]` inference · `[GAP]` not decidable from the evidence.

## Scope of the check

A fresh archive/document check plus independent reading of existing VM logs, then two live guest
experiments on the prepared US v14 factory-display VM (QEMU 11.1.0). No vehicle or physical adapter
was connected; no custom package was built or flashed. [V]

## Stock update media (bounds the FAT32 proposal)

- The local official ZIP (SHA-256 `bc4ddee1…3058aa`) verified against the recorded manifest; all six
  members decompressed with a passing CRC check. [V]
- Each of the three stock `ALLUPD-NAVI.pkg` members is **4,339,236,930 bytes**, larger than FAT32's
  4,294,967,295-byte single-file maximum. A stock package cannot sit on FAT32 as one file; any
  owner-built partial package must be small enough (the 2-group SSH package is ≈3.71 GB, which does
  fit). [V]
- Toyota T-SB-0110-24 Rev1 pages 7/9 specify NTFS for Toyota's USB update, and its procedure covers a
  flash drive only — no SSH or SFTP service. [V]

## USB-NIC hot-plug on the running guest

A QEMU `usb-net` adapter (`0525:a4a2`, "RNDIS/QEMU USB Network Device") was hot-plugged on the guest's
emulated xHCI, on a private virtual hub with no peer/DHCP/uplink. Both runs gave identical readings:

| Guest observation | Before plug | 5 s after | 35 s after | 5 s after unplug |
|---|---|---|---|---|
| Adapter in USB sysfs | No | Yes | Yes | No |
| Network interfaces | 2 | 3 | 3 | 2 |
| Driver bound | — | `cdc_ether` | `cdc_ether` | — |
| Adapter admin state | — | Down | Down | — |
| IPv4 on adapter | — | 0 | 0 | — |

Plugging a generic USB NIC auto-creates an interface and binds `cdc_ether` on kernel
`4.9.52-i915-gvt_qnx-gbee1507`, but the sampled guest showed **no automatic IPv4 connectivity** and
the interface stayed administratively down. The experiment did not exercise an ASIX/Realtek chipset,
physical wiring, SSH auth, or file transfer. [V]

## SSH reachability

- **Guest loopback:** a client inside the VM reached `127.0.0.1:5657`; systemd started the
  per-connection daemon, which returned `SSH-2.0-OpenSSH_7.3`. SSH answers; credentials and filesystem
  permissions were not tested. [V]
- **USB path:** the host's forward to the virtual NIC's expected guest address received zero bytes
  before reset; the capture held one ARP request, no reply, no TCP. Because the USB interface was
  administratively down with no IPv4 address, the forward destination was unassigned. IPv4 SSH through
  the virtual USB adapter was **unreachable in the observed configuration**. [V]

## Independent control (QEMU/model is not the fault)

Booting Alpine 3.22.8 on the same Windows QEMU 11.1.0 with the same xHCI/USB-net/user-network settings
carried a full SSH exchange end to end — DHCP lease `10.0.2.15/24`, a unique OpenSSH 10.0 banner in
the capture. The Windows host, QEMU USB-Ethernet model, DHCP server and loopback forward therefore
work; the GR86 guest's interface stayed down for guest-side reasons (no auto-DHCP on `cdc_ether`),
not a host/emulator defect. [V]

## Storage persistence vs SSH write access

VM console transcripts show a marker written to `/data`, `/pdm` and `/log` and read back after a cold
boot (persistence across the recorded VM cold boot [V]); a later run remounted all three read-only
(`Read-only file system`). Both operations ran through the **guest console**, so they establish
nothing about an SSH account's ability to write those paths. A retained file and the ability to change
it later are separate observations. [V]

## Bottom line

The artifacts establish stock-archive identity, the FAT32 single-file limit, that a generic USB NIC
enumerates and binds `cdc_ether`, that SSH answers on guest loopback, and that three volumes retained
a file across a VM cold boot. They do **not** show a physical-unit custom-update completing, an SSH
session authenticating over USB Ethernet, or that session writing and reading back a file. The earlier
"persistent SSH read/write over USB Ethernet" conclusion exceeds these observations. Package
acceptance, authenticated access over a physical adapter, and persistent writes by that account all
remain `[GAP]`.
