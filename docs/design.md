# Verify cleanup and recovery

| Step | Inspect | Decide |
| --- | --- | --- |
| Scan | Compare skill names, relative paths, hashes, and mode bits across whole bundles. | Flag changed helpers, assets, or instructions; exclude linked or incomplete bundles from automatic archive. |
| Check ownership | Inspect the Git index and current commit. | Protect tracked skills, including paths removed from the index but retained in HEAD. |
| Preview | Bind the run, action IDs, source, backup, and retained copy. | Approve the exact plan in chat. |
| Apply | Lock the project; check paths and fingerprints; record pending moves in receipts. | Preflight the full batch, recheck each move, and refuse occupied rename destinations. |
| Retry or undo | Observe project, backup, and personal copies. | Reconcile interrupted moves; stop on unexpected state and preserve receipts after partial work. |

Place Git-project backups under repository metadata; use `.codex-detox-backups` for projects outside Git.
Treat receipts as observed-state records; check actual files again before the next operation.
Distinguish process-exit tests from untested power-loss durability.

Scan the selected folder and its ancestors through the repository root, plus standard personal skills.
Keep sibling and managed-plugin inventory outside this scanner's coverage.
Bound bundle size, depth, and entry count; request manual review when comparison cannot finish.

| Code | Responsibility |
| --- | --- |
| [inventory.py](../codex-detox/scripts/inventory.py) | Discover skills; compare bundles; check Git ownership, instructions, and connector declarations. |
| [detox.py](../codex-detox/scripts/detox.py) | Build reports, validate selections, preview plans, and dispatch approved archive/undo commands. |
| [journal.py](../codex-detox/scripts/journal.py) | Lock operations, reconcile receipts, move/restore bundles, and verify observed state. |
| [schedules.py](../codex-detox/scripts/schedules.py) | Record schedule plans; compare provider observations before and after pause/resume. |
