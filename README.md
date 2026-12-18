# Codex-Detox

Start with [the eight-step cleanup workflow](codex-detox/START_HERE.md).
Point Codex here and name the target build:

> Read TASKER.md. Audit my project at `<full project path>` with Codex Detox. Audit and report only.

![Follow the folder workflow](images/workflow.svg)

Review all five areas through [TASKER](codex-detox/TASKER.md).
The scan reports [instruction reading costs](codex-detox/references/analysis.md#measure-project-reading-costs)
for the project and nested folders. It highlights large linked guides and decision logs,
estimates tokens offline and leaves conditional reads and command output for review.

Choose actions in chat or the optional private report; include every comment, even unchecked findings.
Preview and approve an exact plan separately; preserve backups and inspect receipts after interruption.

Use this folder directly, or follow [safe skill installation](codex-detox/references/commands.md#install-the-personal-skill).
Use Python3.11+, a browser and Git for automatic ownership checks.
Use Python's standard library; require no server, daemon, subscription or Token Mods.
Keep private runs under `$CODEX_HOME/detox-runs`, normally `~/.codex/detox-runs`, outside audited projects.
Use local evidence offline; verify account operations through supported controls and fresh provider readback.

Read [commands/recovery](codex-detox/references/commands.md), [capability limits](codex-detox/references/support.md) and [provenance](PROVENANCE.md).

```text
python -B codex-detox/scripts/demo.py
python -B -m unittest discover -s codex-detox/tests -v
node codex-detox/tests/review.cjs
```

![Read the recorded regression result](images/verification.svg)

Treat the second image as a regression excerpt, not a browser screenshot or audit certificate.
Use current draft PR evidence.
Distinguish fixtures from native-platform, browser, live-provider and intended-person validation.
Retain draft status while required quality/acceptance checks remain pending.
