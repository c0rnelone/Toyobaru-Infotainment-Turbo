# Disclosure audit — repo contents vs public release (2026-12-18)

Pre-publication audit of `main` (issue #52). The repository is currently
**private**; this audit prepares a possible public release. Decision to publish
stays with the maintainer — nothing was published by this audit.

## Method

Pattern scans over the full `main` tree (`git grep` / `git ls-tree`), covering:
local host paths, personal LAN addresses, vendor-investigation material
(RankTec), AI-tool mentions, firmware/binary artifacts, credential-shaped
strings, and VIN/serial patterns.

## Findings

| Check | Result |
|---|---|
| Binaries/firmware (`.bin/.zip/.img/.swf/.atf/.hcf/.xbv/...`) | **0 — clean** |
| RankTec material | **0 — clean** (removed in PR #23's cleanup commit) |
| AI-tool mentions | **0 — clean** |
| Personal LAN addresses (home subnet range) | **0 — clean** |
| Local host paths (`/home/<user>`, `.hermes`) | **4 hits — FIXED in this PR** |
| Credential-shaped strings | 1 benign prose hit ("no Apple secret material", iAP2 README) |

### The fix in this PR

`build_pkg_v2.py` and `validate_pkg_v2.py` shipped argparse **defaults** pointing
at a private corpus path (`/home/…/fw-intake/…`) in `--zip`, `--repro` and
`--meta`. The arguments are now `required=True` — the tools are invoked with
explicit paths, exactly as the README documents. No behaviour change for
documented usage.

## Remaining blockers for a public release (not code)

1. **Maintainer decision** to publish (issue #52 owner).
2. Legal review of distributing interoperability RE of commercial firmware in
   public (out of scope of this audit).
3. `mips=12`/texture images referenced by docs are described, never redistributed
   — keep it that way on release.

## Verdict

`main` is **publication-ready from a secrets/hygiene standpoint** once this PR
lands: no firmware, no vendor-investigation material, no personal paths, no
credentials, no AI-tool mentions. The public/private decision remains with the
maintainer.
