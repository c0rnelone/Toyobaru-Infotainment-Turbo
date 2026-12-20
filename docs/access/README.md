# Access — root access routes to the HU

Living doc for the access section: how a root shell on the head unit can be reached, what is
verified versus externally claimed, and what access unlocks for the project goals (apps,
Android Auto, wireless CarPlay).

## Current state

- **Our record [V]:** two routes documented by the project —
  - SSH-enabling offline update package: path, build, gates, and one hardware-attempt failure
    analysis ([2026-12-19 note](../updater/2026-12-19-ssh-enabling-package-path.md)).
  - iAP2 FileTransfer heap overflow: static RE + VM crash proof-of-concept + mitigation audit
    ([2026-12-19 note](../hardware/2026-12-19-iap2-filetransfer-heap-overflow.md)). Work stopped
    at the crash PoC — no ROP, no payload, no persistence.
- **External source [E]:** the public repo `hp3721/68RG` describes both routes in more depth
  (full chain to root SSH, ESP32 trigger firmware, dealer-menu gesture, NTFS constraint,
  32×'Z' version sentinel), plus a working wireless CarPlay demonstration and an A14 emulator.
  Mapped, tagged and scoped in the [2026-12-20 note](2026-12-20-root-ssh-access-routes.md).
  No code, offsets or binaries were taken from it.
- **Applicability to our EU unit [GAP]:** external observations are USDM `TG1CMM` (reported
  elsewhere: `T41CMM`, `TJ1CMM`, `FG1CMM`); the EU `TG7CMM130-680` unit is unverified for both
  routes.
- **Owner direction (2026-12-20):** priority for what access unlocks — apps first, then Android
  Auto, then wireless CarPlay. The planning home is the roadmap's owner-backlog workstreams
  (PR #94): debug access door, update resilience, phone-side delivery, hardware profile. This
  section feeds them with the [V] record and the external-source mapping.

## Open questions [GAP]

- EU-unit applicability for both routes (stack check against the EU image before any bench work).
- The `sign_size == 0` (dormant signature verification) and 32×'Z' force-update sentinel claims —
  verify against our package RE and gate simulations.
- Dealer-menu gesture on EU units; TCP/5657 firewall persistence across power cycles.
- Route decision for a real unit (iAP2 RAM-only vs package route persistent) — owner decision;
  the §7 dump-first golden rule applies to the package route.

## Tools

- None in this section yet. `tools/iap-responder/` (hardware section) is adjacent for iAP2
  protocol research.

## Evidence log

- 2026-12-20 [External root-SSH source mapping (hp3721/68RG)](2026-12-20-root-ssh-access-routes.md)
