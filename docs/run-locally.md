# Install and run Codex Detox

Use Python 3.11 or later and Git for repository ownership checks.
Run local CLI and regression checks with the Python standard library.

## Install the personal skill

Clone or download this repository; copy its **inner** `codex-detox` folder into your personal skill directory.
Confirm `.agents/skills/codex-detox/SKILL.md` exists afterward.
Use the installed copy if Codex already exposes it; preserve existing installations.

**Windows PowerShell**

```powershell
$skillDir = Join-Path $HOME ".agents/skills"
$dest = Join-Path $skillDir "codex-detox"
if (Test-Path -LiteralPath $dest) { throw "Codex Detox already exists at $dest" }
New-Item -ItemType Directory -Force -Path $skillDir | Out-Null
Copy-Item -LiteralPath "./codex-detox" -Destination $dest -Recurse
```

**macOS or Linux**

```sh
dest="$HOME/.agents/skills/codex-detox"
mkdir -p "$HOME/.agents/skills" && mkdir "$dest" && cp -R codex-detox/. "$dest/"
```

Consult [Codex skill discovery](https://developers.openai.com/codex/skills/) for supported personal and project directories.

## Review and restore

1. Open the project in Codex; say **“Detox this project.”**
2. Read findings in chat or the HTML report; treat missing account listings as unknown status.
3. Say **“Preview item 1.”**; inspect the project source, retained copy, and backup path.
   Review dependencies on the original project path.
4. Approve that exact preview to move the skill; inspect the receipt and observed paths.
5. Request **“Undo this Detox run”** to restore it; identify the receipt when several exist.

## Run the scanner directly

Substitute your project path and run from this repository:

```console
python codex-detox/scripts/detox.py scan --project "/path/to/project"
```

Read the printed HTML path; use its parent directory name as the run ID.
List eligible items with `python codex-detox/scripts/detox.py list --run RUN_ID`.
Find audit files under the Codex data directory; keep project skills in place during scans.

## Recover a blocked run

Inspect `receipt.json`, the error, and observed source/backup states.
Review edits made after preview; create a fresh scan for a different plan.
Retry an interrupted batch with the same approved selection or request undo for completed moves.
Preserve the run directory and backup together until recovery finishes.
Keep live reports private; expect local paths and skill text.
Treat public examples as fictional data.
