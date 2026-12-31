# Run commands and recover

## Install the personal skill

Use root TASKER directly, or copy the inner `codex-detox` folder into your personal skill directory.
Create `%USERPROFILE%\.agents\skills` on Windows or `~/.agents/skills` on macOS/Linux when absent.
Stop at an existing destination; preserve/compare versions before approving replacement, and never merge installations.
Keep the outer repository separate; restart Codex, verify discovery and complete normal trust review.

## Audit and review

Run inside the kit with Python3.11+; use `--help` for flags.

```text
python -B scripts/detox.py scan --project <absolute-project>
python -B scripts/detox.py latest
python -B scripts/detox.py status --run <run>
python -B scripts/detox.py list --run <run>
python -B scripts/detox.py select --run <run> --item 1 --item 2
python -B scripts/detox.py preview --run <run> --selection <returned-json>
python -B scripts/detox.py apply --run <run> --selection <same-json> --confirm <preview-token>
python -B scripts/detox.py undo --run <run> --confirm <same-token>
```

Obtain actual scoped authorization through Codex permissions; never treat tokens or caller-confirmation records as independent human approval.
Use rich exports to bind selected actions, every comment and findings revision; retain legacy `{run,ids}` selections for archive compatibility.
Preview empty/comment-only reviews without executing an archive.
Use `annotate --notes <file>` with an array of `{area,title,detail}` notes to regenerate report/revision.
Use `observe --notes <file>` with exact outer fields:

```json
[{"area":"Interface","id":"chat-example","title":"Example","origin":"export","source":"export reference",
"observed_at":"2026-12-15T12:00:00Z","window":"30 days","coverage":"one scoped row","metadata":{"status":"archived","scheduled":false}}]
```

Choose Interface/Memory/Skills/Connectors/Schedules and local/config/live/cache/export/user-note origins.
Supply redacted state/date/project/model/run-count/use/category/loading/token/tool-count/permission/method metadata.
Exclude prompts, bodies and commands.
Verify supplied provenance independently; retain actual supported responses privately.

## Preview mixed/local plans

Use `workflow.py preview --run <run> --spec <json>` after resolving review notes.
Supply `actions` and string-array `comments` in an object; use these action fields:

| Kind | Required fields beside kind/reason |
| --- | --- |
| edit/create | Absolute source; proposed_file |
| archive | Existing audit action id; retain its kept-copy guards |
| skill_backup | source; exact parent confirmed_scope; dependency_reviewed:true; nonempty evidence references |
| host | provider; id; control; before; after; recovery |

Limit automatic local operations to ordinary eligible project files and confirmed standard user-owned skills; exclude managed installs.
Review private original/proposed bytes, identities, effects and recovery paths before approving.
Preserve sealed originals; capture exclusively, compare captured state, publish exclusively and reobserve before advancing.
Never substitute precheck-plus-overwrite or cross-device copy/delete.

```text
python -B scripts/workflow.py next --run <run> --confirm <token> --approval-ref <actual-decision-reference>
python -B scripts/workflow.py undo --run <run> --confirm <token> --approval-ref <actual-undo-reference>
```

Advance at most one local step or one initial host admission per next invocation.
After interruption, inspect receipts/paths before unchanged approved retry or separately authorized undo.
Keep the entire run folder together. In a mixed plan of three or more steps, an in-progress
receipt can contain a step_checkpoint. Its head refers to an immutable record under
receipt-steps/. Each record holds one step or a group of eight completed steps that fit
within one MiB. Earlier single-step records remain readable. Preserve the entire directory,
including files no longer referenced after grouping or an interruption.
Use detox.py status --run <run> to reconstruct the ordered steps. A missing or altered
linked record blocks progress. Undo requires the original execution receipt. If it is
missing, preserve recovery files and inspect the run before taking further action.
Preview rejects targets overlapping generated recovery or archive backup destinations.
Runs sharing CODEX_HOME check local targets and retained copies for ancestor and descendant
conflicts before reserving them. If a prior run blocks a move, inspect its status and finish
or recover it before retrying. Preserve the run and its lock records.
Preserve recovery snapshots/captured/proposed versions beside targets; never remove unresolved recovery directories or overwrite later edits.
Hold automatic local undo when a plan contains started host actions; review same-provider recovery separately.
Use v1 single-file records for undo only; resume existing approved interrupted v2 archives without authorizing new changes.
Start a fresh audit after undo; claim no power-loss or arbitrary-writer exclusion guarantee.

Bound new records to one MiB UTF8 and decision references to 2000 characters; split oversized plans before approval.
Follow files-v1 summaries, event paths, observation_head and previous filenames for complete history.
Preserve unreferenced interrupted events without granting dispatch authority.
Migrate legacy monolithic receipts through the eight-MiB reader; archive exact original bytes/SHA256 before replacing active records.
Preserve larger/malformed records and every conflicting version for manual recovery.

## Host admission and observations

Bind host before-state to every preserved field; limit after-state to approved changes of existing fields.
Use generic admission only for known stable targets; verify a separate identity-binding route before creating account objects.
Supply a fresh supported response using this shape:

