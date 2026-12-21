# Guidelines for collaborating

This is an open community project: anyone can fork it, open issues and propose changes by Pull Request. Only the maintainer merges. The rules below keep `main` working and every contribution reviewable.

## 1. Never push directly to `main`
`main` must always work. Every change comes in through a Pull Request (PR).

## 2. Workflow
1. **Fork** the repository and clone your fork; add this repo as `upstream` and keep `main` updated: `git pull upstream main`.
2. Create a branch with your name and the topic: `git switch -c your-user/topic`
   (for example `akinagr86/uart-dump`).
3. Make small commits with clear messages.
4. Push the branch to your fork and open a PR against `main` (the template guides the description).
5. The maintainer reviews; address feedback in the same branch. **Only the maintainer merges** — PRs from forks are proposals; expect a review before merge.
6. Merges use **Squash and merge**, the only option enabled. The branch is deleted automatically.

## 3. Forbidden
- `git push --force` to `main`.
- Rewriting the history of branches used by others.
- Uploading firmware dumps or binaries (`.bin`, `.img`, `.zip`…). They are large and copyrighted, so they are shared outside of git. `.gitignore` already excludes them.
- Uploading keys, passwords or personal data (VIN, serial numbers of your radio).
- Uploading raw network or diagnostic captures that contain personal data.
- Committing generated build output (`.swf`, `.pkg`, `.so`, any binary built from repo sources) — regenerate it with the committed scripts instead.

## 4. Documentation: living docs per section
The repository documents the radio **per section**, not per discovery. See [docs/README.md](docs/README.md) for the model and the section map.

- **Each section has a living doc**: `docs/<section>/README.md`. It is the current consolidated state of that section — what is verified `[V]`, what is inferred `[I]`, what is open `[GAP]`, which tools exist, and the evidence log.
- **New discoveries update the living doc of their section** (and correct older claims in place, keeping the correction visible). Do not create a new standalone `YYYY-MM-DD-*.md` per discovery as the primary artifact.
- **Dated notes remain valid as evidence/deep dives**: long-form RE reports, session records and forensics may live in `docs/<section>/YYYY-MM-DD-<topic>.md`, referenced from the living doc's evidence log. When a dated note lands, fold its conclusions into the living doc in the same PR.
- **Every PR that changes knowledge updates the affected living doc(s).** The PR description records what was discovered and how; the living doc is what future readers (and collaborators) rely on.

## 5. Code: every script goes to the repo
- **Scripts we generate are part of the deliverable, not scratch.** Anything used to extract, decode, rebuild, validate, emulate or measure goes into `tools/<area>/` with a short README (what it does, inputs, how to run it, what it verifies).
- Purpose: any collaborator must be able to **reproduce and independently verify** our findings from the repo alone. A finding whose script is not in the repo is half-reported — link or commit the script in the same PR.
- Scripts must not contain local paths, credentials or personal data (same rules as §3). Firmware corpora stay outside git; tools take paths as arguments.

## 6. Writing style (applies to living docs, dated notes and code comments)
- **All documentation is written in English.** No Spanish (or other language) prose in `docs/`, `SOURCES.md`, code comments or JSON data fields. Quoting a device's on-screen string in its original language is fine if an English translation accompanies it.
- **This is a technical data repository, not a session log.** No narrative framing (dates-as-diary, "the question was…", first person). Write compact data headers (Unit / Firmware / Region / Date / Sources / Method) and structured content (tables, bullets).
- **Every claim carries a confidence marker:** `[V]` verified directly (symbols/strings/firmware/logs/reproducible measurement), `[I]` inference, `[GAP]` no evidence yet, `[E]` external community decode/source — not verified on our unit or bus, treat as a candidate until tested. Never state an inference as verified; when new evidence supersedes an older claim, keep the correction visible (cross-reference the correcting document).
- Before proposing a patch, note in `docs/` the model, firmware version and region of your radio.
- If you test something in the car, state in the PR what you tested and what happened, including if it went wrong.

## 7. Safety
Before flashing anything, keep a full dump of the original. Do not flash a patch that nobody else has reviewed.

## 8. Pull request description
- **Every PR is described in English**, using the automatic template (`.github/PULL_REQUEST_TEMPLATE.md`): *What happened / Root cause / What I changed / How I verified it / What I could NOT verify*, plus the checklist. If your draft comes out in another language, translate it before opening the PR — reviewers work in English.
- **"How I verified it" carries commands and results**, not adjectives. If it could not be verified on the unit/bench/VM, say so under "What I could NOT verify" — an honest gap beats a silent one.
- The PR description records the discovery; the living doc records the knowledge (§4). Both are required in the same PR.

## 9. Forks and license
The repo is MIT-licensed: fork it, modify it, build on it. Keep forks license-clean — §3 applies
to your public fork history too (no proprietary firmware material, dumps, credentials or personal data).
