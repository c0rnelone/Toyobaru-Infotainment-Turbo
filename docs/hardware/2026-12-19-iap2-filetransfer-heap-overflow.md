# iAP2 FileTransfer heap overflow — research summary

**2026-12-19 · researched against US v14 `TG1CMM160-980` artifacts. Sanctioned right-to-repair
research on the owner's own vehicle; offline/emulation only — never the physical unit.**
Legend: `[V]` verified in disassembly or bench observation · `[I]` inference · `[GAP]` not decidable ·
`[E]` external claim, not verified on our unit.

## Summary

The head unit's iAP2 FileTransfer channel — the same session channel used for cover-art style file
transfers from a connected phone or adapter — is reassembled by `iap2_service`, which runs as **root**
on the Linux guest. Reassembly sizes its buffer from the first data chunk but clamps every later copy
against the wire-declared total only; the allocated capacity is never consulted for bounds. That
mismatch is a real, wire-controlled heap overflow, confirmed statically and then fired on the
emulation bench. [V]

At the level this repository documents: a crafted transfer sequence can drive an out-of-bounds heap
write with attacker-influenced length inside a root process — the vulnerability class that the public
68RG repository describes as "cover-art file transfer → OOB write as root". [V] for the class; [E]
for 68RG's specific chain. Whether a commercial accessory product uses this exact path is **unproven**
[GAP].

## What was verified, and how far

- Static RE of the stock library — byte-identical to what the live root service maps — plus an
  emulation bench that drives the real exported reassembly code: every overflowing run ended in heap
  corruption or segfault, including an out-of-bounds copy that faulted mid-`memcpy`. [V]
- Mitigation audit: the service runs non-PIE with NX and a stack canary, but **no RELRO/BIND_NOW**
  (writable GOT) and no FORTIFY; a heap overflow reaching the transfer record's indirect-call fields
  bypasses the canary. [V]
- The "OOB write → patch libc" endgame is **refuted and unnecessary**: libc maps read-only-execute,
  and an arbitrary write as root already owns an unverified rw rootfs (no dm-verity/IMA/EVM). [V]
- Scope of this repository's work: **crash/overwrite proof-of-concept in emulation.** No ROP chains,
  no payloads, no persistence, no heap grooming and no exploit tooling are documented or published
  here. Deeper reliability work (real link-layer fidelity, heap-adjacency control) is out of scope
  for this repository. On physical hardware a failure is RAM-only: a ~3-minute power cycle clears it. [I]

## Remediation (owner-facing)

- Clamp every reassembly copy to the allocated capacity — `min(payload, expected-received,
  capacity-received)` — and fix the silent data-loss bug in the realloc branch (the received counter
  is not reset there). [V]
- Platform hardening: run the iAP2 service non-root and enable RELRO/BIND_NOW + FORTIFY — that
  downgrades the primitive from "control flow as root" to "controlled crash". [I]
- Treat any USB "activation" gadget as untrusted: the richest iAP2 parsers run as root with
  2017-era mitigations. [I]

## Provenance and public comparison

Distilled from internal research reports (private, not versioned per CONTRIBUTING). Public
comparison: the 68RG repository describes the same vulnerability class at summary level and ships
trigger firmware for it [E]; its trigger-device list (jailbroken iOS, M-series Mac, ESP32, RPi) is
consistent with our wire-controlled finding.
