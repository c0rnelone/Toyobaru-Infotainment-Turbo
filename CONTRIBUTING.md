# Guidelines for collaborating

We are few and we trust each other, so GitHub blocks nothing: these rules work because everyone respects them.

## 1. Never push directly to `main`
`main` must always work. Every change comes in through a Pull Request (PR).

## 2. Workflow
1. Update `main`: `git switch main && git pull`
2. Create a branch with your name and the topic: `git switch -c your-user/topic`
   (for example `akinagr86/uart-dump`).
3. Make small commits with clear messages.
4. Push the branch (`git push -u origin your-user/topic`) and open a PR.
5. **Another person** reviews and approves the PR. Nobody merges their own PR without someone else's approval.
6. Whoever opened the PR merges it, with **Squash and merge**, the only option enabled. The branch is deleted automatically.

## 3. Forbidden
- `git push --force` to `main`.
- Rewriting the history of branches used by others.
- Uploading firmware dumps or binaries (`.bin`, `.img`, `.zip`…). They are large and copyrighted, so they are shared outside of git. `.gitignore` already excludes them.
- Uploading keys, passwords or personal data (VIN, serial numbers of your radio).

## 4. Documentation
- **All documentation is written in English.** No Spanish (or other language) prose in `docs/`, `SOURCES.md`, code comments or JSON data fields. Quoting a device's on-screen string in its original language is fine if an English translation accompanies it.
- **This is a technical data repository, not a session log.** No narrative framing (dates-as-diary, "the question was…", first person). Write compact data headers (Unit / Firmware / Region / Date / Sources / Method) and structured content (tables, bullets).
- **Every claim carries a confidence marker:** `[V]` verified directly (symbols/strings/firmware/logs/reproducible measurement), `[I]` inference, `[GAP]` no evidence yet. Never state an inference as verified; when new evidence supersedes an older claim, keep the correction visible (cross-reference the correcting document).
- Before proposing a patch, note in `docs/` the model, firmware version and region of your radio.
- If you test something in the car, state in the PR what you tested and what happened, including if it went wrong.

## 5. Safety
Before flashing anything, keep a full dump of the original. Do not flash a patch that nobody else has reviewed.
