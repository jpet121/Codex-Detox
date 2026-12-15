# Codex-Detox

Start with [the eight-step cleanup workflow](codex-detox/START_HERE.md).
Point Codex at this folder and name your target build, such as YouTube Transcripts:

> Read TASKER.md. Audit my project at `<full project path>` with Codex Detox. Audit and report only.

![Follow the folder workflow](images/workflow.svg)

Review instructions/routing, skills, connectors, scheduled work and interface clutter before approving an exact plan.
Use chat choices or the optional private HTML report; return all comments, including unchecked findings.
Keep selections separate from execution approval; preserve backups and inspect receipts after interruption.

Use this folder directly, or follow [safe skill installation](codex-detox/references/commands.md#install-the-personal-skill).
Use Python3.11+, an ordinary browser and Git for automatic repository ownership checks.
Run without a server, daemon, subscription or Token Mods installation; use Python's standard library.
Keep private runs under `$CODEX_HOME/detox-runs`, normally `~/.codex/detox-runs`, outside audited projects.
Use local evidence offline; verify account operations through supported controls and fresh provider readback.

Read [commands/recovery](codex-detox/references/commands.md), [capability limits](codex-detox/references/support.md) and [provenance](PROVENANCE.md).

```text
python -B codex-detox/scripts/demo.py
python -B -m unittest discover -s codex-detox/tests -v
node codex-detox/tests/review.cjs
```

![Read the recorded regression result](images/verification.svg)

Treat the second image as a recorded test excerpt, not a browser screenshot or final audit certificate.
Use the draft PR's current evidence for source-specific results; distinguish fixtures from native-platform, browser, live-provider and intended-person validation.
Retain draft status while required quality/acceptance checks remain pending.
