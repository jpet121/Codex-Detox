# Apply supported controls

Use [analysis.md](analysis.md) as the canonical checklist for all 28 original checks and recurrence.
Use local helpers for deterministic files; use Codex for semantic judgment and verified host calls.
Recheck tool schemas, permissions and authoritative state; never equate tool exposure with successful operation.

| Original action | Route and boundary |
| --- | --- |
| archive_session | Inspect `set_thread_archived`; verify exact before/after state and supported reverse. |
| delete_session | Inspect `delete_thread`; approve permanent effects and verify absence; never replay uncertain deletion. |
| create_section | Inspect `create_sidebar_section` and `move_thread_to_sidebar_section`; preserve previous memberships. |
| set_pinned | Verify pinned/null-section movement, grouping effects and recovery; never invent a pin field. |
| delete_artifact | Keep pending; no account delete/restore control has been verified. |
| mod_switch | Use documented manager/own-module settings; preserve prior state and verify readback. |
| mod_delete | Keep pending without proven manager capture/restore; never substitute uninstall or raw managed-file moves. |
| edit_file | Use guarded `workflow.py` capture/compare/exclusive publication for eligible project files. |
| create_file | Use exclusive publication to an empty eligible project path; preserve occupants. |
| move_skill | Use whole-bundle duplicate archive or separately reviewed standard user-owned backup; retain receipt-based undo. |
| manual_only | Preview eligible `agents/openai.yaml` edits; separately verify target-host explicit/implicit activation. |
| connector_off | Verify target-specific control, prior state and readback; never claim local config revokes remote permissions. |
| task_update | Inspect same-provider `automation_update`; freshly view, change approved fields, independently view again. |
| build_cli | Treat as a separately authorized task; never launch integrations, services or workers automatically. |
| none | Keep setup unchanged; return every comment for review. |

Inspect `list_threads` as a metadata-source candidate; verify sidebar/project controls before grouping.
Analyze scoped artifact/mod metadata even without verified mutation controls.
Inspect effective global/project memory and eligible file repairs; keep unsupported host-only memory changes pending.
Reconcile effective skills with all observed stores; distinguish stored inventory from loading/use.
Use redacted connector declarations and typed observations; keep unaudited auth/use/permissions/loading unknown.
Verify target-specific disable/reconnect/permission controls; never presume a generic provider route.
Inspect `automation_update` as a local view/update/create candidate; verify each provider separately.
Separate enabled-only pause/resume from edits/deletion; follow [host admission](commands.md#host-admission-and-observations).
Obtain separate evidence for live writes, activation, browser interaction, native platforms and intended-person validation.
