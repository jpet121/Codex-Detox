# Codex Detox

Audit Codex skills and project setup; preview approved archives and restore them from receipts.

![Compare matching code-review bundles and retain a release-review bundle with different rules.](docs/images/codex-detox-sample.png)

Run the included scenario; compare two copies of each review skill.
Archive the matching `code-review` copy after preview.
Retain the project's extra `release-review` rule, then restore the archived skill from its receipt.
Treat the image as rendered terminal output from this reproducible sample.

[Try the sample](#try-the-sample) · [Inspect its report](examples/sample-report.html)
· [Inspect the restored receipt](examples/restored-receipt.json) · [Install the skill](docs/run-locally.md)

## Try the sample

Clone this repository or extract the [source ZIP](https://github.com/jpet121/Codex-Detox/archive/refs/heads/main.zip).
Use Python 3.11 or later; run from the repository root:

```console
python examples/try_detox.py
```

Use `py -3` instead of `python` on Windows if needed.
Exercise scan, selection, preview, archive, and undo against a temporary personal folder and project.
Keep the report, backup records, and receipt with `python examples/try_detox.py --keep demo-output`.
Supply a new folder for each retained run.

## Use in Codex

Follow the [installation and recovery guide](docs/run-locally.md) to install the inner `codex-detox` folder as a personal skill.
Open your project; say **“Detox this project.”**
Request **“Preview item 1.”**; review the source, retained copy, and backup before approving that exact move.

| Area | Inspect | Act |
| --- | --- | --- |
| Skills | Compare names, instructions, helpers, assets, and mode bits. | Archive eligible project copies after preview; restore from receipts. |
| Instructions | Locate repeated standard `AGENTS.md` and `AGENTS.override.md` text by file and line. | Ask Codex to review conflicts and suggest edits. |
| Connectors | Inspect MCP declarations and configuration errors. | Require host evidence for runtime status and use. |
| Chats | Inspect project metadata when the host exposes it. | Review possible idle or duplicate threads. |
| Schedules | Inspect task state and available run evidence. | Preview approved pauses; verify provider changes and later resume with provider support. |

Use the Python standard library for local audits.
Install Git to verify repository ownership before archiving skills in Git projects.
Require separate host tools and authorization for account actions.

## Recover interrupted cleanup

Check every selected item before the first move; record intent before renaming each folder.
Retry against observed project and backup paths.
Stop when an operator already restored a file or an undo destination is occupied; preserve that state.
Read the [design and recovery details](docs/design.md).

## Verify and credit

Read the [test evidence](evidence/verification.md) for 17 Linux regression checks and a separate Chromium round trip.
Inspect [GitHub Actions](https://github.com/jpet121/Codex-Detox/actions) for Linux, Windows, macOS, and browser results.
Treat schedule tests as sample-provider checks; require connected-provider evidence for live pause and resume.

Credit the Claude Detox checklist for the guided setup-review idea.
Use this Codex adaptation for skill folders, `AGENTS.md`, approved moves, receipts, and interrupted-operation recovery.
