# iAP2 FileTransfer heap overflow — static RE and VM bench confirmation

**2026-12-19 · US v14 `TG1CMM160-980`.** Distilled from four research reports (sources cited per
section). Sanctioned right-to-repair research on the owner's own vehicle; VM only, never the physical
unit. Work stopped at a crash proof-of-concept — no ROP, no payload, no persistence, no heap grooming.
Legend: `[V]` verified in disassembly or bench observation · `[I]` inference · `[GAP]` not decidable.

## Summary

`iAP2FileTransferHandleRecv` in `libipod-iap2-linklayer.so`, running inside `iap2_service` as **root**
on the Linux guest, reassembles iAP2 FileTransfer session data. It sizes the reassembly buffer from
the first data chunk but clamps every later copy against the wire-declared total only — the allocated
capacity (`record+0x28`) is written but never read for bounds. That mismatch is a real, wire-controlled
heap overflow, confirmed statically and then fired on the VM bench. [V]

## Attack surface and privilege (source: iAP2 write-path investigation report)

- All iAP2 handling is on the Linux (MSOC) guest; the QNX side has no USB host stack (xHCI passed
  through to Linux). `iap2_service` and `iPodPlayerCore.out` process iAP2 as root. [V]
- Mitigation audit: `iap2_service` is **non-PIE (ET_EXEC)**, **no RELRO, no BIND_NOW** (writable GOT),
  NX + stack canary present, no FORTIFY; kernel `HARDENED_USERCOPY` not set. A heap overflow reaching
  the transfer record's indirect-call fields (`call [rbx+0x38]`, `call [rbx+0x48]`) bypasses the stack
  canary. [V]
- The hypothesised "OOB write → patch libc" endgame is **refuted and unnecessary**: libc maps r-x and
  an arbitrary write as root already owns an unverified rw ext4 rootfs (no dm-verity/IMA/EVM). [V]
- **Attribution to a commercial accessory is unproven** `[GAP]`; the composite iAP2-activation →
  USB-mass-storage → factory-updater path still carries the only product-adjacent bench evidence.

## The bug, path by path (source: `investigate-iap2-buffpool-re/report.md`)

- The FileTransfer pool is type 0 ("BuffList"): `Get` is a plain `malloc(len)`, `Return` is `free` — no
  size classes, no slack beyond glibc chunk rounding. [V]
- Transfer records are `malloc(0x60)` heap objects; a session message with a fresh transfer-id both
  creates the record (`calloc(0x28)` node, ≤ 0x80 concurrent ids) and feeds `HandleRecv`. [V]
- The copy clamp uses `expected - received`; capacity at `+0x28` is never consulted. [V]

| Path | Result |
|---|---|
| First chunk, bit1 set, `P1 ≥ E` | safe (E-sized buffer) |
| First chunk, bit1 set, `P1 < E` | sets up the trap: `malloc(P1)`, write ptr at base+P1 |
| Continuation, bit1 set, `P2 < E` | safe (realloc to P2; old data silently discarded) |
| **Continuation, bit1 set, `P2 ≥ E`** | **overflow: memcpy(base+P1, data, E−P1) into a P1-byte buffer** |
| **First chunk, bit1 clear, no setup (E=0)** | **overflow: memcpy(malloc(0), data, P1), unclamped** |

The create-time flag `+0x5e` bit 1 depends on a session field whose runtime value is `[GAP]`, but both
values of the flag reach a distinct overflow, so the gap does not affect the verdict. The write pointer
cannot be repositioned by wire data (no offset field is read). Minimal trigger: three datagrams —
setup declaring `E`, a first chunk `P1 < E`, a continuation `P2 ≥ E`. [V]

## VM bench confirmation (source: `bench-iap2-overflow-poc/report.md`)

A guest-side Python 3.5 ctypes harness loaded the **stock** `libipod-iap2-linklayer.so` (proven to be
the same bytes the live root `iap2_service` maps, via `/proc/581/maps`) and called the real exported
`iAP2BuffPoolInit → iAP2FileTransferCreate → iAP2FileTransferHandleRecv`. Full USB link-layer fidelity
is not achievable in Windows-hosted QEMU (no gadget/usbip/passthrough, no in-guest C compiler), so the
harness feeds datagrams directly; pool malloc, clamp, memcpy, record state machine and callbacks are
all production code. [V]

| Run | Outcome |
|---|---|
| setup E=0x100, P1=1, P2=0x100, cbret=0 | continuation copied 255 B past a 1-byte malloc; EXIT 139 (heap corruption) |
| setup E=0x100000, P1=1, P2=0x100000 | SIGSEGV **mid-copy inside libc memcpy** on a 1 MiB OOB copy |
| setup E=0x100, cbret=1 | progress callback freed the buffer; continuation memcpy'd to NULL → SIGSEGV |
| nosetup P1=0x100 (bit1 clear) | 256 B unclamped into `malloc(0)`; EXIT 139 |

The separate driver process crashed on every overflowing run; `iap2_service` itself (PID 581) was
unaffected because the harness is a separate process — on the wire path the same overflow runs inside
`iap2_service`. The "more data than expected" DLT clamp branch executed on every overflowing run (no
DLT consumer attached, so its text was not observed — an observation limitation, not a negative
result). QEMU ran under `-accel tcg` (WHPX fails on this host). [V]

## Deeper bench (planned; source: `bench-iap2-overflow-deep/work/plan.md`)

A follow-up plan scopes exhaustive characterization — maximal real-process fidelity via a usbredir
gadget presenter, overflow-length cap (static MTU + empirical), heap-adjacency and grooming
reliability, and PC-control proof at marker scope — while reconfirming `iap2_service` has no
`Restart=` (systemd default `Restart=no`). It explicitly **stops at PC-control proof**: no ROP chains,
payloads, persistence, or generalized exploit tooling. In-guest USB gadget on the stock kernel is a
documented dead end (no UDC driver can bind; `CONFIG_USB_DUMMY_HCD`/`USBIP_CORE` unset). [V for the
environment facts; the deep bench report itself is not yet written.]

## Owner-facing notes

- If the owner ever patches: clamp the copy to `min(payload_len, expected-received, capacity-received)`
  using the existing `+0x28` field, and reset `+0x18` in the realloc branch to fix the silent
  data-loss bug.
- Platform hardening: run `iap2_service` non-root and enable RELRO/BIND_NOW + FORTIFY to downgrade the
  primitive from "PC control as root" to "controlled crash".
- Treat any USB "activation" gadget as untrusted: the richest iAP2 parsers run as root with 2017-era
  mitigations.
