# Verify the evidence

Inspect the recorded Linux run from November 25, 2026:

- Confirm 17 of 17 regression tests with Python 3.12.14 and Git 2.56.1.
- Confirm the separate sample's scan, preview, archive, and undo round trip.
- Confirm browser acceptance with Chromium 158.0.8127.0 through an existing executable passed with `--browser`.
- Check the initial disabled export button, downloaded selection IDs, preview, archive, and restore.

Read [test output](linux-tests.txt), [sample output](sample-run.txt), and the [restored receipt](../examples/restored-receipt.json).
Treat all recorded fixtures as disposable data.

| Boundary | Check |
| --- | --- |
| Exit after rename | Reconcile the pending move on retry; restore the project copy. |
| Second item changes after preview | Stop the full batch before moving the first item. |
| Mid-batch move failure | Identify completed work in the receipt; undo moved items. |
| Manual restoration | Detect changed source/backup state on the next Apply. |
| Occupied restore destination | Preserve the destination. |
| Matching skill names | Exclude pairs with changed helpers or extra empty directories. |
| Changed Git ownership | Inspect staged files and HEAD; recheck after preview. |
| Invalid connector type | Report the setting; preserve other findings. |
| Changed schedule state | Compare task ID, title, enabled state, and receipt phase against sample observations. |

## Repeat regression and sample checks

Run from the repository root with Python 3.11 or later and Git:

```console
python -B -m unittest discover -s codex-detox/tests -v
python -B examples/try_detox.py
```

Check output for skips; expect the link test to skip when the host cannot create symbolic links.

## Repeat browser acceptance

Install test-only dependencies into a separate environment:

```console
python -m pip install playwright==1.55.0
python -m playwright install chromium
python -B codex-detox/tests/browser_acceptance.py
```

Pass `--browser` with an existing Chrome, Edge, or Chromium executable when available.
Read the [browser test](../codex-detox/tests/browser_acceptance.py) for its actual fixture and assertions.
Use [GitHub Actions](https://github.com/jpet121/Codex-Detox/actions) for current platform results.
Distinguish sample schedule observations from live provider acceptance; require a connected provider for live pause/resume.