```json
{"provider":"verified-provider","id":"stable-id","origin":"live","observed_at":"2026-12-15T12:00:00Z",
"source":"actual-supported-response-reference","state":{"title":"Exact title","enabled":true}}
```

Pass `--observed <file>` to next; dispatch one exact supported call only from its successful uninterrupted invocation.
Stop after errors, lost continuity or uncertainty; never replay output or infer admission from pending receipts.
Run reconcile with the token and fresh independent observation; record desired state as observed completion without proving causation.
Keep unchanged uncertain state blocked without an actual new retry decision cited through `--retry-decision-ref`; keep unknown state blocked.
Reread observations older than five minutes or over thirty seconds ahead; verify source, support and permissions outside local JSON.
Use schedules.py only for enabled-only compatibility.
Follow preview/prepare/verify/prepare-undo/verify-undo with exact `{id,title,enabled}` observations and token.
Retain fresh same-provider responses separately; dispatch only from successful uninterrupted prepare, never repeated pending prepare.
Perform account pause/resume through Codex's supported provider controls; no helper directly calls an account.

## Review and recovery edge cases

Use one writer per run. If a lock is busy, wait for that command to finish, reread the run and retry only missing work.
After a changed review, start a new audit before first execution. Keep existing receipts for recovery.
For each provider attempt obtain a fresh independent read strictly after admission and the last accepted observation.
If clocks disagree, wait for reliable timestamps and read again. Never reuse a preflight observation.
Do not submit unchanged host patches. Preserve older ambiguous attempts for manual reconciliation.

A preparing step records the recovery path before any files are written. If directory identity is unknown,
preserve the folder and examine the original, receipt and recovery contents before deciding how to proceed.
Never discard or repurpose recovery folders as active skills. Undo retains verified preparation evidence.

For many distinct copies, use the IDs shown by findings to compare two live bundles against their recorded fingerprints.
Run `python -B scripts/detox.py compare --run <run> --left <id> --right <id>` with unique prefixes of at least eight characters.
The command lists changed paths for either direction. If a bundle changed, scan again.
Review exports must fit 1 MiB including all comments. Preserve a private copy of the preview before shortening an oversized review.

## Compatibility and interrupted reports

Use a fresh preview for a new archive. An old ID selection identifies skills only.
New confirmations bind the current findings revision. Existing receipts retain their original
confirmation for recovery. Reduce or split oversized archive reviews before approval.
For a schedule, verify the title and ID match the provider. Do not shorten a real title to fit a limit.

The review form and CLI count comments in Unicode code points, up to 2,000.
For observation metadata use strings for status, updated_at, project, model, last_use, category
and estimate_method. Use booleans for scheduled, enabled and loaded. Tool and token counts
are nonnegative integers. Use a string or list of strings for permissions. Use a nonnegative
integer for run_counts or a mapping of total, succeeded, failed, skipped, pending, cancelled,
success, failure, completed or errors to nonnegative integers. Redact all strings before import.

After an interruption, run status for the intended run before reopening the report. The CLI
restores the previous report generation if publication did not commit. Preserve conflicting
files and the journal for manual review. Check the current observations before retrying.

A scan publishes its complete private directory together. An interrupted scan can leave a
`.scan-*` directory, which a later scan reports. It may still be active. Never use it as a
run or delete it while a scan is working. The latest pointer updates after publication.
During report changes, files may briefly be absent. Wait for completion before reading.
On conflict, keep the entire run including `.publication.json` and its `.publish-*` directory.
The latter can contain original copies (`old-`), captured files (`live-`), files removed
during rollback (`withdrawn-`) and pending replacements. Keep private storage exclusive to
Detox. The run lock cannot coordinate external editors holding open file handles.

## Plan storage and input validation

Preview still shows the full original and proposed bytes. For multi-action plans, version 4
stores each large pair separately under `plan-snapshots/<snapshot_hash>.json`.
The threshold is 4,096 combined hex characters for one edit or create. The confirmation
covers the ordered manifest, including each pair's digest in place of the two hex fields.
To verify a v4 preview parsed as `display`, compare `core.digest(workflow.manifest(display)[0])`
with the confirmation. Keep the entire private run. The initial preflight checks all pairs.
Later commands check the pair being used, and undo checks every started pair before moving
files. Damage to an unused pair may only surface when that step is reached. Version 3 plans
remain readable. Use this release or later for v4 plans and reverse checkpoints.

Undo for three or more actions saves a base and linked step changes under `receipt-steps/`.
Status reconstructs the steps. Preserve every linked file, including earlier attempts.
Do not edit private records. Imported decisions and stored JSON must contain unique keys,
finite numbers and no more than 128 levels of nested containers below the root.
Schedule transitions use the run writer lock. After contention, reread the current status
and check provider evidence before deciding whether any transition is still required.
Decimals must preserve their value through JSON parsing and serialization. If a provider
uses exact high-precision fields, use a supported lossless representation consistently
in the reviewed plan and evidence. Do not round a response to make it match.
