# Discord Roadmap

The [production workflow](../../.github/workflows/discord-roadmap.yml) reads
[Project #1](https://github.com/users/c0rnelone/projects/1) and maintains a
single native embed in Discord. Run **update** for routine maintenance.
The workflow verifies the message ID, webhook and roadmap marker before
editing. Mentions are disabled. The timestamp changes only with the content.

Only upstream main can run this workflow. Manual and scheduled runs are
serialized. Checkout has read-only access to contents. The Project token and
webhook are passed to separate steps.

## Configuration and first creation

1. In the upstream repository, open Settings → Secrets and variables → Actions.
   Keep the existing `ROADMAP_PROJECT_READ_TOKEN` secret. Set the repository
   secret `DISCORD_ROADMAP_WEBHOOK_URL` to the webhook for the intended
   production channel. Never paste the URL into a workflow input or log.
2. Verify that there is no production roadmap to reuse. If one already exists,
   save its ID and use **update**. For a new message only, leave the repository
   variable `DISCORD_ROADMAP_MESSAGE_ID` unset.
3. Go to Actions → **Discord Roadmap** → Run workflow → main. Select **create**
   and enter the next run number of this production workflow in `create_run`.
   Use 1 only if there are no previous runs. Include skipped schedules when
   checking the latest run number. Only the first attempt can create.
4. Confirm exactly one message in the intended channel. Save its link and use
   Discord Developer Mode → Copy Message ID. In Actions → Variables, set
   `DISCORD_ROADMAP_MESSAGE_ID` to those digits. Keep the same webhook.
5. Dispatch **update** with `create_run` blank. Check the original link and ID.
   With identical content the timestamp stays unchanged and the log says
   "Unchanged. No edit sent." After a visible change expect "Updated in place."

## Daily checks and recovery

At 08:17 UTC daily (`17 8 * * *`), a scheduled run can only update. Without
the production ID the entire job is skipped before checkout or network calls.
After setup, filter the production workflow runs by the **schedule** event
and check the delivery step and original message link. GitHub may delay runs
or disable schedules after 60 days of public repository inactivity. See
[GitHub scheduling](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

An invalid ID, missing message or failed edit cannot trigger a new POST.
If creation was interrupted, check Discord for an existing message and recover
its ID before considering another explicit creation. To pause daily edits,
disable this production workflow in Actions. Keep the message and saved ID.

## Project token maintenance

The token owner should track the expiration date outside the repository.
Before expiry, create a replacement classic PAT with only
[`read:project`](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-api-to-manage-projects)
and access to the public board. Replace the value of the Actions secret
`ROADMAP_PROJECT_READ_TOKEN` in the upstream repository. Run a manual
**update**, check both workflow steps and the original message link, then
revoke the old token. If compromised, revoke immediately before replacement.
Never print tokens, webhook URLs or raw API responses.

## Troubleshooting

| Symptom | Recovery |
| --- | --- |
| Scheduled job skipped | Check that the upstream repository variable contains the message ID and the workflow is enabled on main. |
| Embed generation failed | Check token expiry and access, repository and Project visibility, milestone numbers and Status values. Correct missing memberships or unknown options before retrying. |
| Discord rejected the request or the message did not match | Check the original message link, saved ID and originating webhook. A different webhook cannot edit the old message. Keep the ID until the target is verified. |
| Timeout, rate limit or service error during update | Inspect the original message, wait for the service to recover and retry **update**. Unchanged content is skipped. |
| Confirmed message deletion | After verifying that no reusable message remains, clear the stale ID and follow the explicit first creation procedure. |

## Data rules

* `milestones.json` contains only the approved M01–M11 labels and milestone
  numbers. Project **Status** supplies all development states.
* Read all pages of each milestone's open and closed issues, including archived
  board memberships. Exclude discarded and duplicate closure reasons, the
  duplicate label, temporary issues #97 and #99, and titles starting with
  `[TEMP]` (case insensitive). Titles and labels are used only for filtering.
* All eligible items Completed means Completed. Otherwise any Blocked wins,
  followed by In Progress if any item is Completed, In Progress or In Review.
  The remaining cases, including empty milestones, are Planned.
* Bars show the percentage of eligible items marked Completed, rounded to the
  nearest integer and capped at 99 until complete. Empty milestones show N/A.
  Overall progress is the percentage of completed milestones. Discord shows
  the last change in the reader's time zone.
* Missing or unknown statuses, missing or ambiguous project membership,
  over 20 memberships on an eligible issue, private sources and incomplete
  responses stop generation. A disagreement with the milestone's open/closed
  state produces a warning. Maintainers control milestone closure.

## Verification

Run the same offline checks as [CI](../../.github/workflows/offline-tests.yml)
from the repository root with Python 3.10+ and the standard library.

```sh
python3 -S -m unittest discover -s tools/discord-roadmap -v
```

The tests use synthetic issues and mocked GitHub and Discord requests.
For an optional live preview with an authorized GitHub CLI session, run
`python3 tools/discord-roadmap/discord_embed.py`. It reads GitHub and prints
only the embed JSON to stdout without contacting Discord.
