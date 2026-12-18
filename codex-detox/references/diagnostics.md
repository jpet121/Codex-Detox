# Diagnose reading costs

## Optional state profiling

Use `scan --project "<absolute-project>" --profile-state` for a local token audit of managed runs.
Default scans inspect metadata only for these runs. The flag parses state.json in up to 32 marked run folders,
largest first, up to 1 MiB per file and 4 MiB total. Only aggregate compact JSON value byte counts
are reported. Unrecognized keys are grouped. No run scripts execute. Check partial coverage.
Compare full and compact outputs separately with trusted fixtures. Verify unchanged decisions are reusable
only after a complete read with matching hashes. Require full fallback on a mismatch.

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

Benchmark fresh status and receipt-heavy status separately. Compare stored files only when read. Keep full recovery evidence.

In FILES.md or an explicitly root-relative map, missing bare paths can resolve from the project root.
Markdown links retain document-relative semantics. Check Result columns for generated files.
Trace dynamic decision keys. Where request IDs and manifest references already exist, measure
residual statistics and single-record views before proposing more compression.
