# Codex-Detox

Start with [the eight-step cleanup guide](codex-detox/START_HERE.md).
Use Codex to follow the guide; keep terminal commands below as a technical reference.

Point Codex at this folder and say “Detox my project at `<path>`.”
Codex reads the [workflow](codex-detox/TASKER.md), audits five areas, and returns choices before making changes.
Local files support offline work. Account operations require supported controls and fresh provider evidence.

Use Python 3.11 or newer and an ordinary browser. Install Git for automatic repository ownership checks.
The runtime uses Python's standard library. Node is needed only for JavaScript data tests.
No server, daemon, subscription or Token Mods installation is required.

Use this folder directly, or follow [safe personal-skill installation](codex-detox/references/commands.md#install-the-personal-skill).

From this folder:

```text
python -B codex-detox/scripts/detox.py scan --project <project>
python -B codex-detox/scripts/detox.py latest
python -B codex-detox/scripts/detox.py list --run <run>
```

Open the printed report path, export review data, and return it to Codex.
Review exports never approve execution. Read every comment and approve an exact preview before applying changes.
Private runs live under `$CODEX_HOME/detox-runs`, normally `~/.codex/detox-runs`, outside the audited project.

Read [commands and recovery](codex-detox/references/commands.md), [capability boundaries](codex-detox/references/support.md), and [provenance](PROVENANCE.md).
Run the [disposable demonstration](codex-detox/scripts/demo.py) with Python; it uses temporary data and restores its archive.

```text
python -B codex-detox/scripts/demo.py
python -B -m unittest discover -s codex-detox/tests -v
node codex-detox/tests/review.cjs
```

Windows tests are executed during this rebuild; see the eventual PR evidence for the exact candidate and results.
Linux/macOS CI configuration declares intended coverage; it does not prove those platforms passed here.
Real account integration, browser interaction, human acceptance and unresolved permission checks require separate evidence.
