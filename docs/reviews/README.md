# Code / PR review records

Historical review outputs tied to specific commits and PRs, kept for the audit trail. Each review
names the exact commit or PR hash it examined; the findings reference files by path and line as they
stood at that revision, so some relative links point outside this `docs/` tree.

| Review | Target |
|---|---|
| [Toyobaru-review-58b3a4c.md](Toyobaru-review-58b3a4c.md) | Repository review at commit `58b3a4c` (28 findings: backup hook, ATF/BC3 codec, DLT parser, architecture/CAN/cluster scoping, app behaviour) |
| [Toyobaru-PR-90-review-a3916ff.md](Toyobaru-PR-90-review-a3916ff.md) | PR #90 (`a3916ff`): vehicle-params / region mechanism — one disassembly error and over-reaching US-v14 conclusions |
| [Toyobaru-live-image-path-review-ddec91e.md](Toyobaru-live-image-path-review-ddec91e.md) | Commit `ddec91e`: search for a full-eMMC image path; strongest lead is the `FHI-sd.ifs` service image |

**Open point (owner's call).** Whether these review records belong tracked in-repo is the owner's
decision. They are included here as instructed; if the owner prefers review history to stay out of the
repo, this folder can be dropped without affecting any living doc.
