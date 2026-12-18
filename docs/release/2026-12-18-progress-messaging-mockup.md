# Progress messaging mockup (issue #53) — DRAFT, not published

Draft community progress post. Only references merged/main content (no
internal-only plans, no vendor material). Publish order: after #60/#61/#62/#63
merge. Tone: factual, no promises.

---

**GR86/BRZ head unit research — status update (2026-12)**

Where the project stands:

- **Install path, closed end-to-end.** The USB updater accepts rebuilt packages —
  the Linux side has no signature gate, only version/ASSY/HASHLIST integrity
  checks, all documented. The package pipeline and its validator live in
  `tools/firmware/dump-pkg/`, and the update service itself was exercised
  end-to-end in a QEMU emulation of the v14 rootfs (PR #56).
- **Custom views, byte-level verified.** A repeatable method to inject HMI views
  (Director surgery, PR #58), plus an offline AIR template with a synthetic
  data viewer so anyone can build a view without hardware (PR #64).
- **Vehicle data.** Gear and speed flow through the ServiceContainer ANE; RPM
  circulates on CAN `0x040` and the subscription-mask semantics are now
  resolved (PR #55).
- **Wireless, honestly.** The CSR combo radio has no cfg80211: hostapd cannot
  drive it, and the kenpro test path swaps the chip firmware through the
  Bluetooth UART — BT and test-WiFi are mutually exclusive (PRs #57/#63).
  Wireless AA on this radio needs the proprietary CSR protocol route (unproven)
  or stays wired.
- **Safety first.** Everything flash-related is gated on a full eMMC backup of
  *your* unit. The dump rig is documented (`tools/firmware/dump-pkg/`) and its
  safeguards are proven by offline fixtures (PR #60) — no flash without a
  verified backup of that exact unit.

Open: bench session (dump + first install), cluster MET vocabulary, and the
repo's public/private decision.
