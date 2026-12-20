# Disclosure audit — repo contents vs public release (2026-12-18)

Pre-publication audit of `main` (issue #52). The repository is currently
**private**; this audit prepares a possible public release. Decision to publish
stays with the maintainer — nothing was published by this audit.

## Method

Pattern scans over the full `main` tree (`git grep` / `git ls-tree`), covering:
local host paths, personal LAN addresses, commercial-accessory vendor material,
AI-tool mentions, firmware/binary artifacts, credential-shaped strings, and
VIN/serial patterns.

## Findings

| Check | Result |
|---|---|
| Binary inventory | Two project-built AIR template SWFs are tracked. No vendor firmware is identified in those two files. |
| Commercial-accessory vendor material | **0 — clean** (removed in PR #23's cleanup commit) |
| AI-tool mentions | **0 — clean** |
| Personal LAN addresses (home subnet range) | **0 — clean** |
| Local host paths | Earlier audit removed private corpus defaults. The AIR build script and its generator now use compiler discovery or an explicit path. |
| Credential-shaped strings | 1 benign prose hit ("no Apple secret material", iAP2 README) |

### The fix in this PR

`build_pkg_v2.py` and `validate_pkg_v2.py` shipped argparse **defaults** pointing
at a private corpus path (`/home/…/fw-intake/…`) in `--zip`, `--repro` and
`--meta`. The arguments are now `required=True` — the tools are invoked with
explicit paths, as shown in the corrected validator example.

## Remaining blockers for a public release (not code)

1. **Maintainer decision** to publish (issue #52 owner).
2. Legal review of distributing interoperability RE of commercial firmware in
   public (out of scope of this audit).
3. `mips=12`/texture images referenced by docs are described, never redistributed
   — keep it that way on release.

## Verdict

This dated scan is evidence for its recorded revision. Publication decisions require an inventory of the revision actually released.
