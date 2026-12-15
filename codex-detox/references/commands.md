# Commands and recovery

## Install the personal skill

Create the personal `.agents/skills` directory beneath your home folder if it does not exist.
Copy the repository's inner `codex-detox` folder, including its contents, into that directory.
Use `%USERPROFILE%\.agents\skills\codex-detox` on Windows, or `~/.agents/skills/codex-detox` on macOS/Linux.
Stop if the destination exists. Preserve its files and recovery records; compare versions before authorizing any replacement.
Do not merge over an existing installation. Keep the repository's outer folder separate from the installed inner skill.
Start a fresh Codex session and verify skill discovery before invoking it; complete any normal host trust review.
Alternatively, point Codex at the repository folder and use its root TASKER without installing anything.

## Run commands

Run scripts from this installed kit's directory. Replace `python` with a verified Python3.11+ executable when needed.
Use `--help` for flags.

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

Apply/undo require actual scoped user authorization; the caller must supply it through Codex's normal permission flow.
The legacy archive interface records explicit caller confirmation but cannot prove a human decision independently.
Rich report exports bind all selected actions, all comments and the findings revision into the confirmation.
Legacy `{run,ids}` selections remain supported for the original chat-driven archive workflow.
An empty/comment-only review can be previewed, but cannot execute an archive.

`annotate --notes <file>` accepts an array of `{area,title,detail}` notes. It regenerates the report/revision.
`observe --notes <file>` accepts metadata observations with these exact outer fields:

```json
[{
  "area":"Interface", "id":"chat-example", "title":"Example metadata",
  "origin":"export", "source":"supplied export reference",
  "observed_at":"2026-12-15T12:00:00Z", "window":"30 days", "coverage":"one scoped row",
  "metadata":{"status":"archived", "scheduled":false}
}]
```

Areas are Interface, Memory, Skills, Connectors and Schedules. Origins are local, config, live, cache, export and user-note.
Metadata permits state/date/project/model/run-count/use/category/loading/token/tool-count/permission/method fields, excluding prompts/bodies/commands.
Supplied origin labels remain claims for Codex to verify, not independent provider attestation.

## Exact mixed/local plans

Use `workflow.py preview --run <run> --spec <json>` after resolving every review note.
The spec has `actions` and `comments`; each comment is a bounded string.
An edit/create action has `kind`, absolute `source`, `proposed_file` and reviewed `reason`.
An archive action has `kind:archive`, an existing audit action `id` and reviewed `reason`; retained-copy guards remain mandatory.
A skill_backup action has `kind`, `source`, `reason`, exact parent `confirmed_scope`, `dependency_reviewed:true` and nonempty `evidence` references.
Only ordinary supported project files and standard confirmed user-owned skills qualify; managed installations remain excluded.
The plan preserves original/proposed bytes privately, exact effects, recovery paths and source identities.
For edits, record intent and preserve sealed original bytes before exclusively capturing the original object.
Compare captured identity/content before exclusive publication; reobserve versions before advancing the plan.
Never treat a precheck followed by overwrite as concurrency protection.
Keep unsupported targets pending; never substitute cross-device copy/delete or an overwriting move.

```text
python -B scripts/workflow.py next --run <run> --confirm <plan-token> --approval-ref <actual-decision-reference>
python -B scripts/workflow.py undo --run <run> --confirm <plan-token> --approval-ref <actual-undo-reference>
```

Each next invocation performs at most one local step or grants one initial host admission.
On local interruption, inspect the receipt and actual paths, then retry the unchanged approved step or authorized undo.
Recovery directories beside targets retain snapshots/captured/proposed versions; never delete them while a receipt remains unresolved.
If source/backup/captured versions conflict, preserve all versions and resolve explicitly. Never overwrite a later user edit.
Automatic local undo of plans containing completed/pending host actions is held for provider-specific recovery review.
Legacy v1 single-file receipts support undo; existing v2 approved interrupted archive retry/undo remains supported.
After undo, start a fresh audit for new cleanup. No power-loss or arbitrary-writer exclusion guarantee is claimed.

Keep each new serialized private record within one MiB of UTF8 bytes; preserve the previous record on refusal.
Use decision references within 2000 characters. Split oversized plans before approving them.
Read `files-v1` observation summaries in receipts, then follow their event paths for complete evidence.
Follow `observation_head` and each event's `previous` filename within the receipt's observation directory to inspect history.
Keep unreferenced events after interrupted commits; they grant no dispatch authority.
Migrate monolithic legacy receipts through the separately bounded eight-MiB receipt reader during normal authorized execution.
Preserve exact legacy bytes and their SHA256 archive before replacing the active receipt with references.
Leave larger or malformed legacy records for explicit manual recovery; preserve every version.

## Host admission and observations

A host action has exact `kind:host`, `provider`, `id`, `control`, `before`, `after`, `reason` and `recovery` fields.
Its before map includes every relevant preserved field; after contains only approved changes to existing fields.
Generic admission currently addresses known stable targets. New account-object creation needs a separately verified identity-binding route.
Use a fresh supported read response, with exact provider/id and origin live, before requesting admission:

```json
{
  "provider":"verified-provider", "id":"stable-id", "origin":"live",
  "observed_at":"2026-12-15T12:00:00Z", "source":"actual-supported-response-reference",
  "state":{"title":"Exact title", "enabled":true}
}
```

Call next with `--observed <file>`. Only the successful uninterrupted invocation may dispatch its one exact supported call.
Never replay saved output or infer admission from pending state. Stop after errors, lost continuity or uncertain outcome.
Call `reconcile` with the token and a fresh independent observation. Desired state records observed completion without proving causation.
Unchanged uncertain state stays blocked unless `--retry-decision-ref` cites an actual new retry decision; unknown state remains blocked.
The timestamp guard accepts at most five-minute-old observations and thirty seconds of future clock skew; reread when stale.
Local JSON cannot certify response truth. Codex must verify source/support/permissions and retain actual responses.

The `schedules.py` preview/prepare/verify/prepare-undo/verify-undo interface preserves enabled-only compatibility.
Supply exact `{id,title,enabled}` caller observations and the bound token; retain actual fresh same-provider responses separately.
Prepare admits only its successful uninterrupted caller; repeated pending prepare refuses dispatch.
No helper directly pauses or resumes an account task.
