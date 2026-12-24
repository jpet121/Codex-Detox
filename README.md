# Codex Detox

Find duplicate skills, broken links and costly instruction paths in a Codex project. Review the findings in a private HTML report before changing anything.

## Run a read-only audit

Use Python 3.11 or later and Git. Download the [latest release](https://github.com/jpet121/Codex-Detox/releases/latest) and open the `codex-detox` folder.

Replace the example path with the absolute path to your project.

```sh
python -B scripts/detox.py scan --project "/absolute/path/to/project"
```

Open the printed path in your browser. The scan writes its report under `CODEX_HOME/detox-runs`, outside the project. Keep that folder private.

The scanner reads project and personal configuration. It checks linked guides, compares complete skill bundles and estimates reading costs. It cannot establish live account permissions or usage from local files.

## Review a change

1. Filter the report by area or folder. Nothing starts selected.
2. Export a review. It includes comments on unchecked items.
3. Preview the exact changes and recovery locations before approving them. Undo requires separate approval.

**Upgrading from v1?** Finish or undo existing plans with the version that created them. Version 2 uses a new mixed-plan format. Keep the previous kit, receipts and recovery files.

[Use with Codex](codex-detox/START_HERE.md) · [Commands and recovery](codex-detox/references/commands.md) · [Reading cost diagnostics](codex-detox/references/diagnostics.md)

## Try a disposable example

From the same folder, run `python -B scripts/demo.py`. It creates two sample skills, archives one and verifies its restoration. Use a temporary directory outside Git.
