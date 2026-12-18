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
Preserve recovery snapshots/captured/proposed versions beside targets; never remove unresolved recovery directories or overwrite later edits.
Hold automatic local undo when a plan contains started host actions; review same-provider recovery separately.
Use v1 single-file records for undo only; resume existing approved interrupted v2 archives without authorizing new changes.
Start a fresh audit after undo; claim no power-loss or arbitrary-writer exclusion guarantee.

Bound new records to one MiB UTF8 and decision references to 2000 characters; split oversized plans before approval.
Follow files-v1 summaries, event paths, observation_head and previous filenames for complete history.
Preserve unreferenced interrupted events without granting dispatch authority.
Migrate legacy monolithic receipts through the eight-MiB reader; archive exact original bytes/SHA256 before replacing active records.
Preserve larger/malformed records and every conflicting version for manual recovery.

## Optional state profiling

Use `scan --project "<absolute-project>" --profile-state` for a local token audit of managed runs.
Default scans inspect metadata only for these runs. The flag parses state.json in up to 32 marked run folders,
largest first, up to 1 MiB per file and 4 MiB total. Only aggregate compact JSON value byte counts
are reported. Unrecognized keys are grouped. No run scripts execute. Check partial coverage.
Compare full and compact outputs separately with trusted fixtures. Verify unchanged decisions are reusable
only after a complete read with matching hashes. Require full fallback on a mismatch.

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

## Markdown jobs

Under Jobs/<label>/, ordinary single-link WORK.md and decision.md files identify a job.
Discovery reports aggregate checkpoint and decision sizes. It excludes History/, Inputs/, Evidence/
and Review/<stage>/context/ beneath marked jobs, including references into those locations.
Audit an individual snapshot directly to include it. Verify List summaries separately from
Resume reads. Preserve source checks and full ledger fallback when identity is uncertain.

Missing names in stage output columns and job placeholders are possible generated records.
Review their cited locations. Check ambiguous project-relative references manually.
Inspect nested stage paths for debugging or review reads needed only under specific conditions.

## Diagnose repeated CLI data

Check JSON stdout findings across sibling Python modules. The bounded scan follows simple
local imports and calls. Confirm actual data flow before measuring savings. Dynamic dispatch,
unrelated calls and runtime filtering can change which collections reach the response.
Compare full, compact and summary modes separately. Reconstruct every requested item and
compare gates, tests and exit codes. Never infer approval from a shorter response.

Review external historical Markdown links at their source lines. Verify approved profiles
and versions before relocating a project. The scan does not open linked external files.
