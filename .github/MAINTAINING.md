# Maintaining Codex Detox

[User guide](../README.md) · [Source attribution](../PROVENANCE.md) · [Review procedure](../codex-detox/references/review.md)

From the kit directory, use `python -B scripts/detox.py findings --run <run>` for read-only triage.
Add `--index` for titles and sources or `--id <unique-prefix> --revision <revision>` for a complete row.
Use `status --run <run> --summary` for orientation only. Always read full status, evidence and comments before recovery or approval.

## Verify a clean copy

Run these from the repository root. Use a temporary directory outside any Git repository so disposable projects start with no inherited ownership. Node.js is needed for report tests only.

```text
python -B codex-detox/scripts/demo.py
python -B -m unittest discover -s codex-detox/tests -v
node codex-detox/tests/review.cjs
```

Fresh audits have separate repository and installed-skill ceilings of 8,400 and 9,100 characters.
With tiktoken installed and o200k_base already cached, set `DETOX_CHECK_TOKENS=1`
when running the same tests to enforce the respective 1,550 and 1,675 token budgets offline.

[Historical regression excerpt](../images/verification.svg). Use current test evidence for release decisions. Keep a release in draft while required acceptance checks are pending. Record native platforms, browser interaction, live providers and user acceptance separately from fixtures.

### Optional browser check

With Playwright for Node and Google Chrome available, run the following from the repository root. It uses an isolated demo and exercises the offline report at desktop and phone widths. The temporary directory and downloads are removed on exit.

```sh
node codex-detox/tests/browser.cjs
```
