# Progress messaging mockup (issue #53) — DRAFT, not published

Draft community progress post. Only references merged/main content (no
internal-only plans, no vendor material). Publish order: after #60/#61/#62/#63
merge. Tone: factual, no promises.

---

**GR86/BRZ head unit research — status update (2026-12)**

Where the project stands:

- **Updater observations.** The VM returned a response to a non-media request. The USB scan did not reply there. Separate hardware observations reached media detection. Installation, first boot and recovery on the reference unit remain unverified.
- **Custom views, byte-level verified.** A repeatable method to inject HMI views
  (Director surgery, PR #58), plus an offline AIR template with a synthetic
  data viewer so anyone can build a view without hardware (PR #64).
- **Vehicle data.** Gear and speed flow through the ServiceContainer ANE; RPM
  circulates on CAN `0x040` and the subscription-mask semantics are now
  resolved (PR #55).
- **Wireless.** The inspected GR86 image lacks the CP1.5 AP software path. Hardware coexistence and wireless projection remain unverified.
- **Recovery.** The partition-copy hook reports the result of attempted copies for offline inspection. A physical-unit restore remains outstanding.

Open items include physical recovery evidence and the semantics of ten unnamed cluster handlers.
