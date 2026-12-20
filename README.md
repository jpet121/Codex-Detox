# Codex Detox

Audit Codex instructions and linked guides to find what consumes context before you change project files.

**Who it helps**

Teams that maintain coding agent instructions.

## Why it matters

Nested folders can add instructions that are easy to overlook.

The report highlights costly reads so you can decide what to shorten.

## Quick start

Use Codex with access to the project folder.

1. Open [TASKER.md](TASKER.md).
2. Ask Codex to audit your project and report only.

**Expected result**

You can see instruction costs for the project and its nested folders.

## Limits

Keep the first run read-only. Review findings before cleanup.

## Help

Follow the [eight steps](codex-detox/START_HERE.md) for the full review.

> Read TASKER.md. Audit my project at `<full project path>` with Codex Detox. Audit and report only.

![Follow the folder workflow](images/workflow.svg)

Review all five areas through [TASKER](codex-detox/TASKER.md).
The scan reports [instruction reading costs](codex-detox/references/analysis.md#measure-project-reading-costs)
for the project and nested folders. It highlights large linked guides and decision logs,
estimates tokens offline and reports conditional paths separately. Command output stays outside the estimates.

Choose actions in chat or the optional private report; include every comment, even unchecked findings.
Preview and approve an exact plan separately; preserve backups and inspect receipts after interruption.

Use this folder directly, or follow [safe skill installation](codex-detox/references/commands.md#install-the-personal-skill).
Use Python3.11+, a browser and Git for automatic ownership checks.
Use Python's standard library; require no server, daemon, subscription or Token Mods.
Keep private runs under `$CODEX_HOME/detox-runs`, normally `~/.codex/detox-runs`, outside audited projects.
Use local evidence offline; verify account operations through supported controls and fresh provider readback.

For a fresh audit, follow [TASKER](codex-detox/TASKER.md) and the five-area checklist.
For changes or recovery, use [review](codex-detox/references/review.md),
[commands](codex-detox/references/commands.md) and [control boundaries](codex-detox/references/support.md).
See [provenance](PROVENANCE.md) for source history.

```text
python -B codex-detox/scripts/demo.py
python -B -m unittest discover -s codex-detox/tests -v
node codex-detox/tests/review.cjs
```

From the kit directory, use `python -B scripts/detox.py findings --run <run>` for read-only triage.
Add `--index` for titles and sources or `--id <unique-prefix> --revision <revision>` for a complete row.
Use `status --run <run> --summary` for orientation only. Always read full status, evidence and comments before recovery or approval.
See [diagnostics](codex-detox/references/diagnostics.md) for specialized measurements.

Fresh audits have separate repository and installed-skill ceilings of 8,400 and 9,100 characters.
With tiktoken installed and o200k_base already cached, set `DETOX_CHECK_TOKENS=1`
when running the same tests to enforce the respective 1,550 and 1,675 token budgets offline.
The scanner follows Read and Follow columns in stage tables and separates maintenance, recovery and debugging sections from routine reads.
It skips stored runs identified by `runs/<id>/.run.json` and `state.json`, reporting aggregate sizes without reading those files.
It inspects up to 32 Python CLI candidates (128 KiB each, 512 KiB total) for JSON print calls with possible state, receipt or history inputs.
These findings are prompts to benchmark trusted examples. They cannot prove what runs or how many tokens a command emits.

The scanner recognizes mandatory phrases such as “Follow every” and “You must read”.
It checks later sentences, simple wrapped instructions and conditions such as “For screens, read UI.md”.
Each branch includes the routine files, its ancestors and required dependencies once. Compare branches separately.
Check the cited lines for ambiguous conditions, indirect routes and actual use. The scanner never executes instructions.

![Read the recorded regression result](images/verification.svg)

Treat the second image as a regression excerpt, not a browser screenshot or audit certificate.
Use current draft PR evidence.
Distinguish fixtures from native-platform, browser, live-provider and intended-person validation.
Retain draft status while required quality/acceptance checks remain pending.

## Measure tool responses

The scan identifies bundled SKILL.md files, plugin manifests and possible sources of extra context.
It checks the first 32 Python modules by name at the root of each discovered hook or MCP plugin
within bounded reads. It never runs the plugin. Findings about hook text, duplicate fields,
session queries and JSON formatting require review. Alternate paths can coexist for compatibility.

Compare two saved UTF-8 results for the same task with the following command.

```sh
python -B codex-detox/scripts/benchmark.py before.txt after.txt
```

Add `--exact` for local tiktoken counts with a previously cached o200k_base vocabulary.
The default rounds characters divided by four up. Both modes return counts without sample text.
Use ordinary files up to 4 MiB each. Verify evidence and scope separately before reporting savings.
