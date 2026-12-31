# Codex Detox

Run a local Codex project audit to find duplicate skills, broken links and costly instruction paths. Review findings in a private HTML report.

## What it does

Compare complete skill folders and trace linked instructions before deciding what to keep.

If you use Codex across projects, check which skills are shared and which are specific to one project. A project can have two skills with the same name but different files, or a short instruction that pulls in several long guides.

## Quick start

Install Python 3.11 or later and Git. Download the [latest release](https://github.com/jpet121/Codex-Detox/releases/latest), extract it and open a terminal in the `codex-detox` folder.

1. Choose the absolute path to the project you want to inspect. Keep `CODEX_HOME` outside that project.
2. Run `python -B scripts/detox.py scan --project "/absolute/path/to/project"` with your project path. On Linux, use `python3` if needed.
3. Open the printed report path in a browser. Filter by area or folder and check the evidence for each finding.

## Check the result

The scan leaves the project unchanged. Keep the report and receipts under `$CODEX_HOME/detox-runs` private. Nothing starts selected. Export your review to include selected actions and all comments, even on unchecked items. Preview the exact changes and recovery locations before approving anything. Undo requires separate approval.

## Limitations

The scan also checks personal settings and ancestor folders. Local files cannot prove live account access or actual usage. Reading costs are estimates. Version 3 uses a different plan format. Finish or undo previous plans with the version that created them. Keep the old kit, receipts and recovery files.

## Next steps

Try a disposable example with `python -B scripts/demo.py` from the same folder. It creates two sample skills, archives one and checks its restoration. Use a temporary directory outside Git. [Use Detox with Codex](codex-detox/START_HERE.md) · [Commands and recovery](codex-detox/references/commands.md) · [Reading costs](codex-detox/references/diagnostics.md)
